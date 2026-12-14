"""Unit tests for the interactive Yahoo OAuth 2.0 setup script (auth_setup.py)."""

from __future__ import annotations

import base64
import json
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

import auth_setup
from yahoo_api.auth import HTTPResponse
from yahoo_api.exceptions import YahooAuthError


def test_build_authorization_url_encodes_parameters():
    url = auth_setup.build_authorization_url(
        "my-client-id",
        redirect_uri="https://localhost/callback",
    )
    parts = urlsplit(url)
    params = parse_qs(parts.query)

    assert parts.scheme == "https"
    assert parts.netloc == "api.login.yahoo.com"
    assert parts.path == "/oauth2/request_auth"
    assert params["client_id"] == ["my-client-id"]
    assert params["redirect_uri"] == ["https://localhost/callback"]
    assert params["response_type"] == ["code"]


def test_build_authorization_url_rejects_empty_client_id():
    with pytest.raises(ValueError):
        auth_setup.build_authorization_url("   ")


@pytest.mark.parametrize(
    ("raw_input", "expected_code"),
    [
        ("https://localhost/?code=abc123XYZ&state=foo", "abc123XYZ"),
        ("http://localhost:8080/callback?foo=1&code=code_999", "code_999"),
        ("https://localhost/#code=frag_code_7", "frag_code_7"),
        ("?code=query_only_code", "query_only_code"),
        ("code=bare_param_code", "bare_param_code"),
        ("  raw_oob_code_42  ", "raw_oob_code_42"),
    ],
)
def test_extract_authorization_code_valid_inputs(raw_input: str, expected_code: str):
    assert auth_setup.extract_authorization_code(raw_input) == expected_code


@pytest.mark.parametrize(
    "bad_input",
    [
        "",
        "   ",
        "https://localhost/?state=abc",
        "https://localhost/?error=access_denied&error_description=User+cancelled",
        "not a valid code with spaces",
    ],
)
def test_extract_authorization_code_invalid_inputs(bad_input: str):
    with pytest.raises(ValueError):
        auth_setup.extract_authorization_code(bad_input)


def test_exchange_code_for_tokens_sends_basic_auth_and_returns_payload():
    captured: dict[str, Any] = {}

    def fake_transport(method, url, headers, body, timeout):
        captured["method"] = method
        captured["url"] = url
        captured["headers"] = dict(headers)
        captured["body"] = body.decode("utf-8") if body else ""
        return HTTPResponse(
            status=200,
            body=json.dumps(
                {
                    "access_token": "acc_123",
                    "refresh_token": "ref_456",
                    "expires_in": 3600,
                }
            ).encode("utf-8"),
            headers={"content-type": "application/json"},
        )

    tokens = auth_setup.exchange_code_for_tokens(
        client_id="cid",
        client_secret="csecret",
        code="auth_code_1",
        redirect_uri="https://localhost",
        transport=fake_transport,
    )

    assert tokens["refresh_token"] == "ref_456"
    assert captured["method"] == "POST"
    expected_basic = base64.b64encode(b"cid:csecret").decode("ascii")
    assert captured["headers"]["Authorization"] == f"Basic {expected_basic}"
    form = parse_qs(captured["body"])
    assert form == {
        "grant_type": ["authorization_code"],
        "redirect_uri": ["https://localhost"],
        "code": ["auth_code_1"],
    }


def test_exchange_code_for_tokens_errors_raise_yahoo_auth_error():
    def error_transport(method, url, headers, body, timeout):
        return HTTPResponse(status=400, body=b'{"error":"invalid_grant"}', headers={})

    with pytest.raises(YahooAuthError):
        auth_setup.exchange_code_for_tokens(
            "cid", "csecret", "bad_code", transport=error_transport
        )

    def missing_refresh_transport(method, url, headers, body, timeout):
        return HTTPResponse(
            status=200, body=b'{"access_token":"only_access"}', headers={}
        )

    with pytest.raises(YahooAuthError):
        auth_setup.exchange_code_for_tokens(
            "cid", "csecret", "code", transport=missing_refresh_transport
        )


def test_run_auth_setup_uses_env_vars_and_prints_refresh_token():
    printed: list[str] = []

    def fake_transport(method, url, headers, body, timeout):
        return HTTPResponse(
            status=200,
            body=json.dumps(
                {"access_token": "acc", "refresh_token": "SUPER_REFRESH_TOKEN"}
            ).encode("utf-8"),
            headers={},
        )

    token = auth_setup.run_auth_setup(
        environ={
            "YAHOO_CLIENT_ID": "env-client-id",
            "YAHOO_CLIENT_SECRET": "env-client-secret",
            "YAHOO_REDIRECT_URI": "https://localhost",
        },
        input_fn=lambda _prompt: "https://localhost/?code=pasted_code_99",
        print_fn=lambda *args: printed.append(" ".join(str(a) for a in args)),
        transport=fake_transport,
    )

    assert token == "SUPER_REFRESH_TOKEN"
    combined_output = "\n".join(printed)
    assert "api.login.yahoo.com/oauth2/request_auth" in combined_output
    assert "YAHOO_REFRESH_TOKEN=SUPER_REFRESH_TOKEN" in combined_output
