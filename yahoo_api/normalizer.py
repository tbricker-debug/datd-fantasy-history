"""Manager normalization across seasons using permanent Yahoo GUIDs.

Team names and even nicknames can change from year to year, while a Yahoo user's
`guid` stays permanent. `ManagerRegistry` maps every team appearance, standing,
matchup side, and draft pick back to a single canonical `ManagerProfile`.
"""

from __future__ import annotations

from .models import (
    DraftPick,
    ManagerProfile,
    ManagerTeamAppearance,
    Matchup,
    RawManagerInfo,
    TeamStanding,
)

_HIDDEN_GUID_MARKERS = {"", "--", "--hidden--", "hidden", "none", "null"}


def normalize_guid(raw_guid: str | None, *, fallback_team_key: str) -> tuple[str, bool]:
    """Return `(canonical_guid, is_synthetic)`.

    Valid permanent Yahoo GUIDs are trimmed and returned as-is (`is_synthetic=False`).
    Missing or hidden legacy GUIDs receive a deterministic synthetic identifier
    scoped to `fallback_team_key` (`is_synthetic=True`) so unrelated unknown
    managers are never accidentally merged.
    """
    cleaned = (raw_guid or "").strip()
    if cleaned.lower() in _HIDDEN_GUID_MARKERS:
        return f"missing-guid:{fallback_team_key}", True
    return cleaned, False


