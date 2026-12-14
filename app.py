"""Flask web server for the DATD Fantasy History dashboard.

Serves ``static/index.html`` and exposes JSON REST endpoints backed by SQLite
via the ``database`` package, plus ``POST /api/sync`` to crawl historical Yahoo
Fantasy seasons via ``yahoo_api`` and store them locally.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable

from flask import Flask, jsonify, request, send_from_directory

from database import (
    database_session,
    get_all_time_standings,
    get_championship_totals,
    get_champions_history,
    get_head_to_head,
    get_manager_enrichment,
    get_top_rivalries,
    list_managers,
    list_seasons,
    save_league_history,
)
from yahoo_api import (
    LeagueHistoryCrawler,
    YahooAPIError,
    YahooAuthError,
    YahooConfigError,
    YahooRateLimitError,
)

DEFAULT_LEAGUE_NAME = "DATD Fantasy League"

SORTABLE_STANDINGS_FIELDS = {
    "manager",
    "seasons",
    "wins",
    "losses",
    "ties",
    "win_pct",
    "points_for",
    "points_against",
    "point_diff",
    "ppg",
    "championships",
    "playoff_appearances",
    "best_finish",
}


def _get_league_summary(conn: Any) -> dict[str, Any]:
    """Derive league display metadata from stored seasons."""
    seasons = list_seasons(conn)
    if not seasons:
        return {
            "league_name": DEFAULT_LEAGUE_NAME,
            "seasons_span": "No seasons synced",
            "total_seasons": 0,
            "latest_league_key": None,
        }

    years = [int(s["year"]) for s in seasons]
    min_year, max_year = min(years), max(years)
    span = str(max_year) if min_year == max_year else f"{min_year}–{max_year}"

    league_name = next(
        (s["name"] for s in seasons if s.get("name")),
        DEFAULT_LEAGUE_NAME,
    )
    latest_league_key = next(
        (s["league_key"] for s in seasons if s.get("league_key")),
        None,
    )
    return {
        "league_name": league_name,
        "seasons_span": span,
        "total_seasons": len(seasons),
        "latest_league_key": latest_league_key,
    }


def _build_standings_rows(conn: Any) -> list[dict[str, Any]]:
    """Query SQLite all-time standings and enrich with dashboard metrics."""
    raw_standings = get_all_time_standings(conn, min_seasons=1)
    enrichment = get_manager_enrichment(conn)

    rows: list[dict[str, Any]] = []
    for entry in raw_standings:
        guid = entry["guid"]
        extra = enrichment.get(
            guid,
            {
                "current_team": entry["nickname"],
                "best_finish": None,
                "playoff_appearances": 0,
            },
        )
        games = int(entry["total_games"])
        points_for = float(entry["points_for"])
        ppg = round(points_for / games, 2) if games else 0.0

        rows.append(
            {
                "rank": entry["rank"],
                "guid": guid,
                "manager": entry["nickname"],
                "current_team": extra["current_team"],
                "seasons": entry["seasons_played"],
                "wins": entry["wins"],
                "losses": entry["losses"],
                "ties": entry["ties"],
                "games": games,
                "win_pct": entry["win_pct"],
                "points_for": entry["points_for"],
                "points_against": entry["points_against"],
                "point_diff": entry["point_differential"],
                "ppg": ppg,
                "championships": entry["championships"],
                "playoff_appearances": extra["playoff_appearances"],
                "best_finish": extra["best_finish"],
                "avg_finish": entry["avg_finish"],
            }
        )
    return rows


def _format_round_label(week: int, *, is_playoffs: bool, is_consolation: bool) -> str:
    if is_consolation:
        return f"Consolation · Wk {week}"
    if is_playoffs:
        return f"Playoffs · Wk {week}"
    return f"Week {week}"


def _build_h2h_report(
    conn: Any,
    guid1: str,
    guid2: str,
    enrichment: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compute a dashboard-formatted head-to-head rivalry report from SQLite."""
    raw = get_head_to_head(conn, guid1, guid2)
    m1_name = raw["manager_a"]["nickname"]
    m2_name = raw["manager_b"]["nickname"]
    m1_team = enrichment.get(guid1, {}).get("current_team") or m1_name
    m2_team = enrichment.get(guid2, {}).get("current_team") or m2_name

    margins: list[float] = []
    largest_win: dict[str, Any] | None = None
    history: list[dict[str, Any]] = []

    for m in raw["matchups"]:
        s1 = float(m["manager_a_points"])
        s2 = float(m["manager_b_points"])
        margin = round(abs(s1 - s2), 2)
        margins.append(margin)

        is_playoff = bool(m["is_playoffs"])
        is_consolation = bool(m["is_consolation"])
        round_label = _format_round_label(
            int(m["week"]),
            is_playoffs=is_playoff,
            is_consolation=is_consolation,
        )

        if m["is_tie"] or m["winner_guid"] is None:
            winner = "Tie"
        elif m["winner_guid"] == guid1:
            winner = m1_name
        else:
            winner = m2_name

        if winner != "Tie" and (largest_win is None or margin > largest_win["margin"]):
            largest_win = {
                "manager": winner,
                "margin": margin,
                "season": int(m["season_year"]),
                "week": int(m["week"]),
                "round_label": round_label,
                "score": f"{max(s1, s2):.1f} - {min(s1, s2):.1f}",
            }

        history.append(
            {
                "season": int(m["season_year"]),
                "week": int(m["week"]),
                "is_playoff": is_playoff,
                "is_consolation": is_consolation,
                "round_label": round_label,
                "manager1_score": s1,
                "manager2_score": s2,
                "margin": margin,
                "winner": winner,
            }
        )

    total_games = int(raw["total_games"])
    avg_margin = round(sum(margins) / total_games, 1) if total_games else 0.0

    streak_manager: str | None = None
    streak_count = 0
    for game in reversed(history):
        if game["winner"] == "Tie":
            break
        if streak_manager is None:
            streak_manager = game["winner"]
            streak_count = 1
        elif game["winner"] == streak_manager:
            streak_count += 1
        else:
            break

    return {
        "manager1": m1_name,
        "manager1_guid": guid1,
        "manager1_team": m1_team,
        "manager2": m2_name,
        "manager2_guid": guid2,
        "manager2_team": m2_team,
        "total_games": total_games,
        "manager1_wins": int(raw["manager_a_wins"]),
        "manager2_wins": int(raw["manager_b_wins"]),
        "ties": int(raw["ties"]),
        "manager1_win_pct": raw["manager_a_win_pct"],
        "manager2_win_pct": raw["manager_b_win_pct"],
        "manager1_points": round(float(raw["manager_a_points_for"]), 2),
        "manager2_points": round(float(raw["manager_b_points_for"]), 2),
        "manager1_ppg": round(float(raw["manager_a_avg_points"]), 2),
        "manager2_ppg": round(float(raw["manager_b_avg_points"]), 2),
        "avg_margin": avg_margin,
        "playoff_record": {
            "manager1_wins": int(raw["manager_a_playoff_wins"]),
            "manager2_wins": int(raw["manager_b_playoff_wins"]),
            "ties": int(raw["playoff_ties"]),
            "total_games": int(raw["playoff_games"]),
        },
        "current_streak": {
            "manager": streak_manager,
            "count": streak_count,
        },
        "largest_win": largest_win,
        "matchups": list(reversed(history)),
    }


