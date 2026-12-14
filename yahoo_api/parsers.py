"""Defensive parsers for Yahoo Fantasy Sports API v2 ?format=json payloads.

Yahoo's JSON representation is converted from XML and contains several quirks:
- Numeric-keyed dicts ("0", "1", ..., "count") instead of JSON arrays.
- Lists of single-key dicts mixed with empty placeholder lists `[]`.
- Nested `"0"` wrapper dicts inside `scoreboard` and `matchup`.
- `renew` keys formatted with underscores (`"423_987654"`) instead of `".l."`.
"""

from __future__ import annotations

import re
from typing import Any

from .exceptions import YahooParseError
from .models import (
    DraftPick,
    LeagueMetadata,
    Matchup,
    MatchupTeam,
    RawManagerInfo,
    TeamStanding,
)

_RENEW_UNDERSCORE_RE = re.compile(r"^(?P<game_id>\d+)_(?P<league_id>\d+)$")
_LEAGUE_KEY_RE = re.compile(r"^(?P<game_id>\d+)\.l\.(?P<league_id>\d+)$")


def parse_renew_league_key(renew: Any) -> str | None:
    """Convert Yahoo's `renew` field (e.g. '423_987654') into a league_key ('423.l.987654').

    Returns None when there is no prior season (None, empty string, empty list).
    """
    if renew is None or renew == "" or renew == []:
        return None
    if not isinstance(renew, str):
        raise YahooParseError(f"Unsupported renew field value: {renew!r}")

    cleaned = renew.strip()
    if not cleaned:
        return None

    underscore_match = _RENEW_UNDERSCORE_RE.match(cleaned)
    if underscore_match:
        return (
            f"{underscore_match.group('game_id')}.l."
            f"{underscore_match.group('league_id')}"
        )

    if _LEAGUE_KEY_RE.match(cleaned):
        return cleaned

    raise YahooParseError(f"Unrecognized Yahoo renew format: {renew!r}")


def _iter_indexed_collection(container: Any) -> list[Any]:
    """Iterate Yahoo numeric-keyed dicts ('0', '1', ..., 'count') or lists in order."""
    if isinstance(container, list):
        return list(container)
    if isinstance(container, dict):
        indexed: list[tuple[int, Any]] = []
        for key, value in container.items():
            if key == "count":
                continue
            try:
                idx = int(key)
            except (TypeError, ValueError):
                continue
            indexed.append((idx, value))
        indexed.sort(key=lambda pair: pair[0])
        return [value for _, value in indexed]
    return []


def _flatten_yahoo_dict_list(items: Any) -> dict[str, Any]:
    """Merge Yahoo's list of single-key dicts (ignoring empty lists `[]`)."""
    merged: dict[str, Any] = {}
    if isinstance(items, dict):
        return dict(items)
    if not isinstance(items, list):
        return merged
    for element in items:
        if isinstance(element, dict):
            merged.update(element)
    return merged


def _to_int(value: Any, default: int | None = None) -> int | None:
    if value is None or value == "" or value == []:
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return default


def _to_float(value: Any, default: float | None = None) -> float | None:
    if value is None or value == "" or value == []:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes"}
    return False


def _extract_league_array(payload: dict[str, Any]) -> list[Any]:
    if not isinstance(payload, dict):
        raise YahooParseError("Yahoo payload must be a JSON object.")
    fc = payload.get("fantasy_content")
    if not isinstance(fc, dict):
        raise YahooParseError("Missing 'fantasy_content' object in Yahoo payload.")
    league = fc.get("league")
    if isinstance(league, list) and league:
        return league
    if isinstance(league, dict):
        return [league]
    raise YahooParseError("Missing or empty 'league' entry in Yahoo payload.")


