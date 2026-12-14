"""CRUD and upsert helpers for storing multi-year fantasy football data."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from yahoo_api.models import LeagueHistory


def upsert_manager(
    conn: sqlite3.Connection,
    guid: str,
    nickname: str,
    *,
    email: str | None = None,
    image_url: str | None = None,
    commit: bool = True,
) -> None:
    """Insert or update a fantasy manager keyed by Yahoo GUID."""
    if not guid or not guid.strip():
        raise ValueError("Manager guid must be a non-empty string.")
    if not nickname or not nickname.strip():
        raise ValueError("Manager nickname must be a non-empty string.")

    conn.execute(
        """
        INSERT INTO managers (guid, nickname, email, image_url)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(guid) DO UPDATE SET
            nickname = excluded.nickname,
            email = COALESCE(excluded.email, managers.email),
            image_url = COALESCE(excluded.image_url, managers.image_url)
        """,
        (guid.strip(), nickname.strip(), email, image_url),
    )
    if commit:
        conn.commit()


def upsert_season(
    conn: sqlite3.Connection,
    year: int,
    *,
    league_key: str | None = None,
    name: str | None = None,
    num_teams: int | None = None,
    is_finished: bool = True,
    commit: bool = True,
) -> None:
    """Insert or update a fantasy football season."""
    if not isinstance(year, int) or isinstance(year, bool):
        raise ValueError("Season year must be an integer.")
    if num_teams is not None and num_teams < 2:
        raise ValueError("num_teams must be at least 2 when provided.")

    conn.execute(
        """
        INSERT INTO seasons (year, league_key, name, num_teams, is_finished)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(year) DO UPDATE SET
            league_key = COALESCE(excluded.league_key, seasons.league_key),
            name = COALESCE(excluded.name, seasons.name),
            num_teams = COALESCE(excluded.num_teams, seasons.num_teams),
            is_finished = excluded.is_finished
        """,
        (year, league_key, name, num_teams, int(bool(is_finished))),
    )
    if commit:
        conn.commit()


def upsert_team_season(
    conn: sqlite3.Connection,
    season_year: int,
    manager_guid: str,
    *,
    rank: int | None = None,
    wins: int = 0,
    losses: int = 0,
    ties: int = 0,
    points_for: float = 0.0,
    points_against: float = 0.0,
    is_champion: bool = False,
    team_key: str | None = None,
    team_name: str | None = None,
    commit: bool = True,
) -> None:
    """Insert or update a manager's record and stats for a single season."""
    if rank is not None and rank < 1:
        raise ValueError("rank must be >= 1 when provided.")
    if wins < 0 or losses < 0 or ties < 0:
        raise ValueError("wins, losses, and ties must be non-negative.")

    conn.execute(
        """
        INSERT INTO team_seasons (
            season_year,
            manager_guid,
            team_key,
            team_name,
            rank,
            wins,
            losses,
            ties,
            points_for,
            points_against,
            is_champion
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(season_year, manager_guid) DO UPDATE SET
            team_key = COALESCE(excluded.team_key, team_seasons.team_key),
            team_name = COALESCE(excluded.team_name, team_seasons.team_name),
            rank = excluded.rank,
            wins = excluded.wins,
            losses = excluded.losses,
            ties = excluded.ties,
            points_for = excluded.points_for,
            points_against = excluded.points_against,
            is_champion = excluded.is_champion
        """,
        (
            season_year,
            manager_guid,
            team_key,
            team_name,
            rank,
            wins,
            losses,
            ties,
            float(points_for),
            float(points_against),
            int(bool(is_champion)),
        ),
    )
    if commit:
        conn.commit()


