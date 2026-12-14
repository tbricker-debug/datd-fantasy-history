"""All-time fantasy football statistics and rivalry calculation functions."""

from __future__ import annotations

import sqlite3
from typing import Any

from database.repository import get_manager


def _compute_win_pct(wins: int, losses: int, ties: int) -> float:
    """Calculate standard sports win percentage counting ties as half a win."""
    total_games = wins + losses + ties
    if total_games == 0:
        return 0.0
    return (wins + 0.5 * ties) / total_games


def get_all_time_standings(
    conn: sqlite3.Connection,
    *,
    min_seasons: int = 0,
) -> list[dict[str, Any]]:
    """Calculate all-time standings across all seasons sorted by win percentage.

    Win percentage is computed as ``(wins + 0.5 * ties) / (wins + losses + ties)``.
    Ties in win percentage are broken by total wins, total points_for,
    championships, and nickname.
    """
    if min_seasons < 0:
        raise ValueError("min_seasons must be non-negative.")

    rows = conn.execute(
        """
        SELECT
            m.guid AS guid,
            m.nickname AS nickname,
            COUNT(ts.season_year) AS seasons_played,
            COALESCE(SUM(ts.wins), 0) AS wins,
            COALESCE(SUM(ts.losses), 0) AS losses,
            COALESCE(SUM(ts.ties), 0) AS ties,
            COALESCE(SUM(ts.points_for), 0.0) AS points_for,
            COALESCE(SUM(ts.points_against), 0.0) AS points_against,
            COALESCE(SUM(ts.is_champion), 0) AS championships,
            AVG(ts.rank) AS avg_finish
        FROM managers m
        LEFT JOIN team_seasons ts ON ts.manager_guid = m.guid
        GROUP BY m.guid, m.nickname
        HAVING COUNT(ts.season_year) >= ?
        """,
        (min_seasons,),
    ).fetchall()

    standings: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    for row in rows:
        wins = int(row["wins"])
        losses = int(row["losses"])
        ties = int(row["ties"])
        total_games = wins + losses + ties
        exact_win_pct = _compute_win_pct(wins, losses, ties)
        points_for = float(row["points_for"])
        points_against = float(row["points_against"])
        championships = int(row["championships"])
        avg_finish = (
            round(float(row["avg_finish"]), 2)
            if row["avg_finish"] is not None
            else None
        )

        entry: dict[str, Any] = {
            "guid": row["guid"],
            "nickname": row["nickname"],
            "seasons_played": int(row["seasons_played"]),
            "wins": wins,
            "losses": losses,
            "ties": ties,
            "total_games": total_games,
            "win_pct": round(exact_win_pct, 4),
            "points_for": round(points_for, 2),
            "points_against": round(points_against, 2),
            "point_differential": round(points_for - points_against, 2),
            "championships": championships,
            "avg_finish": avg_finish,
        }
        sort_key = (
            -exact_win_pct,
            -wins,
            -points_for,
            -championships,
            row["nickname"].lower(),
            row["guid"],
        )
        standings.append((sort_key, entry))

    standings.sort(key=lambda item: item[0])

    ranked_standings: list[dict[str, Any]] = []
    for index, (_, entry) in enumerate(standings, start=1):
        ranked_standings.append({"rank": index, **entry})
    return ranked_standings


def get_championship_totals(
    conn: sqlite3.Connection,
    *,
    include_zero: bool = True,
) -> list[dict[str, Any]]:
    """Calculate total championships and championship years per manager.

    Results are ordered by championships descending, then nickname ascending.
    Set ``include_zero=False`` to return only managers with at least one title.
    """
    rows = conn.execute(
        """
        SELECT
            m.guid AS guid,
            m.nickname AS nickname,
            COUNT(ts.season_year) AS seasons_played,
            COALESCE(SUM(ts.is_champion), 0) AS championships
        FROM managers m
        LEFT JOIN team_seasons ts ON ts.manager_guid = m.guid
        GROUP BY m.guid, m.nickname
        ORDER BY championships DESC, LOWER(m.nickname) ASC, m.guid ASC
        """
    ).fetchall()

    year_rows = conn.execute(
        """
        SELECT manager_guid, season_year
        FROM team_seasons
        WHERE is_champion = 1
        ORDER BY season_year ASC
        """
    ).fetchall()

    years_by_manager: dict[str, list[int]] = {}
    for year_row in year_rows:
        years_by_manager.setdefault(year_row["manager_guid"], []).append(
            int(year_row["season_year"])
        )

    results: list[dict[str, Any]] = []
    for row in rows:
        championships = int(row["championships"])
        if not include_zero and championships == 0:
            continue
        guid = row["guid"]
        results.append(
            {
                "guid": guid,
                "nickname": row["nickname"],
                "championships": championships,
                "championship_years": years_by_manager.get(guid, []),
                "seasons_played": int(row["seasons_played"]),
            }
        )
    return results


