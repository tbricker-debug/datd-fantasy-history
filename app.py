"""Flask web server for the DATD Fantasy History dashboard.

Serves ``static/index.html`` and exposes JSON REST endpoints backed by
realistic standalone placeholder data until the SQLite database layer is
integrated.
"""

from __future__ import annotations

import hashlib
import os
import random
from typing import Any

from flask import Flask, jsonify, request, send_from_directory

LEAGUE_NAME = "DATD Fantasy League"
SEASONS_SPAN = "2016–2025"

# ---------------------------------------------------------------------------
# Realistic placeholder dataset (10 managers across 10 seasons: 2016-2025)
# ---------------------------------------------------------------------------

CHAMPIONS_DATA: list[dict[str, Any]] = [
    {
        "season": 2025,
        "manager": "Travis B.",
        "team_name": "Gridiron Syndicate",
        "record": "12-2",
        "wins": 12,
        "losses": 2,
        "points_for": 1948.6,
        "runner_up": "Marcus V.",
        "runner_up_team": "Sunday Blitzers",
        "championship_score": "142.8 - 129.4",
        "mvp": "Ja'Marr Chase",
    },
    {
        "season": 2024,
        "manager": "Elena R.",
        "team_name": "Fourth & Glory",
        "record": "11-3",
        "wins": 11,
        "losses": 3,
        "points_for": 1882.4,
        "runner_up": "Travis B.",
        "runner_up_team": "Gridiron Syndicate",
        "championship_score": "136.2 - 131.7",
        "mvp": "Saquon Barkley",
    },
    {
        "season": 2023,
        "manager": "Marcus V.",
        "team_name": "Sunday Blitzers",
        "record": "11-3",
        "wins": 11,
        "losses": 3,
        "points_for": 1911.0,
        "runner_up": "Devon K.",
        "runner_up_team": "Red Zone Rebels",
        "championship_score": "151.4 - 118.9",
        "mvp": "Christian McCaffrey",
    },
    {
        "season": 2022,
        "manager": "Jordan P.",
        "team_name": "Endzone Architects",
        "record": "10-4",
        "wins": 10,
        "losses": 4,
        "points_for": 1805.2,
        "runner_up": "Elena R.",
        "runner_up_team": "Fourth & Glory",
        "championship_score": "128.6 - 124.1",
        "mvp": "Justin Jefferson",
    },
    {
        "season": 2021,
        "manager": "Travis B.",
        "team_name": "Gridiron Syndicate",
        "record": "11-3",
        "wins": 11,
        "losses": 3,
        "points_for": 1869.8,
        "runner_up": "Caleb M.",
        "runner_up_team": "Two-Minute Drill",
        "championship_score": "147.0 - 112.5",
        "mvp": "Cooper Kupp",
    },
    {
        "season": 2020,
        "manager": "Devon K.",
        "team_name": "Red Zone Rebels",
        "record": "10-4",
        "wins": 10,
        "losses": 4,
        "points_for": 1834.5,
        "runner_up": "Marcus V.",
        "runner_up_team": "Sunday Blitzers",
        "championship_score": "161.3 - 138.2",
        "mvp": "Alvin Kamara",
    },
    {
        "season": 2019,
        "manager": "Elena R.",
        "team_name": "Fourth & Glory",
        "record": "12-2",
        "wins": 12,
        "losses": 2,
        "points_for": 1922.1,
        "runner_up": "Samira T.",
        "runner_up_team": "Audible Chaos",
        "championship_score": "139.5 - 121.8",
        "mvp": "Lamar Jackson",
    },
    {
        "season": 2018,
        "manager": "Travis B.",
        "team_name": "Gridiron Syndicate",
        "record": "10-4",
        "wins": 10,
        "losses": 4,
        "points_for": 1796.4,
        "runner_up": "Jordan P.",
        "runner_up_team": "Endzone Architects",
        "championship_score": "133.9 - 129.0",
        "mvp": "Patrick Mahomes",
    },
    {
        "season": 2017,
        "manager": "Caleb M.",
        "team_name": "Two-Minute Drill",
        "record": "9-5",
        "wins": 9,
        "losses": 5,
        "points_for": 1712.8,
        "runner_up": "Hannah L.",
        "runner_up_team": "Pocket Protectors",
        "championship_score": "125.4 - 119.6",
        "mvp": "Todd Gurley",
    },
    {
        "season": 2016,
        "manager": "Marcus V.",
        "team_name": "Sunday Blitzers",
        "record": "11-3",
        "wins": 11,
        "losses": 3,
        "points_for": 1844.0,
        "runner_up": "Travis B.",
        "runner_up_team": "Gridiron Syndicate",
        "championship_score": "138.1 - 122.4",
        "mvp": "David Johnson",
    },
]

