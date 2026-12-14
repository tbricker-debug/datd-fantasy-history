"""Realistic mocked Yahoo Fantasy Sports API v2 ?format=json payloads for tests."""

from __future__ import annotations

from typing import Any


def make_league_meta(
    *,
    league_key: str,
    league_id: str,
    name: str,
    season: str,
    renew: str = "",
    renewed: str = "",
    num_teams: int = 3,
    start_week: str = "1",
    end_week: str = "2",
    current_week: int = 2,
    is_finished: int = 1,
) -> dict[str, Any]:
    return {
        "league_key": league_key,
        "league_id": league_id,
        "name": name,
        "url": f"https://football.fantasysports.yahoo.com/f1/{league_id}",
        "game_code": "nfl",
        "season": season,
        "num_teams": num_teams,
        "scoring_type": "head",
        "start_week": start_week,
        "end_week": end_week,
        "current_week": current_week,
        "is_finished": is_finished,
        "renew": renew,
        "renewed": renewed,
    }


def make_team_core(
    *,
    team_key: str,
    team_id: str,
    name: str,
    managers: list[dict[str, Any]],
    waiver_priority: int = 1,
    number_of_moves: str = "10",
    number_of_trades: int = 1,
    draft_grade: str = "A-",
    logo_url: str = "https://s.yimg.com/logo.png",
) -> list[Any]:
    """Build Yahoo's quirky list-of-dicts team metadata array with `[]` placeholders."""
    return [
        {"team_key": team_key},
        {"team_id": team_id},
        {"name": name},
        [],
        {"url": f"https://football.fantasysports.yahoo.com/f1/team/{team_id}"},
        {"team_logos": [{"team_logo": {"size": "large", "url": logo_url}}]},
        [],
        {"waiver_priority": waiver_priority},
        {"number_of_moves": number_of_moves},
        {"number_of_trades": number_of_trades},
        [],
        {"draft_grade": draft_grade},
        {"managers": [{"manager": mgr} for mgr in managers]},
    ]


def make_standings_payload(
    league_meta: dict[str, Any],
    teams_spec: list[dict[str, Any]],
) -> dict[str, Any]:
    teams_dict: dict[str, Any] = {}
    for idx, spec in enumerate(teams_spec):
        core = make_team_core(
            team_key=spec["team_key"],
            team_id=spec["team_id"],
            name=spec["name"],
            managers=spec["managers"],
            waiver_priority=spec.get("waiver_priority", idx + 1),
            number_of_moves=str(spec.get("moves", 12)),
            number_of_trades=spec.get("trades", 1),
            draft_grade=spec.get("draft_grade", "B+"),
        )
        teams_dict[str(idx)] = {
            "team": [
                core,
                {
                    "team_points": {
                        "coverage_type": "season",
                        "season": league_meta["season"],
                        "total": str(spec["points_for"]),
                    }
                },
                {
                    "team_standings": {
                        "rank": spec["rank"],
                        "playoff_seed": str(spec.get("playoff_seed", spec["rank"])),
                        "outcome_totals": {
                            "wins": str(spec["wins"]),
                            "losses": str(spec["losses"]),
                            "ties": spec.get("ties", 0),
                            "percentage": str(spec.get("percentage", ".500")),
                        },
                        "points_for": str(spec["points_for"]),
                        "points_against": str(spec["points_against"]),
                    }
                },
            ]
        }
    teams_dict["count"] = len(teams_spec)

    return {
        "fantasy_content": {
            "league": [
                league_meta,
                {"standings": [{"teams": teams_dict}]},
            ]
        }
    }