def upsert_matchup(
    conn: sqlite3.Connection,
    season_year: int,
    week: int,
    manager1_guid: str,
    manager2_guid: str,
    manager1_points: float,
    manager2_points: float,
    *,
    winner_guid: str | None = None,
    is_tie: bool | None = None,
    is_playoffs: bool = False,
    is_consolation: bool = False,
    commit: bool = True,
) -> int:
    """Insert or update a weekly matchup between two managers.

    Managers are stored in canonical order (manager1_guid < manager2_guid) so
    re-importing the same matchup with swapped arguments updates the existing
    row rather than creating a duplicate.
    """
    if week < 1:
        raise ValueError("week must be >= 1.")
    if manager1_guid == manager2_guid:
        raise ValueError("A manager cannot play against themselves.")

    pts1 = float(manager1_points)
    pts2 = float(manager2_points)

    if winner_guid is not None:
        if winner_guid not in (manager1_guid, manager2_guid):
            raise ValueError("winner_guid must match one of the matchup managers.")
        if is_tie is True:
            raise ValueError("A matchup cannot have both a winner_guid and is_tie=True.")
        resolved_winner: str | None = winner_guid
        resolved_tie = False
    elif is_tie is True:
        resolved_winner = None
        resolved_tie = True
    else:
        if pts1 > pts2:
            resolved_winner = manager1_guid
            resolved_tie = False
        elif pts2 > pts1:
            resolved_winner = manager2_guid
            resolved_tie = False
        else:
            resolved_winner = None
            resolved_tie = True

    if manager1_guid > manager2_guid:
        manager1_guid, manager2_guid = manager2_guid, manager1_guid
        pts1, pts2 = pts2, pts1

    conn.execute(
        """
        INSERT INTO matchups (
            season_year,
            week,
            manager1_guid,
            manager2_guid,
            manager1_points,
            manager2_points,
            winner_guid,
            is_tie,
            is_playoffs,
            is_consolation
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(season_year, week, manager1_guid, manager2_guid) DO UPDATE SET
            manager1_points = excluded.manager1_points,
            manager2_points = excluded.manager2_points,
            winner_guid = excluded.winner_guid,
            is_tie = excluded.is_tie,
            is_playoffs = excluded.is_playoffs,
            is_consolation = excluded.is_consolation
        """,
        (
            season_year,
            week,
            manager1_guid,
            manager2_guid,
            pts1,
            pts2,
            resolved_winner,
            int(resolved_tie),
            int(bool(is_playoffs)),
            int(bool(is_consolation)),
        ),
    )

    row = conn.execute(
        """
        SELECT id FROM matchups
        WHERE season_year = ? AND week = ? AND manager1_guid = ? AND manager2_guid = ?
        """,
        (season_year, week, manager1_guid, manager2_guid),
    ).fetchone()

    if commit:
        conn.commit()
    return int(row["id"])


def get_manager(conn: sqlite3.Connection, guid: str) -> dict[str, Any] | None:
    """Fetch a single manager by GUID."""
    row = conn.execute(
        "SELECT guid, nickname, email, image_url FROM managers WHERE guid = ?",
        (guid,),
    ).fetchone()
    return dict(row) if row is not None else None