_BASE_STANDINGS: list[dict[str, Any]] = [
    {
        "manager": "Travis B.",
        "current_team": "Gridiron Syndicate",
        "seasons": 10,
        "wins": 91,
        "losses": 49,
        "ties": 0,
        "points_for": 17842.4,
        "points_against": 16110.2,
        "championships": 3,
        "playoff_appearances": 8,
        "best_finish": 1,
    },
    {
        "manager": "Elena R.",
        "current_team": "Fourth & Glory",
        "seasons": 10,
        "wins": 86,
        "losses": 54,
        "ties": 0,
        "points_for": 17590.8,
        "points_against": 16245.5,
        "championships": 2,
        "playoff_appearances": 8,
        "best_finish": 1,
    },
    {
        "manager": "Marcus V.",
        "current_team": "Sunday Blitzers",
        "seasons": 10,
        "wins": 83,
        "losses": 56,
        "ties": 1,
        "points_for": 17624.1,
        "points_against": 16488.0,
        "championships": 2,
        "playoff_appearances": 7,
        "best_finish": 1,
    },
    {
        "manager": "Devon K.",
        "current_team": "Red Zone Rebels",
        "seasons": 10,
        "wins": 76,
        "losses": 64,
        "ties": 0,
        "points_for": 16985.6,
        "points_against": 16520.9,
        "championships": 1,
        "playoff_appearances": 6,
        "best_finish": 1,
    },
    {
        "manager": "Jordan P.",
        "current_team": "Endzone Architects",
        "seasons": 10,
        "wins": 73,
        "losses": 66,
        "ties": 1,
        "points_for": 16812.3,
        "points_against": 16601.4,
        "championships": 1,
        "playoff_appearances": 6,
        "best_finish": 1,
    },
    {
        "manager": "Caleb M.",
        "current_team": "Two-Minute Drill",
        "seasons": 10,
        "wins": 68,
        "losses": 72,
        "ties": 0,
        "points_for": 16440.7,
        "points_against": 16792.1,
        "championships": 1,
        "playoff_appearances": 5,
        "best_finish": 1,
    },
    {
        "manager": "Samira T.",
        "current_team": "Audible Chaos",
        "seasons": 9,
        "wins": 61,
        "losses": 65,
        "ties": 0,
        "points_for": 15022.9,
        "points_against": 15118.4,
        "championships": 0,
        "playoff_appearances": 4,
        "best_finish": 2,
    },
    {
        "manager": "Hannah L.",
        "current_team": "Pocket Protectors",
        "seasons": 10,
        "wins": 62,
        "losses": 78,
        "ties": 0,
        "points_for": 15984.2,
        "points_against": 16640.8,
        "championships": 0,
        "playoff_appearances": 4,
        "best_finish": 2,
    },
    {
        "manager": "Noah W.",
        "current_team": "Hail Mary Express",
        "seasons": 8,
        "wins": 47,
        "losses": 65,
        "ties": 0,
        "points_for": 12796.5,
        "points_against": 13410.6,
        "championships": 0,
        "playoff_appearances": 2,
        "best_finish": 3,
    },
    {
        "manager": "Riley C.",
        "current_team": "Waiver Wire Wolves",
        "seasons": 9,
        "wins": 46,
        "losses": 80,
        "ties": 0,
        "points_for": 13844.1,
        "points_against": 15015.7,
        "championships": 0,
        "playoff_appearances": 1,
        "best_finish": 4,
    },
]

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


