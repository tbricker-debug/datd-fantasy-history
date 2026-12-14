"""Yahoo Fantasy Sports API OAuth 2.0 client and multi-season history crawler."""

from .auth import HTTPResponse, HTTPTransport, YahooOAuthClient
from .client import YahooFantasyClient
from .crawler import LeagueHistoryCrawler
from .exceptions import (
    YahooAPIError,
    YahooAuthError,
    YahooConfigError,
    YahooParseError,
    YahooRateLimitError,
)
from .models import (
    DraftPick,
    LeagueHistory,
    LeagueMetadata,
    ManagerProfile,
    ManagerTeamAppearance,
    Matchup,
    MatchupTeam,
    RawManagerInfo,
    SeasonData,
    TeamStanding,
)
from .normalizer import ManagerRegistry, normalize_guid
from .parsers import (
    parse_draft_results,
    parse_league_metadata,
    parse_managers,
    parse_players,
    parse_renew_league_key,
    parse_scoreboard,
    parse_standings,
)

__all__ = [
    "DraftPick",
    "HTTPResponse",
    "HTTPTransport",
    "LeagueHistory",
    "LeagueHistoryCrawler",
    "LeagueMetadata",
    "ManagerProfile",
    "ManagerRegistry",
    "ManagerTeamAppearance",
    "Matchup",
    "MatchupTeam",
    "RawManagerInfo",
    "SeasonData",
    "TeamStanding",
    "YahooAPIError",
    "YahooAuthError",
    "YahooConfigError",
    "YahooFantasyClient",
    "YahooOAuthClient",
    "YahooParseError",
    "YahooRateLimitError",
    "normalize_guid",
    "parse_draft_results",
    "parse_league_metadata",
    "parse_managers",
    "parse_players",
    "parse_renew_league_key",
    "parse_scoreboard",
    "parse_standings",
]
