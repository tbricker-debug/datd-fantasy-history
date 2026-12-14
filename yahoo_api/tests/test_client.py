"""Unit tests for YahooFantasyClient HTTP requests, ?format=json, 401 refresh, and retries."""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from yahoo_api.auth import HTTPResponse, YahooOAuthClient
from yahoo_api.client import YahooFantasyClient
from yahoo_api.exceptions import YahooAPIError, YahooAuthError, YahooRateLimitError


def _make_oauth(tokens: list[str]) -> YahooOAuthClient:
    token_iter = iter(tokens)

    def oauth_transport(method, url, headers, body, timeout):
        tok = next(token_iter)
        return HTTPResponse(
            status=200,
            body=json.dumps({"access_token": tok, "expires_in": 3600}).encode("utf-8"),
            headers={},
        )

    return YahooOAuthClient("cid", "csecret", "rtoken", transport=oauth_transport)


def test_client_appends_format_json_and_bearer_header() -> None:
    seen_requests: list[tuple[str, dict[str, str]]] = []

    def api_transport(method, url, headers, body, timeout):
        seen_requests.append((url, dict(headers)))
        return HTTPResponse(
            status=200,
            body=json.dumps({"fantasy_content": {"league": []}}).encode("utf-8"),
            headers={},
        )

    client = YahooFantasyClient(_make_oauth(["tok-abc"]), transport=api_transport)
    payload = client.get_league_scoreboard("449.l.99999", week=5)

    assert payload == {"fantasy_content": {"league": []}}
    assert len(seen_requests) == 1
    url, headers = seen_requests[0]
    parsed = urlsplit(url)
    assert parsed.path == "/fantasy/v2/league/449.l.99999/scoreboard;week=5"
    assert parse_qs(parsed.query) == {"format": ["json"]}
    assert headers["Authorization"] == "Bearer tok-abc"


def test_client_refreshes_token_once_on_401_and_retries() -> None:
    auth_headers: list[str] = []

    def api_transport(method, url, headers, body, timeout):
        auth_headers.append(headers["Authorization"])
        if len(auth_headers) == 1:
            return HTTPResponse(status=401, body=b"token expired", headers={})
        return HTTPResponse(status=200, body=b'{"ok": true}', headers={})

    client = YahooFantasyClient(
        _make_oauth(["expired-tok", "fresh-tok"]),
        transport=api_transport,
    )
    result = client.get_league_metadata("449.l.99999")
    assert result == {"ok": True}
    assert auth_headers == ["Bearer expired-tok", "Bearer fresh-tok"]


def test_client_raises_yahoo_auth_error_on_repeated_401() -> None:
    def always_401(method, url, headers, body, timeout):
        return HTTPResponse(status=401, body=b"still unauthorized", headers={})

    client = YahooFantasyClient(
        _make_oauth(["tok-1", "tok-2"]),
        transport=always_401,
    )
    with pytest.raises(YahooAuthError) as exc_info:
        client.get_league_metadata("449.l.99999")
    assert exc_info.value.status_code == 401


def test_client_retries_429_and_503_with_backoff() -> None:
    responses = iter(
        [
            HTTPResponse(status=429, body=b"rate limited", headers={"retry-after": "2"}),
            HTTPResponse(status=503, body=b"unavailable", headers={}),
            HTTPResponse(status=200, body=b'{"recovered": true}', headers={}),
        ]
    )
    sleeps: list[float] = []

    client = YahooFantasyClient(
        _make_oauth(["tok"]),
        max_retries=3,
        backoff_seconds=1.5,
        transport=lambda *args: next(responses),
        sleep_fn=sleeps.append,
    )
    assert client.get_league_standings("449.l.99999") == {"recovered": True}
    assert sleeps == [2.0, 3.0]


def test_client_raises_rate_limit_error_after_retries_exhausted() -> None:
    client = YahooFantasyClient(
        _make_oauth(["tok"]),
        max_retries=1,
        backoff_seconds=0.1,
        transport=lambda *args: HTTPResponse(status=429, body=b"limit", headers={}),
        sleep_fn=lambda _: None,
    )
    with pytest.raises(YahooRateLimitError):
        client.get_league_draft_results("449.l.99999")


def test_client_raises_api_error_on_404_without_retry() -> None:
    attempts = 0

    def not_found(*args):
        nonlocal attempts
        attempts += 1
        return HTTPResponse(status=404, body=b"league not found", headers={})

    client = YahooFantasyClient(_make_oauth(["tok"]), max_retries=3, transport=not_found)
    with pytest.raises(YahooAPIError) as exc_info:
        client.get_league_metadata("999.l.00000")
    assert exc_info.value.status_code == 404
    assert attempts == 1


def test_get_players_batch_chunks_by_25_and_deduplicates() -> None:
    requested_urls: list[str] = []

    def api_transport(method, url, headers, body, timeout):
        requested_urls.append(url)
        return HTTPResponse(status=200, body=b'{"fantasy_content": {}}', headers={})

    client = YahooFantasyClient(_make_oauth(["tok"]), transport=api_transport)
    keys = [f"449.p.{i}" for i in range(1, 31)] + ["449.p.1", "449.p.2"]
    batches = client.get_players_batch("449.l.99999", keys)

    assert len(batches) == 2
    assert "449.p.25" in requested_urls[0]
    assert "449.p.26" not in requested_urls[0]
    assert "449.p.26" in requested_urls[1]
    assert "449.p.30" in requested_urls[1]


def test_client_from_env_uses_yahoo_env_vars() -> None:
    def transport(method, url, headers, body, timeout):
        if method == "POST":
            return HTTPResponse(
                status=200,
                body=json.dumps({"access_token": "env-tok", "expires_in": 3600}).encode("utf-8"),
                headers={},
            )
        assert headers["Authorization"] == "Bearer env-tok"
        return HTTPResponse(status=200, body=b'{"fantasy_content": {}}', headers={})

    client = YahooFantasyClient.from_env(
        environ={
            "YAHOO_CLIENT_ID": "env-id",
            "YAHOO_CLIENT_SECRET": "env-secret",
            "YAHOO_REFRESH_TOKEN": "env-refresh",
        },
        transport=transport,
    )
    assert client.get_league_metadata("449.l.99999") == {"fantasy_content": {}}