def _extract_team_logo_url(team_meta: dict[str, Any]) -> str | None:
    logos = team_meta.get("team_logos")
    if isinstance(logos, list):
        for entry in logos:
            if isinstance(entry, dict):
                logo = entry.get("team_logo", entry)
                if isinstance(logo, dict) and logo.get("url"):
                    return str(logo["url"])
    return None


def parse_managers(managers_field: Any) -> list[RawManagerInfo]:
    """Parse Yahoo's team `managers` list/dict into RawManagerInfo entries."""
    raw_entries: list[dict[str, Any]] = []
    if isinstance(managers_field, list):
        for item in managers_field:
            if isinstance(item, dict):
                mgr = item.get("manager", item)
                if isinstance(mgr, dict):
                    raw_entries.append(mgr)
    elif isinstance(managers_field, dict):
        if "manager" in managers_field and isinstance(managers_field["manager"], dict):
            raw_entries.append(managers_field["manager"])
        else:
            for item in _iter_indexed_collection(managers_field):
                if isinstance(item, dict):
                    mgr = item.get("manager", item)
                    if isinstance(mgr, dict):
                        raw_entries.append(mgr)

    parsed: list[RawManagerInfo] = []
    for mgr in raw_entries:
        guid = str(mgr.get("guid") or "").strip()
        nickname = str(mgr.get("nickname") or "").strip()
        manager_id = str(mgr.get("manager_id") or "").strip()
        email_val = mgr.get("email")
        email = str(email_val).strip() if isinstance(email_val, str) and email_val.strip() else None
        img_val = mgr.get("image_url")
        image_url = str(img_val).strip() if isinstance(img_val, str) and img_val.strip() else None

        parsed.append(
            RawManagerInfo(
                guid=guid,
                nickname=nickname,
                manager_id=manager_id,
                email=email,
                image_url=image_url,
                is_commissioner=_to_bool(mgr.get("is_commissioner")),
                is_comanager=_to_bool(mgr.get("is_comanager")),
            )
        )
    return parsed


def parse_league_metadata(payload: dict[str, Any]) -> LeagueMetadata:
    """Parse league metadata (including `renew` prior-season pointer)."""
    league_parts = _extract_league_array(payload)
    meta = league_parts[0]
    if not isinstance(meta, dict):
        raise YahooParseError("League metadata block is not a dict.")

    league_key = str(meta.get("league_key") or "").strip()
    if not league_key:
        raise YahooParseError("League metadata missing 'league_key'.")

    season = _to_int(meta.get("season"))
    if season is None:
        raise YahooParseError(
            f"League metadata for {league_key} missing valid 'season'."
        )

    renew_raw_val = meta.get("renew")
    renew_raw = (
        renew_raw_val.strip()
        if isinstance(renew_raw_val, str) and renew_raw_val.strip()
        else None
    )
    prior_league_key = parse_renew_league_key(renew_raw_val)

    renewed_val = meta.get("renewed")
    renewed_raw = (
        renewed_val.strip()
        if isinstance(renewed_val, str) and renewed_val.strip()
        else None
    )

    return LeagueMetadata(
        league_key=league_key,
        league_id=str(meta.get("league_id") or "").strip(),
        name=str(meta.get("name") or "").strip(),
        season=season,
        game_code=str(meta.get("game_code") or "nfl").strip(),
        num_teams=_to_int(meta.get("num_teams"), 0) or 0,
        start_week=_to_int(meta.get("start_week"), 1) or 1,
        end_week=_to_int(meta.get("end_week"), 17) or 17,
        current_week=_to_int(meta.get("current_week"), 1) or 1,
        is_finished=_to_bool(meta.get("is_finished")),
        renew_raw=renew_raw,
        prior_league_key=prior_league_key,
        renewed_raw=renewed_raw,
        scoring_type=(
            str(meta["scoring_type"]).strip() if meta.get("scoring_type") else None
        ),
        url=str(meta["url"]).strip() if meta.get("url") else None,
    )