def get_head_to_head(
    conn: sqlite3.Connection,
    manager_a_guid: str,
    manager_b_guid: str,
    *,
    include_playoffs: bool = True,
    include_consolation: bool = True,
) -> dict[str, Any]:
    """Calculate the head-to-head rivalry record between two managers.

    Returns aggregate wins, losses, ties, win percentages, points scored,
    playoff breakdown, series leader, and chronological matchup history.
    """
    if manager_a_guid == manager_b_guid:
        raise ValueError("Cannot calculate head-to-head record for the same manager.")

    manager_a = get_manager(conn, manager_a_guid)
    if manager_a is None:
        raise ValueError(f"Manager not found: {manager_a_guid}")

    manager_b = get_manager(conn, manager_b_guid)
    if manager_b is None:
        raise ValueError(f"Manager not found: {manager_b_guid}")

    clauses = [
        "((manager1_guid = ? AND manager2_guid = ?) OR (manager1_guid = ? AND manager2_guid = ?))"
    ]
    params: list[Any] = [
        manager_a_guid,
        manager_b_guid,
        manager_b_guid,
        manager_a_guid,
    ]
    if not include_playoffs:
        clauses.append("is_playoffs = 0")
    if not include_consolation:
        clauses.append("is_consolation = 0")

    query = f"""
        SELECT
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
        FROM matchups
        WHERE {' AND '.join(clauses)}
        ORDER BY season_year ASC, week ASC, id ASC
    """
    rows = conn.execute(query, params).fetchall()

    a_wins = 0
    b_wins = 0
    ties = 0
    a_points_total = 0.0
    b_points_total = 0.0
    playoff_games = 0
    a_playoff_wins = 0
    b_playoff_wins = 0
    playoff_ties = 0
    matchup_history: list[dict[str, Any]] = []

    for row in rows:
        if row["manager1_guid"] == manager_a_guid:
            pts_a = float(row["manager1_points"])
            pts_b = float(row["manager2_points"])
        else:
            pts_a = float(row["manager2_points"])
            pts_b = float(row["manager1_points"])

        a_points_total += pts_a
        b_points_total += pts_b

        is_playoffs = bool(row["is_playoffs"])
        is_consolation = bool(row["is_consolation"])
        is_tie = bool(row["is_tie"])
        winner_guid: str | None = row["winner_guid"]

        if is_tie:
            winner_guid = None
            ties += 1
            if is_playoffs:
                playoff_ties += 1
        elif winner_guid == manager_a_guid or (winner_guid is None and pts_a > pts_b):
            winner_guid = manager_a_guid
            a_wins += 1
            if is_playoffs:
                a_playoff_wins += 1
        elif winner_guid == manager_b_guid or (winner_guid is None and pts_b > pts_a):
            winner_guid = manager_b_guid
            b_wins += 1
            if is_playoffs:
                b_playoff_wins += 1
        else:
            is_tie = True
            winner_guid = None
            ties += 1
            if is_playoffs:
                playoff_ties += 1

        if is_playoffs:
            playoff_games += 1

        matchup_history.append(
            {
                "season_year": int(row["season_year"]),
                "week": int(row["week"]),
                "manager_a_points": round(pts_a, 2),
                "manager_b_points": round(pts_b, 2),
                "winner_guid": winner_guid,
                "is_tie": is_tie,
                "is_playoffs": is_playoffs,
                "is_consolation": is_consolation,
            }
        )

    total_games = a_wins + b_wins + ties
    a_win_pct = round(_compute_win_pct(a_wins, b_wins, ties), 4)
    b_win_pct = round(_compute_win_pct(b_wins, a_wins, ties), 4)
    a_avg_points = round(a_points_total / total_games, 2) if total_games else 0.0
    b_avg_points = round(b_points_total / total_games, 2) if total_games else 0.0

    if a_wins > b_wins:
        leader_guid: str | None = manager_a_guid
    elif b_wins > a_wins:
        leader_guid = manager_b_guid
    else:
        leader_guid = None

    return {
        "manager_a": {
            "guid": manager_a["guid"],
            "nickname": manager_a["nickname"],
        },
        "manager_b": {
            "guid": manager_b["guid"],
            "nickname": manager_b["nickname"],
        },
        "total_games": total_games,
        "manager_a_wins": a_wins,
        "manager_b_wins": b_wins,
        "ties": ties,
        "manager_a_win_pct": a_win_pct,
        "manager_b_win_pct": b_win_pct,
        "manager_a_points_for": round(a_points_total, 2),
        "manager_b_points_for": round(b_points_total, 2),
        "manager_a_avg_points": a_avg_points,
        "manager_b_avg_points": b_avg_points,
        "leader_guid": leader_guid,
        "playoff_games": playoff_games,
        "manager_a_playoff_wins": a_playoff_wins,
        "manager_b_playoff_wins": b_playoff_wins,
        "playoff_ties": playoff_ties,
        "matchups": matchup_history,
    }


