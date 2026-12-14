"""Multi-season Yahoo Fantasy NFL history crawler.

Starts at a current NFL league key, walks backward through every prior season
via Yahoo's `renew` field, downloads final standings, weekly matchups, and draft
picks (`?format=json`), and normalizes all managers by their permanent Yahoo GUID.
"""

from __future__ import annotations

from typing import Mapping

from .client import YahooFantasyClient
from .models import LeagueHistory, LeagueMetadata, Matchup, SeasonData
from .normalizer import ManagerRegistry
from .parsers import (
    parse_draft_results,
    parse_players,
    parse_scoreboard,
    parse_standings,
)


class LeagueHistoryCrawler:
    """Walks backward through Yahoo NFL league history via the `renew` chain."""

    def __init__(
        self,
        client: YahooFantasyClient,
        *,
        include_future_weeks: bool = False,
        enrich_players: bool = False,
        max_seasons: int | None = None,
    ) -> None:
        self._client = client
        self._include_future_weeks = include_future_weeks
        self._enrich_players = enrich_players
        self._max_seasons = max_seasons

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        **kwargs,
    ) -> "LeagueHistoryCrawler":
        """Create a crawler backed by a YahooFantasyClient configured from env vars."""
        client = YahooFantasyClient.from_env(environ=environ)
        return cls(client=client, **kwargs)

    def crawl(self, starting_league_key: str) -> LeagueHistory:
        """Crawl from `starting_league_key` backward through every `renew` season."""
        cleaned_start = starting_league_key.strip()
        if not cleaned_start:
            raise ValueError("starting_league_key must be a non-empty string.")

        registry = ManagerRegistry()
        seasons: list[SeasonData] = []
        visited: set[str] = set()
        current_key: str | None = cleaned_start

        while current_key is not None:
            if current_key in visited:
                # Guard against malformed cycles in Yahoo's renew metadata.
                break
            if self._max_seasons is not None and len(seasons) >= self._max_seasons:
                break

            visited.add(current_key)
            season_data = self.crawl_season(current_key, registry=registry)
            seasons.append(season_data)
            current_key = season_data.metadata.prior_league_key

        return LeagueHistory(
            starting_league_key=cleaned_start,
            seasons=seasons,
            managers=registry.profiles,
        )

    def crawl_season(
        self,
        league_key: str,
        *,
        registry: ManagerRegistry | None = None,
    ) -> SeasonData:
        """Download standings, weekly matchups, and draft picks for one season."""
        active_registry = registry if registry is not None else ManagerRegistry()

        # Standings payload includes full league metadata (including `renew`,
        # `start_week`, `end_week`, `current_week`, and `is_finished`).
        standings_payload = self._client.get_league_standings(league_key)
        metadata, standings = parse_standings(standings_payload)
        active_registry.normalize_standings(standings)

        # Download weekly matchups for every completed/active week in the season.
        last_week = self._determine_last_week(metadata)
        all_matchups: list[Matchup] = []
        for week in range(metadata.start_week, last_week + 1):
            scoreboard_payload = self._client.get_league_scoreboard(
                league_key, week=week
            )
            _, week_matchups = parse_scoreboard(scoreboard_payload)
            all_matchups.extend(week_matchups)
        active_registry.normalize_matchups(all_matchups)

        # Download draft picks and link each pick to the normalized manager GUID.
        draft_payload = self._client.get_league_draft_results(league_key)
        _, draft_picks = parse_draft_results(draft_payload)
        active_registry.normalize_draft_picks(draft_picks)

        if self._enrich_players and draft_picks:
            player_keys = [p.player_key for p in draft_picks if p.player_key]
            player_lookup: dict[str, dict[str, str | None]] = {}
            for batch_payload in self._client.get_players_batch(
                league_key, player_keys
            ):
                player_lookup.update(parse_players(batch_payload))
            for pick in draft_picks:
                info = player_lookup.get(pick.player_key)
                if info:
                    pick.player_name = info.get("player_name")
                    pick.player_position = info.get("player_position")
                    pick.editorial_team_abbr = info.get("editorial_team_abbr")

        return SeasonData(
            metadata=metadata,
            standings=standings,
            matchups=all_matchups,
            draft_picks=draft_picks,
        )

    def _determine_last_week(self, metadata: LeagueMetadata) -> int:
        if self._include_future_weeks or metadata.is_finished:
            return metadata.end_week
        if metadata.current_week > 0:
            return min(metadata.end_week, metadata.current_week)
        return metadata.end_week