def _enrich_standings() -> list[dict[str, Any]]:
    """Compute derived metrics (win_pct, point_diff, ppg) for standings."""
    enriched: list[dict[str, Any]] = []
    for entry in _BASE_STANDINGS:
        games = entry["wins"] + entry["losses"] + entry["ties"]
        win_pct = round((entry["wins"] + 0.5 * entry["ties"]) / games, 4) if games else 0.0
        point_diff = round(entry["points_for"] - entry["points_against"], 1)
        ppg = round(entry["points_for"] / games, 2) if games else 0.0
        enriched.append(
            {
                **entry,
                "games": games,
                "win_pct": win_pct,
                "point_diff": point_diff,
                "ppg": ppg,
            }
        )
    enriched.sort(key=lambda r: (-r["win_pct"], -r["points_for"]))
    for idx, row in enumerate(enriched, start=1):
        row["rank"] = idx
    return enriched


ALL_TIME_STANDINGS: list[dict[str, Any]] = _enrich_standings()
MANAGERS_BY_NAME: dict[str, dict[str, Any]] = {
    row["manager"]: row for row in ALL_TIME_STANDINGS
}
MANAGER_NAMES: list[str] = [row["manager"] for row in ALL_TIME_STANDINGS]


def _build_title_leaders() -> list[dict[str, Any]]:
    counts: dict[str, list[int]] = {}
    for champ in CHAMPIONS_DATA:
        counts.setdefault(champ["manager"], []).append(champ["season"])
    leaders = [
        {
            "manager": mgr,
            "titles": len(seasons),
            "seasons": sorted(seasons, reverse=True),
            "team_name": MANAGERS_BY_NAME[mgr]["current_team"],
        }
        for mgr, seasons in counts.items()
    ]
    leaders.sort(key=lambda item: (-item["titles"], -max(item["seasons"]), item["manager"]))
    return leaders


def _generate_canonical_matchups(mgr_a: str, mgr_b: str) -> list[dict[str, Any]]:
    """Generate deterministic, realistic matchup history for an ordered pair.

    The canonical pair is sorted alphabetically so querying ``(A, B)`` and
    ``(B, A)`` always produces exact mirror results.
    """
    first, second = sorted((mgr_a, mgr_b))
    seed_bytes = hashlib.sha256(f"datd-h2h::{first}::{second}".encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(seed_bytes[:8], "big"))

    stat_a = MANAGERS_BY_NAME[first]
    stat_b = MANAGERS_BY_NAME[second]

    shared_seasons = min(stat_a["seasons"], stat_b["seasons"])
    start_season = 2025 - shared_seasons + 1
    matchups: list[dict[str, Any]] = []

    for season in range(start_season, 2026):
        meetings = 2 if rng.random() < 0.65 else 1
        weeks = sorted(rng.sample(range(1, 15), k=meetings))
        for week in weeks:
            score_a = round(max(68.0, rng.gauss(stat_a["ppg"], 20.5)), 1)
            score_b = round(max(68.0, rng.gauss(stat_b["ppg"], 20.5)), 1)
            if score_a == score_b:
                score_a = round(score_a + 0.4, 1)
            winner = first if score_a > score_b else second
            matchups.append(
                {
                    "season": season,
                    "week": week,
                    "is_playoff": False,
                    "round_label": f"Week {week}",
                    "first_score": score_a,
                    "second_score": score_b,
                    "winner": winner,
                }
            )

        # Include actual championship finals if these two met in the title game
        champ_game = next(
            (
                c
                for c in CHAMPIONS_DATA
                if c["season"] == season
                and {c["manager"], c["runner_up"]} == {first, second}
            ),
            None,
        )
        if champ_game is not None:
            win_pts_str, lose_pts_str = champ_game["championship_score"].split(" - ")
            win_pts, lose_pts = float(win_pts_str), float(lose_pts_str)
            score_a = win_pts if champ_game["manager"] == first else lose_pts
            score_b = win_pts if champ_game["manager"] == second else lose_pts
            matchups.append(
                {
                    "season": season,
                    "week": 17,
                    "is_playoff": True,
                    "round_label": "Championship",
                    "first_score": score_a,
                    "second_score": score_b,
                    "winner": champ_game["manager"],
                }
            )
        elif rng.random() < 0.18:
            playoff_week = rng.choice([15, 16])
            score_a = round(max(75.0, rng.gauss(stat_a["ppg"] + 4.0, 19.0)), 1)
            score_b = round(max(75.0, rng.gauss(stat_b["ppg"] + 4.0, 19.0)), 1)
            if score_a == score_b:
                score_a = round(score_a + 0.6, 1)
            winner = first if score_a > score_b else second
            matchups.append(
                {
                    "season": season,
                    "week": playoff_week,
                    "is_playoff": True,
                    "round_label": "Quarterfinal" if playoff_week == 15 else "Semifinal",
                    "first_score": score_a,
                    "second_score": score_b,
                    "winner": winner,
                }
            )

    matchups.sort(key=lambda m: (m["season"], m["week"]))
    return matchups