def get_champions_history(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return season-by-season championship details ordered newest season first.

    Enriches each champion row with runner-up info (from rank=2 team_seasons or
    final playoff opponent) and championship matchup score when available.
    """
    champ_rows = conn.execute(
        """
        SELECT
            ts.season_year,
            ts.manager_guid,
            m.nickname AS manager,
            ts.team_name,
            ts.wins,
            ts.losses,
            ts.ties,
            ts.points_for
        FROM team_seasons ts
        JOIN managers m ON m.guid = ts.manager_guid
        WHERE ts.is_champion = 1
        ORDER BY ts.season_year DESC
        """
    ).fetchall()

    runner_up_rows = conn.execute(
        """
        SELECT
            ts.season_year,
            ts.manager_guid,
            m.nickname AS manager,
            ts.team_name
        FROM team_seasons ts
        JOIN managers m ON m.guid = ts.manager_guid
        WHERE ts.rank = 2
        """
    ).fetchall()
    runner_ups_by_season: dict[int, dict[str, Any]] = {
        int(row["season_year"]): dict(row) for row in runner_up_rows
    }

    champions: list[dict[str, Any]] = []
    for row in champ_rows:
        season = int(row["season_year"])
        champ_guid = row["manager_guid"]
        wins = int(row["wins"])
        losses = int(row["losses"])
        ties = int(row["ties"])
        record = f"{wins}-{losses}-{ties}" if ties > 0 else f"{wins}-{losses}"

        runner_up_entry = runner_ups_by_season.get(season)
        runner_up_name = runner_up_entry["manager"] if runner_up_entry else "—"
        runner_up_team = (
            (runner_up_entry["team_name"] or runner_up_entry["manager"])
            if runner_up_entry
            else "—"
        )
        runner_up_guid = runner_up_entry["manager_guid"] if runner_up_entry else None

        # Find the championship matchup (latest non-consolation playoff game
        # involving the champion in this season, preferring the runner-up if present).
        playoff_rows = conn.execute(
            """
            SELECT
                m.week,
                m.manager1_guid,
                m.manager2_guid,
                m.manager1_points,
                m.manager2_points,
                m1.nickname AS m1_name,
                m2.nickname AS m2_name
            FROM matchups m
            JOIN managers m1 ON m1.guid = m.manager1_guid
            JOIN managers m2 ON m2.guid = m.manager2_guid
            WHERE m.season_year = ?
              AND m.is_playoffs = 1
              AND m.is_consolation = 0
              AND (m.manager1_guid = ? OR m.manager2_guid = ?)
            ORDER BY m.week DESC, m.id DESC
            """,
            (season, champ_guid, champ_guid),
        ).fetchall()

        final_game = None
        if playoff_rows:
            if runner_up_guid is not None:
                final_game = next(
                    (
                        r
                        for r in playoff_rows
                        if runner_up_guid in (r["manager1_guid"], r["manager2_guid"])
                    ),
                    playoff_rows[0],
                )
            else:
                final_game = playoff_rows[0]

        championship_score = "—"
        if final_game is not None:
            if final_game["manager1_guid"] == champ_guid:
                champ_pts = float(final_game["manager1_points"])
                opp_pts = float(final_game["manager2_points"])
                opp_name = final_game["m2_name"]
            else:
                champ_pts = float(final_game["manager2_points"])
                opp_pts = float(final_game["manager1_points"])
                opp_name = final_game["m1_name"]
            championship_score = f"{champ_pts:.1f} - {opp_pts:.1f}"
            if runner_up_name == "—":
                runner_up_name = opp_name

        champions.append(
            {
                "season": season,
                "manager_guid": champ_guid,
                "manager": row["manager"],
                "team_name": row["team_name"] or row["manager"],
                "record": record,
                "wins": wins,
                "losses": losses,
                "ties": ties,
                "points_for": round(float(row["points_for"]), 2),
                "runner_up": runner_up_name,
                "runner_up_team": runner_up_team,
                "championship_score": championship_score,
                "mvp": "—",
            }
        )

    return champions


def get_manager_enrichment(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Return supplementary per-manager stats (current team, best finish, playoffs)."""
    latest_teams = conn.execute(
        """
        SELECT ts.manager_guid, ts.team_name, ts.season_year
        FROM team_seasons ts
        ORDER BY ts.season_year DESC
        """
    ).fetchall()
    current_team_by_guid: dict[str, str] = {}
    for row in latest_teams:
        guid = row["manager_guid"]
        if guid not in current_team_by_guid and row["team_name"]:
            current_team_by_guid[guid] = row["team_name"]

    best_finish_rows = conn.execute(
        """
        SELECT manager_guid, MIN(rank) AS best_finish
        FROM team_seasons
        WHERE rank IS NOT NULL
        GROUP BY manager_guid
        """
    ).fetchall()
    best_finish_by_guid: dict[str, int] = {
        row["manager_guid"]: int(row["best_finish"]) for row in best_finish_rows
    }

    playoff_seasons_by_guid: dict[str, set[int]] = {}
    playoff_matchup_rows = conn.execute(
        """
        SELECT season_year, manager1_guid, manager2_guid
        FROM matchups
        WHERE is_playoffs = 1 AND is_consolation = 0
        """
    ).fetchall()
    for row in playoff_matchup_rows:
        yr = int(row["season_year"])
        playoff_seasons_by_guid.setdefault(row["manager1_guid"], set()).add(yr)
        playoff_seasons_by_guid.setdefault(row["manager2_guid"], set()).add(yr)

    champ_rows = conn.execute(
        """
        SELECT season_year, manager_guid
        FROM team_seasons
        WHERE is_champion = 1
        """
    ).fetchall()
    for row in champ_rows:
        playoff_seasons_by_guid.setdefault(row["manager_guid"], set()).add(
            int(row["season_year"])
        )

    managers = conn.execute("SELECT guid, nickname FROM managers").fetchall()
    result: dict[str, dict[str, Any]] = {}
    for row in managers:
        guid = row["guid"]
        result[guid] = {
            "current_team": current_team_by_guid.get(guid) or row["nickname"],
            "best_finish": best_finish_by_guid.get(guid),
            "playoff_appearances": len(playoff_seasons_by_guid.get(guid, set())),
        }
    return result


def get_top_rivalries(
    conn: sqlite3.Connection,
    *,
    limit: int = 4,
) -> list[tuple[str, str]]:
    """Return manager GUID pairs with the most head-to-head matchups."""
    rows = conn.execute(
        """
        SELECT
            CASE WHEN manager1_guid < manager2_guid THEN manager1_guid ELSE manager2_guid END AS g1,
            CASE WHEN manager1_guid < manager2_guid THEN manager2_guid ELSE manager1_guid END AS g2,
            COUNT(*) AS total_games,
            SUM(CASE WHEN is_playoffs = 1 AND is_consolation = 0 THEN 1 ELSE 0 END) AS playoff_games
        FROM matchups
        GROUP BY g1, g2
        ORDER BY total_games DESC, playoff_games DESC, g1 ASC, g2 ASC
        LIMIT ?
        """,
        (max(0, limit),),
    ).fetchall()
    return [(row["g1"], row["g2"]) for row in rows]

