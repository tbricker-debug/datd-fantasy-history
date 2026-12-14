"""Typed data models for crawled Yahoo Fantasy NFL history."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class RawManagerInfo:
    """Manager identity extracted from a single Yahoo team payload."""

    guid: str
    nickname: str
    manager_id: str = ""
    email: str | None = None
    image_url: str | None = None
    is_commissioner: bool = False
    is_comanager: bool = False


@dataclass(frozen=True)
class ManagerTeamAppearance:
    """Links a manager to a specific team in a single league season."""

    season: int
    league_key: str
    team_key: str
    team_id: str
    team_name: str
    nickname: str
    is_commissioner: bool = False
    is_comanager: bool = False


@dataclass
class ManagerProfile:
    """Canonical person record normalized by permanent Yahoo GUID."""

    guid: str
    canonical_name: str
    guid_is_synthetic: bool = False
    nicknames: list[str] = field(default_factory=list)
    emails: list[str] = field(default_factory=list)
    image_url: str | None = None
    team_history: list[ManagerTeamAppearance] = field(default_factory=list)

    @property
    def team_names(self) -> list[str]:
        """Return distinct team names used by this manager across seasons."""
        seen: list[str] = []
        for appearance in self.team_history:
            if appearance.team_name and appearance.team_name not in seen:
                seen.append(appearance.team_name)
        return seen

    @property
    def seasons(self) -> list[int]:
        """Return distinct seasons participated in, sorted descending."""
        return sorted({a.season for a in self.team_history}, reverse=True)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["team_names"] = self.team_names
        data["seasons"] = self.seasons
        return data


@dataclass
class LeagueMetadata:
    """Season-level Yahoo league metadata, including prior-season renew link."""

    league_key: str
    league_id: str
    name: str
    season: int
    game_code: str = "nfl"
    num_teams: int = 0
    start_week: int = 1
    end_week: int = 17
    current_week: int = 1
    is_finished: bool = False
    renew_raw: str | None = None
    prior_league_key: str | None = None
    renewed_raw: str | None = None
    scoring_type: str | None = None
    url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TeamStanding:
    """Final (or current) season standing entry for a team."""

    league_key: str
    season: int
    team_key: str
    team_id: str
    team_name: str
    manager_guid: str
    manager_guids: list[str] = field(default_factory=list)
    manager_nickname: str = ""
    rank: int | None = None
    playoff_seed: int | None = None
    wins: int = 0
    losses: int = 0
    ties: int = 0
    win_percentage: float = 0.0
    points_for: float = 0.0
    points_against: float = 0.0
    waiver_priority: int | None = None
    number_of_moves: int = 0
    number_of_trades: int = 0
    draft_grade: str | None = None
    team_logo_url: str | None = None
    managers: list[RawManagerInfo] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MatchupTeam:
    """One team's side of a weekly head-to-head matchup."""

    team_key: str
    team_id: str
    team_name: str
    manager_guid: str
    manager_guids: list[str] = field(default_factory=list)
    points: float = 0.0
    projected_points: float | None = None
    win_probability: float | None = None
    managers: list[RawManagerInfo] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Matchup:
    """Single weekly head-to-head matchup."""

    league_key: str
    season: int
    week: int
    teams: list[MatchupTeam] = field(default_factory=list)
    week_start: str | None = None
    week_end: str | None = None
    status: str | None = None
    is_playoffs: bool = False
    is_consolation: bool = False
    is_tied: bool = False
    winner_team_key: str | None = None
    winner_manager_guid: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DraftPick:
    """Single draft pick in a league season."""

    league_key: str
    season: int
    pick: int
    round: int
    team_key: str
    player_key: str
    manager_guid: str = ""
    manager_guids: list[str] = field(default_factory=list)
    team_name: str = ""
    cost: int | None = None
    player_name: str | None = None
    player_position: str | None = None
    editorial_team_abbr: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SeasonData:
    """Complete downloaded dataset for one NFL fantasy season."""

    metadata: LeagueMetadata
    standings: list[TeamStanding] = field(default_factory=list)
    matchups: list[Matchup] = field(default_factory=list)
    draft_picks: list[DraftPick] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "metadata": self.metadata.to_dict(),
            "standings": [s.to_dict() for s in self.standings],
            "matchups": [m.to_dict() for m in self.matchups],
            "draft_picks": [d.to_dict() for d in self.draft_picks],
        }


@dataclass
class LeagueHistory:
    """Full multi-season crawl result with GUID-normalized manager directory."""

    starting_league_key: str
    seasons: list[SeasonData] = field(default_factory=list)
    managers: dict[str, ManagerProfile] = field(default_factory=dict)

    @property
    def league_keys(self) -> list[str]:
        return [s.metadata.league_key for s in self.seasons]

    def to_dict(self) -> dict[str, Any]:
        return {
            "starting_league_key": self.starting_league_key,
            "league_keys": self.league_keys,
            "seasons": [s.to_dict() for s in self.seasons],
            "managers": {
                guid: profile.to_dict()
                for guid, profile in self.managers.items()
            },
        }