def _split_team_entry(team_entry: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Split a Yahoo `team` block into (core_metadata_dict, extra_sections_dict)."""
    if isinstance(team_entry, dict) and "team" in team_entry:
        team_block = team_entry["team"]
    else:
        team_block = team_entry

    if not isinstance(team_block, list) or not team_block:
        raise YahooParseError(f"Unexpected Yahoo team structure: {team_entry!r}")

    core_meta = _flatten_yahoo_dict_list(team_block[0])
    extras: dict[str, Any] = {}
    for section in team_block[1:]:
        if isinstance(section, dict):
            extras.update(section)
    return core_meta, extras


def parse_standings(payload: dict[str, Any]) -> tuple[LeagueMetadata, list[TeamStanding]]:
    """Parse `/league/{league_key}/standings?format=json` payload."""
    metadata = parse_league_metadata(payload)
    league_parts = _extract_league_array(payload)

    standings_wrapper: Any = None
    for part in league_parts[1:]:
        if isinstance(part, dict) and "standings" in part:
            standings_wrapper = part["standings"]
            break

    if standings_wrapper is None:
        raise YahooParseError(
            f"Missing 'standings' block in payload for {metadata.league_key}."
        )

    teams_container: Any = None
    if isinstance(standings_wrapper, list):
        for item in standings_wrapper:
            if isinstance(item, dict) and "teams" in item:
                teams_container = item["teams"]
                break
    elif isinstance(standings_wrapper, dict):
        if "teams" in standings_wrapper:
            teams_container = standings_wrapper["teams"]
        elif "0" in standings_wrapper and isinstance(standings_wrapper["0"], dict):
            teams_container = standings_wrapper["0"].get("teams")

    if teams_container is None:
        return metadata, []

    standings: list[TeamStanding] = []
    for raw_team in _iter_indexed_collection(teams_container):
        core, extras = _split_team_entry(raw_team)
        team_key = str(core.get("team_key") or "").strip()
        team_id = str(core.get("team_id") or "").strip()
        team_name = str(core.get("name") or "").strip()
        managers = parse_managers(core.get("managers"))

        team_standings = extras.get("team_standings") or {}
        if not isinstance(team_standings, dict):
            team_standings = {}
        outcomes = team_standings.get("outcome_totals") or {}
        if not isinstance(outcomes, dict):
            outcomes = {}

        team_points = extras.get("team_points") or {}
        points_for_val = team_standings.get("points_for")
        if points_for_val is None and isinstance(team_points, dict):
            points_for_val = team_points.get("total")

        primary_manager = _select_primary_manager(managers)
        standings.append(
            TeamStanding(
                league_key=metadata.league_key,
                season=metadata.season,
                team_key=team_key,
                team_id=team_id,
                team_name=team_name,
                manager_guid=primary_manager.guid if primary_manager else "",
                manager_guids=[m.guid for m in managers if m.guid],
                manager_nickname=primary_manager.nickname if primary_manager else "",
                rank=_to_int(team_standings.get("rank")),
                playoff_seed=_to_int(team_standings.get("playoff_seed")),
                wins=_to_int(outcomes.get("wins"), 0) or 0,
                losses=_to_int(outcomes.get("losses"), 0) or 0,
                ties=_to_int(outcomes.get("ties"), 0) or 0,
                win_percentage=_to_float(outcomes.get("percentage"), 0.0) or 0.0,
                points_for=_to_float(points_for_val, 0.0) or 0.0,
                points_against=_to_float(team_standings.get("points_against"), 0.0)
                or 0.0,
                waiver_priority=_to_int(core.get("waiver_priority")),
                number_of_moves=_to_int(core.get("number_of_moves"), 0) or 0,
                number_of_trades=_to_int(core.get("number_of_trades"), 0) or 0,
                draft_grade=(
                    str(core["draft_grade"]).strip() if core.get("draft_grade") else None
                ),
                team_logo_url=_extract_team_logo_url(core),
                managers=managers,
            )
        )

    standings.sort(
        key=lambda s: (
            s.rank is None,
            s.rank if s.rank is not None else 9999,
            s.team_id,
        )
    )
    return metadata, standings


def _select_primary_manager(managers: list[RawManagerInfo]) -> RawManagerInfo | None:
    if not managers:
        return None
    for mgr in managers:
        if not mgr.is_comanager:
            return mgr
    return managers[0]


def parse_scoreboard(payload: dict[str, Any]) -> tuple[LeagueMetadata, list[Matchup]]:
    """Parse `/league/{league_key}/scoreboard;week={week}?format=json` payload."""
    metadata = parse_league_metadata(payload)
    league_parts = _extract_league_array(payload)

    scoreboard: Any = None
    for part in league_parts[1:]:
        if isinstance(part, dict) and "scoreboard" in part:
            scoreboard = part["scoreboard"]
            break

    if scoreboard is None:
        raise YahooParseError(
            f"Missing 'scoreboard' block in payload for {metadata.league_key}."
        )

    scoreboard_week: int | None = None
    matchups_container: Any = None
    if isinstance(scoreboard, dict):
        scoreboard_week = _to_int(scoreboard.get("week"))
        if "matchups" in scoreboard:
            matchups_container = scoreboard["matchups"]
        elif "0" in scoreboard and isinstance(scoreboard["0"], dict):
            matchups_container = scoreboard["0"].get("matchups")
    elif isinstance(scoreboard, list):
        for item in scoreboard:
            if isinstance(item, dict):
                if "week" in item and scoreboard_week is None:
                    scoreboard_week = _to_int(item.get("week"))
                if "matchups" in item:
                    matchups_container = item["matchups"]

    if matchups_container is None:
        return metadata, []

    matchups: list[Matchup] = []
    for raw_entry in _iter_indexed_collection(matchups_container):
        if isinstance(raw_entry, dict) and "matchup" in raw_entry:
            raw_matchup = raw_entry["matchup"]
        else:
            raw_matchup = raw_entry

        if not isinstance(raw_matchup, dict):
            continue

        week = _to_int(raw_matchup.get("week"), scoreboard_week)
        if week is None:
            week = metadata.current_week

        teams_container: Any = None
        if "teams" in raw_matchup:
            teams_container = raw_matchup["teams"]
        elif "0" in raw_matchup and isinstance(raw_matchup["0"], dict):
            teams_container = raw_matchup["0"].get("teams")

        parsed_teams: list[MatchupTeam] = []
        for raw_team in _iter_indexed_collection(teams_container):
            core, extras = _split_team_entry(raw_team)
            managers = parse_managers(core.get("managers"))
            primary_mgr = _select_primary_manager(managers)

            team_points = extras.get("team_points") or {}
            proj_points = extras.get("team_projected_points") or {}

            parsed_teams.append(
                MatchupTeam(
                    team_key=str(core.get("team_key") or "").strip(),
                    team_id=str(core.get("team_id") or "").strip(),
                    team_name=str(core.get("name") or "").strip(),
                    manager_guid=primary_mgr.guid if primary_mgr else "",
                    manager_guids=[m.guid for m in managers if m.guid],
                    points=_to_float(
                        team_points.get("total")
                        if isinstance(team_points, dict)
                        else None,
                        0.0,
                    )
                    or 0.0,
                    projected_points=_to_float(
                        proj_points.get("total")
                        if isinstance(proj_points, dict)
                        else None
                    ),
                    win_probability=_to_float(extras.get("win_probability")),
                    managers=managers,
                )
            )

        winner_team_key_val = raw_matchup.get("winner_team_key")
        winner_team_key = (
            str(winner_team_key_val).strip()
            if isinstance(winner_team_key_val, str) and winner_team_key_val.strip()
            else None
        )
        winner_manager_guid: str | None = None
        if winner_team_key:
            for team in parsed_teams:
                if team.team_key == winner_team_key:
                    winner_manager_guid = team.manager_guid or None
                    break

        matchups.append(
            Matchup(
                league_key=metadata.league_key,
                season=metadata.season,
                week=week,
                teams=parsed_teams,
                week_start=(
                    str(raw_matchup["week_start"]).strip()
                    if raw_matchup.get("week_start")
                    else None
                ),
                week_end=(
                    str(raw_matchup["week_end"]).strip()
                    if raw_matchup.get("week_end")
                    else None
                ),
                status=(
                    str(raw_matchup["status"]).strip()
                    if raw_matchup.get("status")
                    else None
                ),
                is_playoffs=_to_bool(raw_matchup.get("is_playoffs")),
                is_consolation=_to_bool(raw_matchup.get("is_consolation")),
                is_tied=_to_bool(raw_matchup.get("is_tied")),
                winner_team_key=winner_team_key,
                winner_manager_guid=winner_manager_guid,
            )
        )

    return metadata, matchups


def parse_draft_results(payload: dict[str, Any]) -> tuple[LeagueMetadata, list[DraftPick]]:
    """Parse `/league/{league_key}/draftresults?format=json` payload."""
    metadata = parse_league_metadata(payload)
    league_parts = _extract_league_array(payload)

    draft_container: Any = None
    for part in league_parts[1:]:
        if isinstance(part, dict) and "draft_results" in part:
            draft_container = part["draft_results"]
            break

    if draft_container is None:
        return metadata, []

    picks: list[DraftPick] = []
    for raw_entry in _iter_indexed_collection(draft_container):
        if isinstance(raw_entry, dict) and "draft_result" in raw_entry:
            result = raw_entry["draft_result"]
        else:
            result = raw_entry

        if not isinstance(result, dict):
            continue

        pick_num = _to_int(result.get("pick"))
        round_num = _to_int(result.get("round"))
        if pick_num is None or round_num is None:
            continue

        picks.append(
            DraftPick(
                league_key=metadata.league_key,
                season=metadata.season,
                pick=pick_num,
                round=round_num,
                team_key=str(result.get("team_key") or "").strip(),
                player_key=str(result.get("player_key") or "").strip(),
                cost=_to_int(result.get("cost")),
            )
        )

    picks.sort(key=lambda p: (p.pick, p.round))
    return metadata, picks


def parse_players(payload: dict[str, Any]) -> dict[str, dict[str, str | None]]:
    """Parse `/league/{league_key}/players;player_keys=...` into a player_key lookup map."""
    league_parts = _extract_league_array(payload)
    players_container: Any = None
    for part in league_parts[1:]:
        if isinstance(part, dict) and "players" in part:
            players_container = part["players"]
            break

    if players_container is None:
        return {}

    players_map: dict[str, dict[str, str | None]] = {}
    for raw_entry in _iter_indexed_collection(players_container):
        if isinstance(raw_entry, dict) and "player" in raw_entry:
            player_block = raw_entry["player"]
        else:
            player_block = raw_entry

        if not isinstance(player_block, list) or not player_block:
            continue
        core = _flatten_yahoo_dict_list(player_block[0])
        player_key = str(core.get("player_key") or "").strip()
        if not player_key:
            continue

        name_obj = core.get("name")
        full_name: str | None = None
        if isinstance(name_obj, dict):
            full_name = str(name_obj.get("full") or "").strip() or None
        elif isinstance(name_obj, str):
            full_name = name_obj.strip() or None

        display_pos = (
            str(core["display_position"]).strip()
            if core.get("display_position")
            else None
        )
        team_abbr = (
            str(core["editorial_team_abbr"]).strip()
            if core.get("editorial_team_abbr")
            else None
        )
        players_map[player_key] = {
            "player_name": full_name,
            "player_position": display_pos,
            "editorial_team_abbr": team_abbr,
        }

    return players_map