def make_scoreboard_payload(
    league_meta: dict[str, Any],
    *,
    week: int,
    matchups_spec: list[dict[str, Any]],
) -> dict[str, Any]:
    matchups_dict: dict[str, Any] = {}
    for idx, m in enumerate(matchups_spec):
        teams_dict: dict[str, Any] = {}
        for t_idx, team_spec in enumerate(m["teams"]):
            core = make_team_core(
                team_key=team_spec["team_key"],
                team_id=team_spec["team_id"],
                name=team_spec["name"],
                managers=team_spec["managers"],
            )
            teams_dict[str(t_idx)] = {
                "team": [
                    core,
                    {
                        "win_probability": team_spec.get("win_probability", 0.5),
                        "team_points": {
                            "coverage_type": "week",
                            "week": str(week),
                            "total": str(team_spec["points"]),
                        },
                        "team_projected_points": {
                            "coverage_type": "week",
                            "week": str(week),
                            "total": str(team_spec.get("projected_points", "110.00")),
                        },
                    },
                ]
            }
        teams_dict["count"] = len(m["teams"])

        matchup_obj: dict[str, Any] = {
            "week": str(week),
            "week_start": m.get("week_start", f"{league_meta['season']}-09-0{week}"),
            "week_end": m.get("week_end", f"{league_meta['season']}-09-1{week}"),
            "status": m.get("status", "postevent"),
            "is_playoffs": "1" if m.get("is_playoffs") else "0",
            "is_consolation": "1" if m.get("is_consolation") else "0",
            "is_tied": 1 if m.get("is_tied") else 0,
            "0": {"teams": teams_dict},
        }
        if m.get("winner_team_key"):
            matchup_obj["winner_team_key"] = m["winner_team_key"]

        matchups_dict[str(idx)] = {"matchup": matchup_obj}
    matchups_dict["count"] = len(matchups_spec)

    return {
        "fantasy_content": {
            "league": [
                league_meta,
                {
                    "scoreboard": {
                        "week": str(week),
                        "0": {"matchups": matchups_dict},
                    }
                },
            ]
        }
    }


def make_draft_results_payload(
    league_meta: dict[str, Any],
    picks_spec: list[dict[str, Any]],
) -> dict[str, Any]:
    results_dict: dict[str, Any] = {}
    for idx, pick in enumerate(picks_spec):
        entry: dict[str, Any] = {
            "pick": pick["pick"],
            "round": pick["round"],
            "team_key": pick["team_key"],
            "player_key": pick["player_key"],
        }
        if "cost" in pick and pick["cost"] is not None:
            entry["cost"] = str(pick["cost"])
        results_dict[str(idx)] = {"draft_result": entry}
    results_dict["count"] = len(picks_spec)

    return {
        "fantasy_content": {
            "league": [
                league_meta,
                {"draft_results": results_dict},
            ]
        }
    }


def make_players_payload(
    league_meta: dict[str, Any],
    players_spec: list[dict[str, str]],
) -> dict[str, Any]:
    players_dict: dict[str, Any] = {}
    for idx, p in enumerate(players_spec):
        players_dict[str(idx)] = {
            "player": [
                [
                    {"player_key": p["player_key"]},
                    {"player_id": p["player_key"].split(".")[-1]},
                    {"name": {"full": p["full_name"]}},
                    [],
                    {"editorial_team_abbr": p["team_abbr"]},
                    {"display_position": p["position"]},
                ]
            ]
        }
    players_dict["count"] = len(players_spec)

    return {
        "fantasy_content": {
            "league": [
                league_meta,
                {"players": players_dict},
            ]
        }
    }


