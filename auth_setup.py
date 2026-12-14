#!/usr/bin/env python3
"""One-time interactive Yahoo OAuth 2.0 setup helper.

Run this script in a terminal to obtain a long-lived ``YAHOO_REFRESH_TOKEN``:

    export YAHOO_CLIENT_ID="your-client-id"
    export YAHOO_CLIENT_SECRET="your-client-secret"
    # Optional if your Yahoo app uses a custom callback URL (defaults to "oob"):
    export YAHOO_REDIRECT_URI="https://localhost"
    python3 auth_setup.py

Paste the full Yahoo login redirect URL (or raw authorization code) when
prompted, and the script will exchange it for your ``YAHOO_REFRESH_TOKEN``.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import os
import sys
from typing import Any, Callable, Mapping
from urllib.parse import parse_qs, urlencode, urlsplit

from yahoo_api.auth import (
    ENV_CLIENT_ID,
    ENV_CLIENT_SECRET,
    ENV_REDIRECT_URI,
    HTTPTransport,
    YAHOO_TOKEN_URL,
    default_http_transport,
)
from yahoo_api.exceptions import YahooAPIError, YahooAuthError

YAHOO_AUTH_URL = "https://api.login.yahoo.com/oauth2/request_auth"
DEFAULT_REDIRECT_URI = "oob"


def build_authorization_url(
    client_id: str,
    *,
    redirect_uri: str = DEFAULT_REDIRECT_URI,
    auth_url: str = YAHOO_AUTH_URL,
) -> str:
    """Build the Yahoo OAuth 2.0 authorization URL for browser sign-in."""
    cleaned_id = client_id.strip()
    if not cleaned_id:
        raise ValueError("client_id must be non-empty.")
    cleaned_redirect = redirect_uri.strip() or DEFAULT_REDIRECT_URI
    query = urlencode(
        {
            "client_id": cleaned_id,
            "redirect_uri": cleaned_redirect,
            "response_type": "code",
            "language": "en-us",
        }
    )
    return f"{auth_url}?{query}"


def extract_authorization_code(redirect_input: str) -> str:
    """Extract the OAuth authorization ``code`` from a redirect URL or raw code."""
    cleaned = redirect_input.strip()
    if not cleaned:
        raise ValueError("Redirect URL or authorization code cannot be empty.")

    looks_like_url = "://" in cleaned or cleaned.startswith("?") or "code=" in cleaned or "error=" in cleaned
    if looks_like_url:
        parsed = urlsplit(cleaned if "://" in cleaned or cleaned.startswith("?") else f"?{cleaned}")
        params = parse_qs(parsed.query)
        if not params and parsed.fragment:
            params = parse_qs(parsed.fragment)

        if "error" in params and params["error"]:
            error_code = params["error"][0]
            error_desc = params.get("error_description", [""])[0]
            detail = f"{error_code}: {error_desc}" if error_desc else error_code
            raise ValueError(f"Yahoo authorization failed ({detail}).")

        codes = params.get("code")
        if not codes or not codes[0].strip():
            raise ValueError(
                "Could not find a 'code' query parameter in the pasted redirect URL."
            )
        return codes[0].strip()

    if any(ch.isspace() for ch in cleaned):
        raise ValueError("Authorization code must not contain whitespace.")
    return cleaned


def exchange_code_for_tokens(
    client_id: str,
    client_secret: str,
    code: str,
    *,
    redirect_uri: str = DEFAULT_REDIRECT_URI,
    token_url: str = YAHOO_TOKEN_URL,
    timeout: float = 30.0,
    transport: HTTPTransport | None = None,
) -> dict[str, Any]:
    """Exchange a Yahoo OAuth 2.0 authorization code for access + refresh tokens."""
    cleaned_id = client_id.strip()
    cleaned_secret = client_secret.strip()
    cleaned_code = code.strip()
    cleaned_redirect = redirect_uri.strip() or DEFAULT_REDIRECT_URI

    if not cleaned_id or not cleaned_secret:
        raise ValueError("client_id and client_secret must both be non-empty.")
    if not cleaned_code:
        raise ValueError("Authorization code must be non-empty.")

    basic_raw = f"{cleaned_id}:{cleaned_secret}".encode("utf-8")
    basic_b64 = base64.b64encode(basic_raw).decode("ascii")

    body = urlencode(
        {
            "grant_type": "authorization_code",
            "redirect_uri": cleaned_redirect,
            "code": cleaned_code,
        }
    ).encode("utf-8")
    headers = {
        "Authorization": f"Basic {basic_b64}",
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
    }

    active_transport = transport or default_http_transport
    try:
        response = active_transport("POST", token_url, headers, body, timeout)
    except YahooAuthError:
        raise
    except YahooAPIError as exc:
        raise YahooAuthError(str(exc)) from exc

    if response.status < 200 or response.status >= 300:
        raise YahooAuthError(
            f"Yahoo token exchange failed with HTTP {response.status}",
            status_code=response.status,
            response_body=response.text(),
        )

    try:
        payload = response.json()
    except (ValueError, UnicodeDecodeError) as exc:
        raise YahooAuthError(
            "Yahoo token endpoint returned invalid JSON.",
            status_code=response.status,
            response_body=response.text(),
        ) from exc

    refresh_token = payload.get("refresh_token")
    if not isinstance(refresh_token, str) or not refresh_token.strip():
        raise YahooAuthError(
            "Yahoo token response did not include a refresh_token.",
            status_code=response.status,
            response_body=response.text(),
        )
    return payload


def run_auth_setup(
    *,
    environ: Mapping[str, str] | None = None,
    redirect_uri: str | None = None,
    input_fn: Callable[[str], str] = input,
    secret_input_fn: Callable[[str], str] = getpass.getpass,
    print_fn: Callable[..., None] = print,
    transport: HTTPTransport | None = None,
) -> str:
    """Run the interactive terminal flow and return the Yahoo refresh token."""
    env = os.environ if environ is None else environ

    client_id = env.get(ENV_CLIENT_ID, "").strip()
    if not client_id:
        client_id = input_fn("Enter YAHOO_CLIENT_ID: ").strip()

    client_secret = env.get(ENV_CLIENT_SECRET, "").strip()
    if not client_secret:
        client_secret = secret_input_fn("Enter YAHOO_CLIENT_SECRET: ").strip()

    resolved_redirect = (
        (redirect_uri or "").strip()
        or env.get(ENV_REDIRECT_URI, "").strip()
        or DEFAULT_REDIRECT_URI
    )

    auth_url = build_authorization_url(client_id, redirect_uri=resolved_redirect)

    print_fn("\n1. Open this URL in your browser and sign in to Yahoo:")
    print_fn(f"\n   {auth_url}\n")
    print_fn(
        "2. After approving access, copy the full redirect URL from your browser's"
        " address bar (or the verification code if using 'oob').\n"
    )

    pasted = input_fn("Paste the Yahoo redirect URL (or code): ")
    code = extract_authorization_code(pasted)

    tokens = exchange_code_for_tokens(
        client_id=client_id,
        client_secret=client_secret,
        code=code,
        redirect_uri=resolved_redirect,
        transport=transport,
    )
    refresh_token = str(tokens["refresh_token"]).strip()

    print_fn("\nSuccess! Save this refresh token in your environment:\n")
    print_fn(f"YAHOO_REFRESH_TOKEN={refresh_token}")
    print_fn(f'\nexport YAHOO_REFRESH_TOKEN="{refresh_token}"')
    if resolved_redirect != DEFAULT_REDIRECT_URI:
        print_fn(f'export YAHOO_REDIRECT_URI="{resolved_redirect}"')
    print_fn("")
    return refresh_token


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Exchange a Yahoo OAuth 2.0 redirect URL for a YAHOO_REFRESH_TOKEN."
    )
    parser.add_argument(
        "--redirect-uri",
        default=None,
        help=(
            "Redirect URI configured in your Yahoo Developer app "
            "(defaults to YAHOO_REDIRECT_URI env var or 'oob')."
        ),
    )
    args = parser.parse_args(argv)

    try:
        run_auth_setup(redirect_uri=args.redirect_uri)
        return 0
    except (ValueError, YahooAuthError) as exc:
        print(f"\nError: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCanceled.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