def list_managers(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return all managers sorted alphabetically by nickname."""
    rows = conn.execute(
        "SELECT guid, nickname, email, image_url FROM managers ORDER BY nickname ASC, guid ASC"
    ).fetchall()
    return [dict(row) for row in rows]


def list_seasons(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return all seasons sorted by year descending."""
    rows = conn.execute(
        """
        SELECT year, league_key, name, num_teams, is_finished
        FROM seasons
        ORDER BY year DESC
        """
    ).fetchall()
    return [
        {
            "year": row["year"],
            "league_key": row["league_key"],
            "name": row["name"],
            "num_teams": row["num_teams"],
            "is_finished": bool(row["is_finished"]),
        }
        for row in rows
    ]


def get_season_standings(conn: sqlite3.Connection, season_year: int) -> list[dict[str, Any]]:
    """Return team standings for a specific season ordered by rank."""
    rows = conn.execute(
        """
        SELECT
            ts.season_year,
            ts.manager_guid,
            m.nickname,
            ts.team_key,
            ts.team_name,
            ts.rank,
            ts.wins,
            ts.losses,
            ts.ties,
            ts.points_for,
            ts.points_against,
            ts.is_champion
        FROM team_seasons ts
        JOIN managers m ON m.guid = ts.manager_guid
        WHERE ts.season_year = ?
        ORDER BY
            CASE WHEN ts.rank IS NULL THEN 1 ELSE 0 END ASC,
            ts.rank ASC,
            ts.wins DESC,
            ts.points_for DESC
        """,
        (season_year,),
    ).fetchall()
    return [
        {
            "season_year": row["season_year"],
            "manager_guid": row["manager_guid"],
            "nickname": row["nickname"],
            "team_key": row["team_key"],
            "team_name": row["team_name"],
            "rank": row["rank"],
            "wins": row["wins"],
            "losses": row["losses"],
            "ties": row["ties"],
            "points_for": round(float(row["points_for"]), 2),
            "points_against": round(float(row["points_against"]), 2),
            "is_champion": bool(row["is_champion"]),
        }
        for row in rows
    ]


def get_manager_seasons(conn: sqlite3.Connection, manager_guid: str) -> list[dict[str, Any]]:
    """Return all season records for a given manager ordered chronologically."""
    rows = conn.execute(
        """
        SELECT
            ts.season_year,
            ts.manager_guid,
            ts.team_key,
            ts.team_name,
            ts.rank,
            ts.wins,
            ts.losses,
            ts.ties,
            ts.points_for,
            ts.points_against,
            ts.is_champion
        FROM team_seasons ts
        WHERE ts.manager_guid = ?
        ORDER BY ts.season_year ASC
        """,
        (manager_guid,),
    ).fetchall()
    return [
        {
            "season_year": row["season_year"],
            "manager_guid": row["manager_guid"],
            "team_key": row["team_key"],
            "team_name": row["team_name"],
            "rank": row["rank"],
            "wins": row["wins"],
            "losses": row["losses"],
            "ties": row["ties"],
            "points_for": round(float(row["points_for"]), 2),
            "points_against": round(float(row["points_against"]), 2),
            "is_champion": bool(row["is_champion"]),
        }
        for row in rows
    ]


def save_league_history(
    conn: sqlite3.Connection,
    history: LeagueHistory,
    *,
    commit: bool = True,
) -> dict[str, Any]:
    """Persist a crawled ``yahoo_api.LeagueHistory`` into SQLite.

    Upserts managers, seasons, team_seasons, and completed/active matchups
    idempotently in a single transaction (when ``commit=True``).
    """
    ensured_guids: set[str] = set()

    def _ensure_manager(
        guid: str,
        nickname: str,
        *,
        email: str | None = None,
        image_url: str | None = None,
    ) -> None:
        cleaned_guid = guid.strip()
        if not cleaned_guid:
            return
        cleaned_nick = (nickname or "").strip() or cleaned_guid
        upsert_manager(
            conn,
            cleaned_guid,
            cleaned_nick,
            email=email,
            image_url=image_url,
            commit=False,
        )
        ensured_guids.add(cleaned_guid)

    for profile in history.managers.values():
        email = profile.emails[0] if profile.emails else None
        _ensure_manager(
            profile.guid,
            profile.canonical_name,
            email=email,
            image_url=profile.image_url,
        )

    season_years: list[int] = []
    team_seasons_count = 0
    matchups_count = 0

    for season_data in history.seasons:
        meta = season_data.metadata
        year = int(meta.season)
        num_teams = meta.num_teams if (meta.num_teams and meta.num_teams >= 2) else None
        upsert_season(
            conn,
            year,
            league_key=meta.league_key or None,
            name=meta.name or None,
            num_teams=num_teams,
            is_finished=bool(meta.is_finished),
            commit=False,
        )
        season_years.append(year)

        for standing in season_data.standings:
            mgr_guid = (standing.manager_guid or "").strip()
            if not mgr_guid:
                continue
            if mgr_guid not in ensured_guids:
                _ensure_manager(
                    mgr_guid,
                    standing.manager_nickname or standing.team_name or mgr_guid,
                )

            rank = standing.rank if (standing.rank is not None and standing.rank >= 1) else None
            is_champion = bool(meta.is_finished and rank == 1)
            upsert_team_season(
                conn,
                year,
                mgr_guid,
                rank=rank,
                wins=max(0, int(standing.wins)),
                losses=max(0, int(standing.losses)),
                ties=max(0, int(standing.ties)),
                points_for=float(standing.points_for),
                points_against=float(standing.points_against),
                is_champion=is_champion,
                team_key=standing.team_key or None,
                team_name=standing.team_name or None,
                commit=False,
            )
            team_seasons_count += 1

        for matchup in season_data.matchups:
            if len(matchup.teams) != 2 or matchup.week < 1:
                continue
            if matchup.status and matchup.status.strip().lower() == "preevent":
                continue

            t1, t2 = matchup.teams[0], matchup.teams[1]
            guid1 = (t1.manager_guid or "").strip()
            guid2 = (t2.manager_guid or "").strip()
            if not guid1 or not guid2 or guid1 == guid2:
                continue

            if guid1 not in ensured_guids:
                _ensure_manager(guid1, t1.team_name or guid1)
            if guid2 not in ensured_guids:
                _ensure_manager(guid2, t2.team_name or guid2)

            if matchup.is_tied:
                winner_guid: str | None = None
                is_tie: bool | None = True
            elif matchup.winner_manager_guid in (guid1, guid2):
                winner_guid = matchup.winner_manager_guid
                is_tie = False
            else:
                winner_guid = None
                is_tie = None

            upsert_matchup(
                conn,
                year,
                int(matchup.week),
                guid1,
                guid2,
                float(t1.points),
                float(t2.points),
                winner_guid=winner_guid,
                is_tie=is_tie,
                is_playoffs=bool(matchup.is_playoffs),
                is_consolation=bool(matchup.is_consolation),
                commit=False,
            )
            matchups_count += 1

    if commit:
        conn.commit()

    return {
        "seasons_synced": len(season_years),
        "season_years": sorted(set(season_years), reverse=True),
        "managers_synced": len(ensured_guids),
        "team_seasons_synced": team_seasons_count,
        "matchups_synced": matchups_count,
    }