def build_three_season_mock_dataset() -> dict[str, dict[str, Any]]:
    """Return a URL-path-to-payload mapping for a 3-season NFL league (2024 -> 2023 -> 2022)."""
    tom_2024 = {
        "manager_id": "1",
        "nickname": "Tom",
        "guid": "GUID_TOM_001",
        "is_commissioner": "1",
        "email": "tom@example.com",
        "image_url": "https://s.yimg.com/tom-2024.jpg",
    }
    comgr_2024 = {
        "manager_id": "9",
        "nickname": "Sam",
        "guid": "GUID_SAM_099",
        "is_comanager": "1",
    }
    alex_2024 = {
        "manager_id": "2",
        "nickname": "Alex",
        "guid": "GUID_ALEX_002",
        "image_url": "https://s.yimg.com/alex-2024.jpg",
    }
    maya_2024 = {
        "manager_id": "3",
        "nickname": "Maya",
        "guid": "GUID_MAYA_003",
    }

    # --- Season 2024 (449.l.99999) renews 423_55555 ---
    meta_2024 = make_league_meta(
        league_key="449.l.99999",
        league_id="99999",
        name="DATD Fantasy League",
        season="2024",
        renew="423_55555",
        num_teams=3,
        start_week="1",
        end_week="2",
        current_week=2,
        is_finished=1,
    )
    standings_2024 = make_standings_payload(
        meta_2024,
        [
            {
                "team_key": "449.l.99999.t.1",
                "team_id": "1",
                "name": "Gridiron Gurus",
                "managers": [tom_2024, comgr_2024],
                "rank": 1,
                "wins": 2,
                "losses": 0,
                "ties": 0,
                "percentage": "1.000",
                "points_for": "265.40",
                "points_against": "210.10",
            },
            {
                "team_key": "449.l.99999.t.2",
                "team_id": "2",
                "name": "Touchdown Titans",
                "managers": [alex_2024],
                "rank": 2,
                "wins": 1,
                "losses": 1,
                "ties": 0,
                "percentage": ".500",
                "points_for": "230.00",
                "points_against": "235.20",
            },
            {
                "team_key": "449.l.99999.t.3",
                "team_id": "3",
                "name": "Fourth & Goal",
                "managers": [maya_2024],
                "rank": 3,
                "wins": 0,
                "losses": 2,
                "ties": 0,
                "percentage": ".000",
                "points_for": "188.50",
                "points_against": "238.60",
            },
        ],
    )
    sb_2024_w1 = make_scoreboard_payload(
        meta_2024,
        week=1,
        matchups_spec=[
            {
                "winner_team_key": "449.l.99999.t.1",
                "teams": [
                    {
                        "team_key": "449.l.99999.t.1",
                        "team_id": "1",
                        "name": "Gridiron Gurus",
                        "managers": [tom_2024, comgr_2024],
                        "points": "132.10",
                        "projected_points": "120.00",
                        "win_probability": 1.0,
                    },
                    {
                        "team_key": "449.l.99999.t.2",
                        "team_id": "2",
                        "name": "Touchdown Titans",
                        "managers": [alex_2024],
                        "points": "114.50",
                        "projected_points": "118.20",
                        "win_probability": 0.0,
                    },
                ],
            }
        ],
    )
    sb_2024_w2 = make_scoreboard_payload(
        meta_2024,
        week=2,
        matchups_spec=[
            {
                "is_playoffs": True,
                "winner_team_key": "449.l.99999.t.1",
                "teams": [
                    {
                        "team_key": "449.l.99999.t.1",
                        "team_id": "1",
                        "name": "Gridiron Gurus",
                        "managers": [tom_2024, comgr_2024],
                        "points": "133.30",
                    },
                    {
                        "team_key": "449.l.99999.t.3",
                        "team_id": "3",
                        "name": "Fourth & Goal",
                        "managers": [maya_2024],
                        "points": "95.60",
                    },
                ],
            }
        ],
    )
    draft_2024 = make_draft_results_payload(
        meta_2024,
        [
            {"pick": 1, "round": 1, "team_key": "449.l.99999.t.1", "player_key": "449.p.30972", "cost": 65},
            {"pick": 2, "round": 1, "team_key": "449.l.99999.t.2", "player_key": "449.p.32671", "cost": 61},
            {"pick": 3, "round": 1, "team_key": "449.l.99999.t.3", "player_key": "449.p.33389", "cost": 54},
        ],
    )
    players_2024 = make_players_payload(
        meta_2024,
        [
            {"player_key": "449.p.30972", "full_name": "Christian McCaffrey", "position": "RB", "team_abbr": "SF"},
            {"player_key": "449.p.32671", "full_name": "CeeDee Lamb", "position": "WR", "team_abbr": "DAL"},
            {"player_key": "449.p.33389", "full_name": "Breece Hall", "position": "RB", "team_abbr": "NYJ"},
        ],
    )

    # --- Season 2023 (423.l.55555) renews 414_11111 ---
    # Tom changed team name AND nickname; Alex changed team name.
    tom_2023 = {
        "manager_id": "2",
        "nickname": "Tommy",
        "guid": "GUID_TOM_001",
        "is_commissioner": "1",
        "image_url": "https://s.yimg.com/tom-2023.jpg",
    }
    alex_2023 = {
        "manager_id": "1",
        "nickname": "Alex",
        "guid": "GUID_ALEX_002",
    }
    meta_2023 = make_league_meta(
        league_key="423.l.55555",
        league_id="55555",
        name="DATD Fantasy League",
        season="2023",
        renew="414_11111",
        renewed="449_99999",
        num_teams=2,
        start_week="1",
        end_week="1",
        current_week=1,
        is_finished=1,
    )
    standings_2023 = make_standings_payload(
        meta_2023,
        [
            {
                "team_key": "423.l.55555.t.1",
                "team_id": "1",
                "name": "Redzone Raiders",
                "managers": [alex_2023],
                "rank": 1,
                "wins": 1,
                "losses": 0,
                "percentage": "1.000",
                "points_for": "140.00",
                "points_against": "125.00",
            },
            {
                "team_key": "423.l.55555.t.2",
                "team_id": "2",
                "name": "Brady's Bunch",
                "managers": [tom_2023],
                "rank": 2,
                "wins": 0,
                "losses": 1,
                "percentage": ".000",
                "points_for": "125.00",
                "points_against": "140.00",
            },
        ],
    )
    sb_2023_w1 = make_scoreboard_payload(
        meta_2023,
        week=1,
        matchups_spec=[
            {
                "winner_team_key": "423.l.55555.t.1",
                "teams": [
                    {
                        "team_key": "423.l.55555.t.1",
                        "team_id": "1",
                        "name": "Redzone Raiders",
                        "managers": [alex_2023],
                        "points": "140.00",
                    },
                    {
                        "team_key": "423.l.55555.t.2",
                        "team_id": "2",
                        "name": "Brady's Bunch",
                        "managers": [tom_2023],
                        "points": "125.00",
                    },
                ],
            }
        ],
    )
    draft_2023 = make_draft_results_payload(
        meta_2023,
        [
            {"pick": 1, "round": 1, "team_key": "423.l.55555.t.1", "player_key": "423.p.32692"},
            {"pick": 2, "round": 1, "team_key": "423.l.55555.t.2", "player_key": "423.p.30972"},
        ],
    )

    # --- Season 2022 (414.l.11111) origin season (no renew) ---
    tom_2022 = {
        "manager_id": "1",
        "nickname": "Tom",
        "guid": "GUID_TOM_001",
    }
    alex_2022 = {
        "manager_id": "2",
        "nickname": "Alex",
        "guid": "GUID_ALEX_002",
    }
    meta_2022 = make_league_meta(
        league_key="414.l.11111",
        league_id="11111",
        name="DATD Founding Season",
        season="2022",
        renew="",
        renewed="423_55555",
        num_teams=2,
        start_week="1",
        end_week="1",
        current_week=1,
        is_finished=1,
    )
    standings_2022 = make_standings_payload(
        meta_2022,
        [
            {
                "team_key": "414.l.11111.t.1",
                "team_id": "1",
                "name": "Sunday Slayers",
                "managers": [tom_2022],
                "rank": 1,
                "wins": 0,
                "losses": 0,
                "ties": 1,
                "percentage": ".500",
                "points_for": "110.00",
                "points_against": "110.00",
            },
            {
                "team_key": "414.l.11111.t.2",
                "team_id": "2",
                "name": "Hail Marys",
                "managers": [alex_2022],
                "rank": 2,
                "wins": 0,
                "losses": 0,
                "ties": 1,
                "percentage": ".500",
                "points_for": "110.00",
                "points_against": "110.00",
            },
        ],
    )
    sb_2022_w1 = make_scoreboard_payload(
        meta_2022,
        week=1,
        matchups_spec=[
            {
                "is_tied": True,
                "teams": [
                    {
                        "team_key": "414.l.11111.t.1",
                        "team_id": "1",
                        "name": "Sunday Slayers",
                        "managers": [tom_2022],
                        "points": "110.00",
                    },
                    {
                        "team_key": "414.l.11111.t.2",
                        "team_id": "2",
                        "name": "Hail Marys",
                        "managers": [alex_2022],
                        "points": "110.00",
                    },
                ],
            }
        ],
    )
    draft_2022 = make_draft_results_payload(
        meta_2022,
        [
            {"pick": 1, "round": 1, "team_key": "414.l.11111.t.1", "player_key": "414.p.31868"},
            {"pick": 2, "round": 1, "team_key": "414.l.11111.t.2", "player_key": "414.p.30972"},
        ],
    )

    return {
        "/fantasy/v2/league/449.l.99999/standings": standings_2024,
        "/fantasy/v2/league/449.l.99999/scoreboard;week=1": sb_2024_w1,
        "/fantasy/v2/league/449.l.99999/scoreboard;week=2": sb_2024_w2,
        "/fantasy/v2/league/449.l.99999/draftresults": draft_2024,
        "/fantasy/v2/league/449.l.99999/players;player_keys=449.p.30972,449.p.32671,449.p.33389": players_2024,
        "/fantasy/v2/league/423.l.55555/standings": standings_2023,
        "/fantasy/v2/league/423.l.55555/scoreboard;week=1": sb_2023_w1,
        "/fantasy/v2/league/423.l.55555/draftresults": draft_2023,
        "/fantasy/v2/league/414.l.11111/standings": standings_2022,
        "/fantasy/v2/league/414.l.11111/scoreboard;week=1": sb_2022_w1,
        "/fantasy/v2/league/414.l.11111/draftresults": draft_2022,
    }
