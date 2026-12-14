"""Yahoo OAuth 2.0 refresh-token authentication manager.

Reads secrets from environment variables (YAHOO_CLIENT_ID, YAHOO_CLIENT_SECRET,
YAHOO_REFRESH_TOKEN) and exchanges refresh tokens for short-lived Bearer access
tokens via Yahoo's OAuth 2.0 token endpoint.
"""

from __future__ import annotations

import base64
import json
import os
import time
from dataclasses import dataclass
from typing import Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .exceptions import YahooAPIError, YahooAuthError, YahooConfigError

YAHOO_TOKEN_URL = "https://api.login.yahoo.com/oauth2/get_token"

ENV_CLIENT_ID = "YAHOO_CLIENT_ID"
ENV_CLIENT_SECRET = "YAHOO_CLIENT_SECRET"
ENV_REFRESH_TOKEN = "YAHOO_REFRESH_TOKEN"
ENV_REDIRECT_URI = "YAHOO_REDIRECT_URI"


@dataclass(frozen=True)
class HTTPResponse:
    """Minimal HTTP response abstraction used for transport injection and testing."""

    status: int
    body: bytes
    headers: Mapping[str, str]

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> dict:
        return json.loads(self.body.decode("utf-8"))


HTTPTransport = Callable[
    [str, str, Mapping[str, str], bytes | None, float], HTTPResponse
]


def default_http_transport(
    method: str,
    url: str,
    headers: Mapping[str, str],
    body: bytes | None,
    timeout: float,
) -> HTTPResponse:
    """Execute an HTTP request using Python's standard library urllib."""
    req = Request(url=url, data=body, headers=dict(headers), method=method)
    try:
        with urlopen(req, timeout=timeout) as resp:
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return HTTPResponse(
                status=resp.status,
                body=resp.read(),
                headers=resp_headers,
            )
    except HTTPError as exc:
        resp_body = exc.read() if exc.fp is not None else b""
        resp_headers = (
            {k.lower(): v for k, v in exc.headers.items()}
            if exc.headers is not None
            else {}
        )
        return HTTPResponse(
            status=exc.code,
            body=resp_body,
            headers=resp_headers,
        )
    except URLError as exc:
        raise YahooAPIError(f"Network error contacting {url}: {exc.reason}") from exc


class YahooOAuthClient:
    """Manages Yahoo OAuth 2.0 access tokens using a long-lived refresh token."""

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        *,
        redirect_uri: str | None = None,
        token_url: str = YAHOO_TOKEN_URL,
        expiry_buffer_seconds: int = 60,
        timeout: float = 30.0,
        transport: HTTPTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not client_id or not client_secret or not refresh_token:
            raise YahooConfigError(
                "client_id, client_secret, and refresh_token must all be non-empty."
            )
        self._client_id = client_id
        self._client_secret = client_secret
        self._refresh_token = refresh_token
        self._redirect_uri = redirect_uri
        self._token_url = token_url
        self._expiry_buffer_seconds = max(0, expiry_buffer_seconds)
        self._timeout = timeout
        self._transport = transport or default_http_transport
        self._clock = clock

        self._access_token: str | None = None
        self._expires_at: float = 0.0

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        **kwargs,
    ) -> "YahooOAuthClient":
        """Create an OAuth client using YAHOO_* environment variables."""
        env = os.environ if environ is None else environ
        required = (ENV_CLIENT_ID, ENV_CLIENT_SECRET, ENV_REFRESH_TOKEN)
        missing = [name for name in required if not env.get(name, "").strip()]
        if missing:
            raise YahooConfigError(
                "Missing required Yahoo OAuth environment variable(s): "
                + ", ".join(missing)
            )
        redirect_uri = env.get(ENV_REDIRECT_URI, "").strip() or None
        return cls(
            client_id=env[ENV_CLIENT_ID].strip(),
            client_secret=env[ENV_CLIENT_SECRET].strip(),
            refresh_token=env[ENV_REFRESH_TOKEN].strip(),
            redirect_uri=redirect_uri,
            **kwargs,
        )

    @property
    def refresh_token(self) -> str:
        """Return the current refresh token (updated if Yahoo rotates it)."""
        return self._refresh_token

    @property
    def has_valid_access_token(self) -> bool:
        """Return True if a cached access token exists and has not expired."""
        return (
            self._access_token is not None
            and self._clock() < self._expires_at
        )

    def invalidate_token(self) -> None:
        """Clear the cached access token so the next request forces a refresh."""
        self._access_token = None
        self._expires_at = 0.0

    def get_access_token(self, *, force_refresh: bool = False) -> str:
        """Return a valid Bearer access token, refreshing when expired or forced."""
        if not force_refresh and self.has_valid_access_token:
            assert self._access_token is not None
            return self._access_token
        return self.refresh_access_token()

    def refresh_access_token(self) -> str:
        """Exchange the refresh token for a fresh Yahoo OAuth 2.0 access token."""
        basic_raw = f"{self._client_id}:{self._client_secret}".encode("utf-8")
        basic_b64 = base64.b64encode(basic_raw).decode("ascii")

        form_fields: dict[str, str] = {
            "grant_type": "refresh_token",
            "refresh_token": self._refresh_token,
        }
        if self._redirect_uri:
            form_fields["redirect_uri"] = self._redirect_uri

        body = urlencode(form_fields).encode("utf-8")
        headers = {
            "Authorization": f"Basic {basic_b64}",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        }

        try:
            response = self._transport(
                "POST",
                self._token_url,
                headers,
                body,
                self._timeout,
            )
        except YahooAuthError:
            raise
        except YahooAPIError as exc:
            raise YahooAuthError(str(exc)) from exc

        if response.status < 200 or response.status >= 300:
            raise YahooAuthError(
                f"Yahoo OAuth token refresh failed with HTTP {response.status}",
                status_code=response.status,
                response_body=response.text(),
            )

        try:
            payload = response.json()
        except (ValueError, UnicodeDecodeError) as exc:
            raise YahooAuthError(
                "Yahoo OAuth token endpoint returned invalid JSON.",
                status_code=response.status,
                response_body=response.text(),
            ) from exc

        access_token = payload.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise YahooAuthError(
                "Yahoo OAuth token response did not include an access_token.",
                status_code=response.status,
                response_body=response.text(),
            )

        rotated_refresh = payload.get("refresh_token")
        if isinstance(rotated_refresh, str) and rotated_refresh:
            self._refresh_token = rotated_refresh

        try:
            expires_in = int(payload.get("expires_in", 3600))
        except (TypeError, ValueError):
            expires_in = 3600

        effective_ttl = max(0, expires_in - self._expiry_buffer_seconds)
        self._access_token = access_token
        self._expires_at = self._clock() + effective_ttl
        return access_token
