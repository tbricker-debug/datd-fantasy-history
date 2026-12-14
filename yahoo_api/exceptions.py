"""Custom exceptions for the Yahoo Fantasy Sports API client and crawler."""

from __future__ import annotations


class YahooAPIError(Exception):
    """Base exception for Yahoo Fantasy Sports API failures."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        response_body: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.response_body = response_body


class YahooConfigError(YahooAPIError):
    """Raised when required Yahoo OAuth environment variables are missing."""


class YahooAuthError(YahooAPIError):
    """Raised when OAuth 2.0 token refresh or API authentication fails."""


class YahooRateLimitError(YahooAPIError):
    """Raised when Yahoo responds with HTTP 429 and retries are exhausted."""


class YahooParseError(YahooAPIError):
    """Raised when a Yahoo Fantasy API JSON payload cannot be parsed."""