def _resolve_manager_guid(
    query: str,
    managers: list[dict[str, Any]],
) -> str | None:
    """Resolve a manager identifier by exact GUID, case-insensitive GUID, or nickname."""
    cleaned = query.strip()
    if not cleaned:
        return None
    lowered = cleaned.lower()

    for mgr in managers:
        if mgr["guid"] == cleaned:
            return mgr["guid"]
    for mgr in managers:
        if mgr["guid"].lower() == lowered:
            return mgr["guid"]
    for mgr in managers:
        if mgr["nickname"].lower() == lowered:
            return mgr["guid"]
    return None


def create_app(
    db_path: str | Path | None = None,
    *,
    crawler_factory: Callable[[], LeagueHistoryCrawler] | None = None,
) -> Flask:
    """Create and configure the Flask application backed by SQLite."""
    static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
    flask_app = Flask(__name__, static_folder=static_dir, static_url_path="/static")
    flask_app.config["DB_PATH"] = db_path

    # Eagerly initialize when a caller provides an explicit DB path.
    if db_path is not None:
        with database_session(db_path, initialize=True):
            pass

    def _open_db():
        return database_session(flask_app.config["DB_PATH"], initialize=True)

    @flask_app.route("/")
    def index() -> Any:
        """Serve the main fantasy history dashboard."""
        return send_from_directory(flask_app.static_folder, "index.html")

    @flask_app.route("/api/champions", methods=["GET"])
    def api_champions() -> Any:
        """Return season-by-season champions and title leaderboard from SQLite."""
        manager_filter = request.args.get("manager", "").strip()

        with _open_db() as conn:
            summary = _get_league_summary(conn)
            all_champions = get_champions_history(conn)
            enrichment = get_manager_enrichment(conn)
            champ_totals = get_championship_totals(conn, include_zero=False)

        title_leaders = [
            {
                "manager": item["nickname"],
                "manager_guid": item["guid"],
                "titles": item["championships"],
                "seasons": sorted(item["championship_years"], reverse=True),
                "team_name": enrichment.get(item["guid"], {}).get("current_team")
                or item["nickname"],
            }
            for item in champ_totals
        ]
        title_leaders.sort(
            key=lambda item: (
                -item["titles"],
                -max(item["seasons"]) if item["seasons"] else 0,
                item["manager"].lower(),
            )
        )

        champions = all_champions
        if manager_filter:
            lowered = manager_filter.lower()
            champions = [
                c
                for c in all_champions
                if c["manager"].lower() == lowered
                or c["manager_guid"].lower() == lowered
            ]

        return jsonify(
            {
                "league_name": summary["league_name"],
                "seasons_span": summary["seasons_span"],
                "total_seasons": summary["total_seasons"],
                "latest_league_key": summary["latest_league_key"],
                "reigning_champion": all_champions[0] if all_champions else None,
                "title_leaders": title_leaders,
                "champions": champions,
            }
        )

    @flask_app.route("/api/all-time-standings", methods=["GET"])
    def api_all_time_standings() -> Any:
        """Return all-time manager standings from SQLite with optional sorting."""
        sort_by = request.args.get("sort_by", "win_pct").strip()
        order = request.args.get("order", "desc").strip().lower()

        if sort_by not in SORTABLE_STANDINGS_FIELDS:
            return (
                jsonify(
                    {
                        "error": f"Invalid sort_by field '{sort_by}'.",
                        "allowed_fields": sorted(SORTABLE_STANDINGS_FIELDS),
                    }
                ),
                400,
            )

        if order not in {"asc", "desc"}:
            return (
                jsonify({"error": "Invalid order parameter. Must be 'asc' or 'desc'."}),
                400,
            )

        with _open_db() as conn:
            summary = _get_league_summary(conn)
            standings = _build_standings_rows(conn)

        reverse = order == "desc"
        if sort_by == "manager":
            rows = sorted(
                standings,
                key=lambda r: r["manager"].lower(),
                reverse=reverse,
            )
        elif sort_by == "best_finish":
            with_finish = [r for r in standings if r["best_finish"] is not None]
            without_finish = [r for r in standings if r["best_finish"] is None]
            with_finish.sort(
                key=lambda r: (r["best_finish"], -r["win_pct"], -r["points_for"]),
                reverse=reverse,
            )
            rows = with_finish + without_finish
        else:
            rows = sorted(
                standings,
                key=lambda r: (r[sort_by], r["win_pct"], r["points_for"]),
                reverse=reverse,
            )

        return jsonify(
            {
                "league_name": summary["league_name"],
                "seasons_span": summary["seasons_span"],
                "total_managers": len(rows),
                "sort_by": sort_by,
                "order": order,
                "standings": rows,
            }
        )

    @flask_app.route("/api/h2h", methods=["GET"])
    def api_h2h() -> Any:
        """Return head-to-head rivalry stats or overview from SQLite."""
        manager1 = request.args.get("manager1", "").strip()
        manager2 = request.args.get("manager2", "").strip()

        with _open_db() as conn:
            summary = _get_league_summary(conn)
            all_managers = list_managers(conn)
            standings = get_all_time_standings(conn, min_seasons=1)
            enrichment = get_manager_enrichment(conn)

            # Prefer active managers ordered by all-time rank for UI dropdowns;
            # fall back to all registered managers if no seasons exist yet.
            ordered_managers = (
                [{"guid": s["guid"], "nickname": s["nickname"]} for s in standings]
                if standings
                else [{"guid": m["guid"], "nickname": m["nickname"]} for m in all_managers]
            )
            manager_names = [m["nickname"] for m in ordered_managers]

            if not manager1 and not manager2:
                top_pairs = get_top_rivalries(conn, limit=4)
                featured = []
                for g1, g2 in top_pairs:
                    report = _build_h2h_report(conn, g1, g2, enrichment)
                    featured.append(
                        {
                            "manager1": report["manager1"],
                            "manager1_guid": report["manager1_guid"],
                            "manager2": report["manager2"],
                            "manager2_guid": report["manager2_guid"],
                            "manager1_wins": report["manager1_wins"],
                            "manager2_wins": report["manager2_wins"],
                            "ties": report["ties"],
                            "total_games": report["total_games"],
                            "playoff_games": report["playoff_record"]["total_games"],
                        }
                    )

                default_matchup = None
                if top_pairs:
                    default_matchup = _build_h2h_report(
                        conn, top_pairs[0][0], top_pairs[0][1], enrichment
                    )
                elif len(ordered_managers) >= 2:
                    default_matchup = _build_h2h_report(
                        conn,
                        ordered_managers[0]["guid"],
                        ordered_managers[1]["guid"],
                        enrichment,
                    )

                return jsonify(
                    {
                        "league_name": summary["league_name"],
                        "managers": manager_names,
                        "managers_detail": ordered_managers,
                        "featured_rivalries": featured,
                        "default_matchup": default_matchup,
                    }
                )

            if not manager1 or not manager2:
                return (
                    jsonify(
                        {
                            "error": (
                                "Both 'manager1' and 'manager2' query parameters are required."
                            )
                        }
                    ),
                    400,
                )

            if manager1.lower() == manager2.lower():
                return (
                    jsonify(
                        {"error": "Please select two different managers to compare."}
                    ),
                    400,
                )

            resolved_g1 = _resolve_manager_guid(manager1, all_managers)
            resolved_g2 = _resolve_manager_guid(manager2, all_managers)

            missing = []
            if not resolved_g1:
                missing.append(manager1)
            if not resolved_g2:
                missing.append(manager2)
            if missing:
                return (
                    jsonify(
                        {
                            "error": f"Unknown manager(s): {', '.join(missing)}.",
                            "available_managers": manager_names,
                        }
                    ),
                    404,
                )

            if resolved_g1 == resolved_g2:
                return (
                    jsonify(
                        {"error": "Please select two different managers to compare."}
                    ),
                    400,
                )

            report = _build_h2h_report(conn, resolved_g1, resolved_g2, enrichment)
            return jsonify(report)

    @flask_app.route("/api/sync", methods=["POST"])
    def api_sync() -> Any:
        """Download all historical seasons for a Yahoo league key and persist to SQLite."""
        payload = request.get_json(silent=True)
        if payload is None:
            payload = request.form.to_dict() if request.form else {}

        raw_key = payload.get("league_key") if isinstance(payload, dict) else None
        league_key = raw_key.strip() if isinstance(raw_key, str) else ""
        if not league_key:
            return (
                jsonify(
                    {
                        "error": (
                            "A non-empty 'league_key' (e.g. '449.l.12345') is required."
                        )
                    }
                ),
                400,
            )

        try:
            crawler = (
                crawler_factory()
                if crawler_factory is not None
                else LeagueHistoryCrawler.from_env()
            )
            history = crawler.crawl(league_key)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except YahooConfigError as exc:
            return (
                jsonify(
                    {
                        "error": (
                            f"{exc} Run 'python3 auth_setup.py' to configure "
                            "your Yahoo OAuth environment variables."
                        )
                    }
                ),
                503,
            )
        except YahooAuthError as exc:
            return jsonify({"error": f"Yahoo authentication failed: {exc}"}), 401
        except YahooRateLimitError as exc:
            return jsonify({"error": f"Yahoo API rate limit exceeded: {exc}"}), 429
        except YahooAPIError as exc:
            return jsonify({"error": f"Yahoo API error: {exc}"}), 502

        with _open_db() as conn:
            stats = save_league_history(conn, history, commit=False)

        return jsonify(
            {
                "status": "ok",
                "league_key": league_key,
                **stats,
            }
        )

    return flask_app


app = create_app()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=True)
