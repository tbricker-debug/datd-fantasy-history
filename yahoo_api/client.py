"""Yahoo Fantasy Sports API v2 HTTP client (?format=json)."""

from __future__ import annotations

import time
from typing import Any, Callable, Mapping
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .auth import HTTPTransport, YahooOAuthClient, default_http_transport
from .exceptions import YahooAPIError, YahooAuthError, YahooRateLimitError

YAHOO_FANTASY_BASE_URL = "https://fantasysports.yahooapis.com/fantasy/v2"
MAX_PLAYER_KEYS_PER_BATCH = 25


class YahooFantasyClient:
    """HTTP client for Yahoo Fantasy Sports API v2 using OAuth 2.0 Bearer tokens."""

    def __init__(
        self,
        oauth_client: YahooOAuthClient,
        *,
        base_url: str = YAHOO_FANTASY_BASE_URL,
        timeout: float = 30.0,
        max_retries: int = 3,
        backoff_seconds: float = 1.0,
        transport: HTTPTransport | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._oauth = oauth_client
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._max_retries = max(0, max_retries)
        self._backoff_seconds = max(0.0, backoff_seconds)
        self._transport = transport or default_http_transport
        self._sleep = sleep_fn

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        **kwargs: Any,
    ) -> "YahooFantasyClient":
        """Build a client whose OAuth credentials come from YAHOO_* env vars."""
        transport = kwargs.get("transport")
        oauth_client = YahooOAuthClient.from_env(environ=environ, transport=transport)
        return cls(oauth_client=oauth_client, **kwargs)

    def _build_url(self, path: str, params: dict[str, str] | None = None) -> str:
        """Build a Yahoo Fantasy API URL and ensure format=json is always set."""
        if path.startswith("http://") or path.startswith("https://"):
            raw_url = path
        else:
            raw_url = f"{self._base_url}/{path.lstrip('/')}"

        parts = urlsplit(raw_url)
        query_items = dict(parse_qsl(parts.query, keep_blank_values=True))
        if params:
            query_items.update(params)
        query_items["format"] = "json"
        encoded_query = urlencode(query_items)
        return urlunsplit(
            (parts.scheme, parts.netloc, parts.path, encoded_query, parts.fragment)
        )

    def get_json(
        self,
        path: str,
        *,
        params: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Perform an authenticated GET request returning parsed Yahoo JSON."""
        url = self._build_url(path, params=params)
        refreshed_after_401 = False
        attempt = 0

        while True:
            token = self._oauth.get_access_token()
            headers = {
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
            }
            response = self._transport("GET", url, headers, None, self._timeout)

            if 200 <= response.status < 300:
                try:
                    data = response.json()
                except (ValueError, UnicodeDecodeError) as exc:
                    raise YahooAPIError(
                        f"Invalid JSON received from Yahoo API endpoint {url}",
                        status_code=response.status,
                        response_body=response.text(),
                    ) from exc
                if not isinstance(data, dict):
                    raise YahooAPIError(
                        f"Unexpected non-object JSON payload from {url}",
                        status_code=response.status,
                        response_body=response.text(),
                    )
                return data

            if response.status == 401:
                if not refreshed_after_401:
                    refreshed_after_401 = True
                    self._oauth.invalidate_token()
                    self._oauth.get_access_token(force_refresh=True)
                    continue
                raise YahooAuthError(
                    f"Yahoo API rejected Bearer token with HTTP 401 for {url}",
                    status_code=401,
                    response_body=response.text(),
                )

            if response.status == 429 or 500 <= response.status < 600:
                if attempt < self._max_retries:
                    delay = self._compute_retry_delay(
                        response.headers.get("retry-after"), attempt
                    )
                    attempt += 1
                    if delay > 0:
                        self._sleep(delay)
                    continue
                if response.status == 429:
                    raise YahooRateLimitError(
                        f"Yahoo API rate limit exceeded (HTTP 429) for {url}",
                        status_code=429,
                        response_body=response.text(),
                    )

            raise YahooAPIError(
                f"Yahoo API request failed with HTTP {response.status} for {url}",
                status_code=response.status,
                response_body=response.text(),
            )

    def _compute_retry_delay(
        self, retry_after_header: str | None, attempt: int
    ) -> float:
        if retry_after_header:
            try:
                parsed = float(retry_after_header)
                if parsed >= 0:
                    return parsed
            except ValueError:
                pass
        return self._backoff_seconds * (2**attempt)

    # --- League endpoints ---

    def get_league_metadata(self, league_key: str) -> dict[str, Any]:
        """GET /league/{league_key}?format=json"""
        return self.get_json(f"league/{league_key}")

    def get_league_standings(self, league_key: str) -> dict[str, Any]:
        """GET /league/{league_key}/standings?format=json"""
        return self.get_json(f"league/{league_key}/standings")

    def get_league_scoreboard(
        self, league_key: str, week: int | None = None
    ) -> dict[str, Any]:
        """GET /league/{league_key}/scoreboard[;week={week}]?format=json"""
        if week is None:
            return self.get_json(f"league/{league_key}/scoreboard")
        return self.get_json(f"league/{league_key}/scoreboard;week={week}")

    def get_league_draft_results(self, league_key: str) -> dict[str, Any]:
        """GET /league/{league_key}/draftresults?format=json"""
        return self.get_json(f"league/{league_key}/draftresults")

    def get_players_batch(
        self, league_key: str, player_keys: list[str]
    ) -> list[dict[str, Any]]:
        """Fetch player metadata in batches of up to 25 keys."""
        if not player_keys:
            return []
        # Deduplicate while preserving order.
        unique_keys = list(dict.fromkeys(k for k in player_keys if k))
        payloads: list[dict[str, Any]] = []
        for idx in range(0, len(unique_keys), MAX_PLAYER_KEYS_PER_BATCH):
            chunk = unique_keys[idx : idx + MAX_PLAYER_KEYS_PER_BATCH]
            joined = ",".join(chunk)
            payloads.append(
                self.get_json(f"league/{league_key}/players;player_keys={joined}")
            )
        return payloads
