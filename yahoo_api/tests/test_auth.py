"""Unit tests for Yahoo OAuth 2.0 refresh-token authentication."""

from __future__ import annotations

import base64
import json
from urllib.parse import parse_qs

import pytest

from yahoo_api.auth import HTTPResponse, YAHOO_TOKEN_URL, YahooOAuthClient
from yahoo_api.exceptions import YahooAPIError, YahooAuthError, YahooConfigError


def test_from_env_loads_required_credentials() -> None:
    env = {
        "YAHOO_CLIENT_ID": "dummy-client-id",
        "YAHOO_CLIENT_SECRET": "dummy-client-secret",
        "YAHOO_REFRESH_TOKEN": "dummy-refresh-token",
    }
    client = YahooOAuthClient.from_env(environ=env)
    assert client.refresh_token == "dummy-refresh-token"
    assert not client.has_valid_access_token


def test_from_env_raises_when_required_vars_missing() -> None:
    with pytest.raises(YahooConfigError) as exc_info:
        YahooOAuthClient.from_env(environ={"YAHOO_CLIENT_ID": "only-id"})
    msg = str(exc_info.value)
    assert "YAHOO_CLIENT_SECRET" in msg
    assert "YAHOO_REFRESH_TOKEN" in msg


def test_refresh_access_token_sends_basic_auth_and_caches_token() -> None:
    calls: list[dict] = []
    now = [1000.0]

    def fake_transport(method, url, headers, body, timeout):
        calls.append(
            {
                "method": method,
                "url": url,
                "headers": dict(headers),
                "body": body,
                "timeout": timeout,
            }
        )
        return HTTPResponse(
            status=200,
            body=json.dumps(
                {
                    "access_token": "access-tok-1",
                    "refresh_token": "rotated-refresh-tok-2",
                    "expires_in": 3600,
                    "token_type": "bearer",
                }
            ).encode("utf-8"),
            headers={"content-type": "application/json"},
        )

    oauth = YahooOAuthClient(
        client_id="my-id",
        client_secret="my-secret",
        refresh_token="initial-refresh",
        redirect_uri="oob",
        transport=fake_transport,
        clock=lambda: now[0],
        expiry_buffer_seconds=60,
    )

    token_1 = oauth.get_access_token()
    assert token_1 == "access-tok-1"
    assert oauth.refresh_token == "rotated-refresh-tok-2"
    assert len(calls) == 1

    # Verify Basic Auth header and form body.
    req = calls[0]
    assert req["method"] == "POST"
    assert req["url"] == YAHOO_TOKEN_URL
    expected_basic = base64.b64encode(b"my-id:my-secret").decode("ascii")
    assert req["headers"]["Authorization"] == f"Basic {expected_basic}"
    assert req["headers"]["Content-Type"] == "application/x-www-form-urlencoded"
    parsed_form = parse_qs(req["body"].decode("utf-8"))
    assert parsed_form == {
        "grant_type": ["refresh_token"],
        "refresh_token": ["initial-refresh"],
        "redirect_uri": ["oob"],
    }

    # Within TTL (3540s), cached token is reused without another HTTP call.
    now[0] += 3500.0
    assert oauth.get_access_token() == "access-tok-1"
    assert len(calls) == 1

    # Once past expiry buffer, token refreshes automatically using the rotated refresh token.
    now[0] += 100.0
    token_2 = oauth.get_access_token()
    assert token_2 == "access-tok-1"
    assert len(calls) == 2
    second_form = parse_qs(calls[1]["body"].decode("utf-8"))
    assert second_form["refresh_token"] == ["rotated-refresh-tok-2"]


def test_refresh_access_token_errors_raise_yahoo_auth_error() -> None:
    def error_400_transport(method, url, headers, body, timeout):
        return HTTPResponse(
            status=400,
            body=b'{"error": "invalid_grant"}',
            headers={},
        )

    oauth = YahooOAuthClient("id", "secret", "bad-refresh", transport=error_400_transport)
    with pytest.raises(YahooAuthError) as exc_info:
        oauth.refresh_access_token()
    assert exc_info.value.status_code == 400

    def missing_token_transport(method, url, headers, body, timeout):
        return HTTPResponse(status=200, body=b'{"expires_in": 3600}', headers={})

    oauth2 = YahooOAuthClient("id", "secret", "refresh", transport=missing_token_transport)
    with pytest.raises(YahooAuthError):
        oauth2.refresh_access_token()

    def network_error_transport(method, url, headers, body, timeout):
        raise YahooAPIError("DNS lookup failed")

    oauth3 = YahooOAuthClient("id", "secret", "refresh", transport=network_error_transport)
    with pytest.raises(YahooAuthError, match="DNS lookup failed"):
        oauth3.refresh_access_token()