def build_h2h_report(manager1: str, manager2: str) -> dict[str, Any]:
    """Compute a complete head-to-head rivalry report for two managers."""
    first, _ = sorted((manager1, manager2))
    raw_matchups = _generate_canonical_matchups(manager1, manager2)

    m1_wins = 0
    m2_wins = 0
    ties = 0
    m1_points = 0.0
    m2_points = 0.0
    m1_playoff_wins = 0
    m2_playoff_wins = 0
    margins: list[float] = []
    largest_win: dict[str, Any] | None = None
    history: list[dict[str, Any]] = []

    for m in raw_matchups:
        if manager1 == first:
            s1, s2 = m["first_score"], m["second_score"]
        else:
            s1, s2 = m["second_score"], m["first_score"]

        m1_points += s1
        m2_points += s2
        margin = round(abs(s1 - s2), 1)
        margins.append(margin)

        if s1 > s2:
            m1_wins += 1
            if m["is_playoff"]:
                m1_playoff_wins += 1
            winner = manager1
        elif s2 > s1:
            m2_wins += 1
            if m["is_playoff"]:
                m2_playoff_wins += 1
            winner = manager2
        else:
            ties += 1
            winner = "Tie"

        if largest_win is None or margin > largest_win["margin"]:
            largest_win = {
                "manager": winner,
                "margin": margin,
                "season": m["season"],
                "week": m["week"],
                "round_label": m["round_label"],
                "score": f"{max(s1, s2):.1f} - {min(s1, s2):.1f}",
            }

        history.append(
            {
                "season": m["season"],
                "week": m["week"],
                "is_playoff": m["is_playoff"],
                "round_label": m["round_label"],
                "manager1_score": s1,
                "manager2_score": s2,
                "margin": margin,
                "winner": winner,
            }
        )

    total_games = len(history)
    m1_win_pct = round((m1_wins + 0.5 * ties) / total_games, 4) if total_games else 0.0
    m2_win_pct = round((m2_wins + 0.5 * ties) / total_games, 4) if total_games else 0.0
    avg_margin = round(sum(margins) / total_games, 1) if total_games else 0.0

    # Calculate active winning streak from most recent game backward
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
        "manager1": manager1,
        "manager1_team": MANAGERS_BY_NAME[manager1]["current_team"],
        "manager2": manager2,
        "manager2_team": MANAGERS_BY_NAME[manager2]["current_team"],
        "total_games": total_games,
        "manager1_wins": m1_wins,
        "manager2_wins": m2_wins,
        "ties": ties,
        "manager1_win_pct": m1_win_pct,
        "manager2_win_pct": m2_win_pct,
        "manager1_points": round(m1_points, 1),
        "manager2_points": round(m2_points, 1),
        "manager1_ppg": round(m1_points / total_games, 1) if total_games else 0.0,
        "manager2_ppg": round(m2_points / total_games, 1) if total_games else 0.0,
        "avg_margin": avg_margin,
        "playoff_record": {
            "manager1_wins": m1_playoff_wins,
            "manager2_wins": m2_playoff_wins,
            "total_games": m1_playoff_wins + m2_playoff_wins,
        },
        "current_streak": {
            "manager": streak_manager,
            "count": streak_count,
        },
        "largest_win": largest_win,
        "matchups": list(reversed(history)),
    }