class ManagerRegistry:
    """Tracks unique managers across multiple seasons by permanent Yahoo GUID."""

    def __init__(self) -> None:
        self._profiles: dict[str, ManagerProfile] = {}
        # Track the newest season seen for each GUID so canonical_name and image_url
        # always reflect the most recent season even if seasons are registered out of order.
        self._latest_season_by_guid: dict[str, int] = {}
        # Map team_key -> (primary_guid, all_guids, team_name) for resolving matchups & draft picks.
        self._team_index: dict[str, tuple[str, list[str], str]] = {}

    @property
    def profiles(self) -> dict[str, ManagerProfile]:
        """Return a copy of all normalized manager profiles keyed by GUID."""
        return dict(self._profiles)

    def get_profile(self, guid: str) -> ManagerProfile | None:
        return self._profiles.get(guid)

    def get_primary_guid_for_team(self, team_key: str) -> str | None:
        entry = self._team_index.get(team_key)
        return entry[0] if entry else None

    def register_team(
        self,
        *,
        season: int,
        league_key: str,
        team_key: str,
        team_id: str,
        team_name: str,
        managers: list[RawManagerInfo],
    ) -> tuple[str, list[str]]:
        """Register a team's manager(s) and return `(primary_guid, all_guids)`."""
        if not managers:
            synthetic_guid, is_synthetic = normalize_guid(
                None, fallback_team_key=team_key
            )
            self._upsert_profile(
                guid=synthetic_guid,
                is_synthetic=is_synthetic,
                season=season,
                league_key=league_key,
                team_key=team_key,
                team_id=team_id,
                team_name=team_name,
                nickname=team_name or f"Team {team_id}",
                email=None,
                image_url=None,
                is_commissioner=False,
                is_comanager=False,
            )
            self._team_index[team_key] = (synthetic_guid, [synthetic_guid], team_name)
            return synthetic_guid, [synthetic_guid]

        resolved_pairs: list[tuple[str, RawManagerInfo]] = []
        for idx, mgr in enumerate(managers):
            fallback = (
                team_key if idx == 0 else f"{team_key}:mgr:{mgr.manager_id or idx}"
            )
            guid, is_synthetic = normalize_guid(mgr.guid, fallback_team_key=fallback)
            self._upsert_profile(
                guid=guid,
                is_synthetic=is_synthetic,
                season=season,
                league_key=league_key,
                team_key=team_key,
                team_id=team_id,
                team_name=team_name,
                nickname=mgr.nickname or team_name,
                email=mgr.email,
                image_url=mgr.image_url,
                is_commissioner=mgr.is_commissioner,
                is_comanager=mgr.is_comanager,
            )
            resolved_pairs.append((guid, mgr))

        primary_guid = next(
            (guid for guid, mgr in resolved_pairs if not mgr.is_comanager),
            resolved_pairs[0][0],
        )
        all_guids = list(dict.fromkeys(guid for guid, _ in resolved_pairs))
        self._team_index[team_key] = (primary_guid, all_guids, team_name)
        return primary_guid, all_guids

    def _upsert_profile(
        self,
        *,
        guid: str,
        is_synthetic: bool,
        season: int,
        league_key: str,
        team_key: str,
        team_id: str,
        team_name: str,
        nickname: str,
        email: str | None,
        image_url: str | None,
        is_commissioner: bool,
        is_comanager: bool,
    ) -> ManagerProfile:
        profile = self._profiles.get(guid)
        if profile is None:
            profile = ManagerProfile(
                guid=guid,
                canonical_name=nickname or team_name or guid,
                guid_is_synthetic=is_synthetic,
                nicknames=[nickname] if nickname else [],
                emails=[email] if email else [],
                image_url=image_url,
            )
            self._profiles[guid] = profile
            self._latest_season_by_guid[guid] = season
        else:
            latest_seen = self._latest_season_by_guid.get(guid, -1)
            if season >= latest_seen:
                self._latest_season_by_guid[guid] = season
                if nickname:
                    profile.canonical_name = nickname
                if image_url:
                    profile.image_url = image_url
            elif not profile.image_url and image_url:
                profile.image_url = image_url

            if nickname and nickname not in profile.nicknames:
                profile.nicknames.append(nickname)
            if email and email not in profile.emails:
                profile.emails.append(email)

        appearance = ManagerTeamAppearance(
            season=season,
            league_key=league_key,
            team_key=team_key,
            team_id=team_id,
            team_name=team_name,
            nickname=nickname,
            is_commissioner=is_commissioner,
            is_comanager=is_comanager,
        )
        already_recorded = any(
            existing.team_key == team_key
            and existing.is_comanager == is_comanager
            for existing in profile.team_history
        )
        if not already_recorded:
            profile.team_history.append(appearance)
            profile.team_history.sort(
                key=lambda a: (a.season, a.league_key, a.team_key), reverse=True
            )

        return profile

    def normalize_standings(self, standings: list[TeamStanding]) -> list[TeamStanding]:
        """Normalize manager GUIDs across a season's standings in place."""
        for standing in standings:
            primary_guid, all_guids = self.register_team(
                season=standing.season,
                league_key=standing.league_key,
                team_key=standing.team_key,
                team_id=standing.team_id,
                team_name=standing.team_name,
                managers=standing.managers,
            )
            standing.manager_guid = primary_guid
            standing.manager_guids = all_guids
            profile = self._profiles[primary_guid]
            if not standing.manager_nickname:
                standing.manager_nickname = profile.canonical_name
        return standings

    def normalize_matchups(self, matchups: list[Matchup]) -> list[Matchup]:
        """Normalize manager GUIDs on every matchup team and winner."""
        for matchup in matchups:
            for team in matchup.teams:
                if team.managers:
                    primary_guid, all_guids = self.register_team(
                        season=matchup.season,
                        league_key=matchup.league_key,
                        team_key=team.team_key,
                        team_id=team.team_id,
                        team_name=team.team_name,
                        managers=team.managers,
                    )
                    team.manager_guid = primary_guid
                    team.manager_guids = all_guids
                elif team.team_key in self._team_index:
                    primary_guid, all_guids, _ = self._team_index[team.team_key]
                    team.manager_guid = primary_guid
                    team.manager_guids = list(all_guids)
                else:
                    primary_guid, all_guids = self.register_team(
                        season=matchup.season,
                        league_key=matchup.league_key,
                        team_key=team.team_key,
                        team_id=team.team_id,
                        team_name=team.team_name,
                        managers=[],
                    )
                    team.manager_guid = primary_guid
                    team.manager_guids = all_guids

            if matchup.winner_team_key:
                winner_guid: str | None = None
                for team in matchup.teams:
                    if team.team_key == matchup.winner_team_key:
                        winner_guid = team.manager_guid
                        break
                if winner_guid is None:
                    winner_guid = self.get_primary_guid_for_team(
                        matchup.winner_team_key
                    )
                matchup.winner_manager_guid = winner_guid

        return matchups

    def normalize_draft_picks(self, draft_picks: list[DraftPick]) -> list[DraftPick]:
        """Link every draft pick's team_key to its normalized permanent manager GUID."""
        for pick in draft_picks:
            entry = self._team_index.get(pick.team_key)
            if entry is not None:
                primary_guid, all_guids, team_name = entry
                pick.manager_guid = primary_guid
                pick.manager_guids = list(all_guids)
                if not pick.team_name:
                    pick.team_name = team_name
            elif pick.team_key:
                synthetic_guid, _ = normalize_guid(
                    None, fallback_team_key=pick.team_key
                )
                pick.manager_guid = synthetic_guid
                pick.manager_guids = [synthetic_guid]
        return draft_picks