FEATURED_RIVALRY_PAIRS: list[tuple[str, str]] = [
    ("Travis B.", "Marcus V."),
    ("Travis B.", "Elena R."),
    ("Elena R.", "Jordan P."),
    ("Marcus V.", "Devon K."),
]


def create_app() -> Flask:
    """Create and configure the Flask application."""
    static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
    flask_app = Flask(__name__, static_folder=static_dir, static_url_path="/static")

    @flask_app.route("/")
    def index() -> Any:
        """Serve the main fantasy history dashboard."""
        return send_from_directory(flask_app.static_folder, "index.html")

    @flask_app.route("/api/champions", methods=["GET"])
    def api_champions() -> Any:
        """Return season-by-season champions and title leaderboard."""
        manager_filter = request.args.get("manager", "").strip()
        champions = CHAMPIONS_DATA
        if manager_filter:
            champions = [
                c
                for c in CHAMPIONS_DATA
                if c["manager"].lower() == manager_filter.lower()
            ]
        return jsonify(
            {
                "league_name": LEAGUE_NAME,
                "seasons_span": SEASONS_SPAN,
                "total_seasons": len(CHAMPIONS_DATA),
                "reigning_champion": CHAMPIONS_DATA[0],
                "title_leaders": _build_title_leaders(),
                "champions": champions,
            }
        )

    @flask_app.route("/api/all-time-standings", methods=["GET"])
    def api_all_time_standings() -> Any:
        """Return all-time manager standings with optional sorting."""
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

        reverse = order == "desc"
        if sort_by == "manager":
            rows = sorted(
                ALL_TIME_STANDINGS,
                key=lambda r: r["manager"].lower(),
                reverse=reverse,
            )
        else:
            rows = sorted(
                ALL_TIME_STANDINGS,
                key=lambda r: (r[sort_by], r["win_pct"], r["points_for"]),
                reverse=reverse,
            )

        return jsonify(
            {
                "league_name": LEAGUE_NAME,
                "seasons_span": SEASONS_SPAN,
                "total_managers": len(rows),
                "sort_by": sort_by,
                "order": order,
                "standings": rows,
            }
        )

    @flask_app.route("/api/h2h", methods=["GET"])
    def api_h2h() -> Any:
        """Return head-to-head rivalry stats or the list of managers and featured rivalries."""
        manager1 = request.args.get("manager1", "").strip()
        manager2 = request.args.get("manager2", "").strip()

        if not manager1 and not manager2:
            featured = []
            for m1, m2 in FEATURED_RIVALRY_PAIRS:
                report = build_h2h_report(m1, m2)
                featured.append(
                    {
                        "manager1": report["manager1"],
                        "manager2": report["manager2"],
                        "manager1_wins": report["manager1_wins"],
                        "manager2_wins": report["manager2_wins"],
                        "ties": report["ties"],
                        "total_games": report["total_games"],
                        "playoff_games": report["playoff_record"]["total_games"],
                    }
                )
            return jsonify(
                {
                    "league_name": LEAGUE_NAME,
                    "managers": MANAGER_NAMES,
                    "featured_rivalries": featured,
                    "default_matchup": build_h2h_report(*FEATURED_RIVALRY_PAIRS[0]),
                }
            )

        if not manager1 or not manager2:
            return (
                jsonify(
                    {
                        "error": "Both 'manager1' and 'manager2' query parameters are required."
                    }
                ),
                400,
            )

        if manager1.lower() == manager2.lower():
            return (
                jsonify({"error": "Please select two different managers to compare."}),
                400,
            )

        # Case-insensitive lookup for convenience
        lookup = {name.lower(): name for name in MANAGER_NAMES}
        resolved_m1 = lookup.get(manager1.lower())
        resolved_m2 = lookup.get(manager2.lower())

        missing = []
        if not resolved_m1:
            missing.append(manager1)
        if not resolved_m2:
            missing.append(manager2)
        if missing:
            return (
                jsonify(
                    {
                        "error": f"Unknown manager(s): {', '.join(missing)}.",
                        "available_managers": MANAGER_NAMES,
                    }
                ),
                404,
            )

        return jsonify(build_h2h_report(resolved_m1, resolved_m2))

    return flask_app


app = create_app()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=True)
