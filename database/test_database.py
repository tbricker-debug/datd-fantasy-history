"""Unit tests for the SQLite fantasy football history database package."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from database import (
    database_session,
    get_all_time_standings,
    get_championship_totals,
    get_champions_history,
    get_connection,
    get_head_to_head,
    get_manager,
    get_manager_enrichment,
    get_manager_seasons,
    get_season_standings,
    get_top_rivalries,
    init_db,
    list_managers,
    list_seasons,
    resolve_db_path,
    save_league_history,
    upsert_manager,
    upsert_matchup,
    upsert_season,
    upsert_team_season,
)


@pytest.fixture
def db_conn() -> sqlite3.Connection:
    """Provide an initialized in-memory SQLite connection."""
    conn = get_connection(":memory:")
    init_db(conn)
    yield conn
    conn.close()


@pytest.fixture
def populated_db(db_conn: sqlite3.Connection) -> sqlite3.Connection:
    """Populate an in-memory database with 3 seasons of sample fantasy data.

    Managers:
      - guid_alice ("Alice"): 3 seasons, 2 championships (2021, 2023), 30-11-1 (.7262)
      - guid_bob   ("Bob"):   3 seasons, 1 championship  (2022),       24-18-0 (.5714)
      - guid_carol ("Carol"): 3 seasons, 0 championships,              24-18-0 (.5714, fewer pts than Bob)
      - guid_dave  ("Dave"):  2 seasons, 0 championships,              8-19-1  (.3036)
      - guid_eve   ("Eve"):   0 seasons (registered manager with no games yet)
    """
    managers = [
        ("guid_alice", "Alice", "alice@example.com"),
        ("guid_bob", "Bob", "bob@example.com"),
        ("guid_carol", "Carol", "carol@example.com"),
        ("guid_dave", "Dave", "dave@example.com"),
        ("guid_eve", "Eve", None),
    ]
    for guid, nickname, email in managers:
        upsert_manager(db_conn, guid, nickname, email=email)

    upsert_season(db_conn, 2021, league_key="406.l.1001", name="DATD 2021", num_teams=4)
    upsert_season(db_conn, 2022, league_key="414.l.2002", name="DATD 2022", num_teams=4)
    upsert_season(db_conn, 2023, league_key="423.l.3003", name="DATD 2023", num_teams=4)

    # 2021 season: Alice wins title
    upsert_team_season(
        db_conn, 2021, "guid_alice",
        rank=1, wins=11, losses=2, ties=1,
        points_for=1750.5, points_against=1420.0, is_champion=True,
        team_name="Alice's Aces",
    )
    upsert_team_season(
        db_conn, 2021, "guid_bob",
        rank=2, wins=8, losses=6, ties=0,
        points_for=1610.0, points_against=1550.25, is_champion=False,
        team_name="Bob's Blitz",
    )
    upsert_team_season(
        db_conn, 2021, "guid_carol",
        rank=3, wins=7, losses=7, ties=0,
        points_for=1520.0, points_against=1540.0, is_champion=False,
        team_name="Carol's Crushers",
    )
    upsert_team_season(
        db_conn, 2021, "guid_dave",
        rank=4, wins=3, losses=10, ties=1,
        points_for=1310.75, points_against=1680.5, is_champion=False,
        team_name="Dave's Underdogs",
    )

    # 2022 season: Bob wins title
    upsert_team_season(
        db_conn, 2022, "guid_bob",
        rank=1, wins=10, losses=4, ties=0,
        points_for=1820.25, points_against=1490.0, is_champion=True,
        team_name="Bob's Dynasty",
    )
    upsert_team_season(
        db_conn, 2022, "guid_alice",
        rank=2, wins=9, losses=5, ties=0,
        points_for=1695.0, points_against=1510.5, is_champion=False,
        team_name="Alice's Aces II",
    )
    upsert_team_season(
        db_conn, 2022, "guid_carol",
        rank=3, wins=8, losses=6, ties=0,
        points_for=1600.5, points_against=1580.0, is_champion=False,
        team_name="Carol's Comeback",
    )
    upsert_team_season(
        db_conn, 2022, "guid_dave",
        rank=4, wins=5, losses=9, ties=0,
        points_for=1390.0, points_against=1700.0, is_champion=False,
        team_name="Dave's Rebuilders",
    )

    # 2023 season: Alice wins second title; Dave sits out
    upsert_team_season(
        db_conn, 2023, "guid_alice",
        rank=1, wins=10, losses=4, ties=0,
        points_for=1810.0, points_against=1500.0, is_champion=True,
        team_name="Alice's Empire",
    )
    upsert_team_season(
        db_conn, 2023, "guid_carol",
        rank=2, wins=9, losses=5, ties=0,
        points_for=1705.25, points_against=1560.75, is_champion=False,
        team_name="Carol's Contenders",
    )
    upsert_team_season(
        db_conn, 2023, "guid_bob",
        rank=3, wins=6, losses=8, ties=0,
        points_for=1540.0, points_against=1630.0, is_champion=False,
        team_name="Bob's Hangover",
    )

    # Matchups between Alice and Bob across 3 seasons
    # 1) 2021 Wk 1 (regular): Alice wins 130.5 - 112.0
    upsert_matchup(db_conn, 2021, 1, "guid_alice", "guid_bob", 130.5, 112.0)
    # 2) 2021 Wk 16 (playoffs): Alice wins 145.2 - 128.8
    upsert_matchup(
        db_conn, 2021, 16, "guid_bob", "guid_alice", 128.8, 145.2, is_playoffs=True
    )
    # 3) 2022 Wk 3 (regular): Bob wins 122.0 - 115.5
    upsert_matchup(db_conn, 2022, 3, "guid_alice", "guid_bob", 115.5, 122.0)
    # 4) 2022 Wk 16 (playoffs): Bob wins 139.0 - 131.0
    upsert_matchup(
        db_conn, 2022, 16, "guid_bob", "guid_alice", 139.0, 131.0, is_playoffs=True
    )
    # 5) 2023 Wk 5 (regular): Tie 110.0 - 110.0
    upsert_matchup(db_conn, 2023, 5, "guid_alice", "guid_bob", 110.0, 110.0)
    # 6) 2023 Wk 15 (consolation): Alice wins 118.0 - 95.0
    upsert_matchup(
        db_conn, 2023, 15, "guid_alice", "guid_bob", 118.0, 95.0, is_consolation=True
    )

    # Matchup between Carol and Dave (2021 Wk 2)
    upsert_matchup(db_conn, 2021, 2, "guid_carol", "guid_dave", 104.5, 104.5)

    return db_conn


def test_schema_creation_and_idempotency(db_conn: sqlite3.Connection) -> None:
    """init_db creates all required tables and can be safely called repeatedly."""
    init_db(db_conn)

    tables = {
        row["name"]
        for row in db_conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }
    assert {"managers", "seasons", "team_seasons", "matchups"}.issubset(tables)

    manager_cols = {
        row["name"]: row["pk"]
        for row in db_conn.execute("PRAGMA table_info(managers)").fetchall()
    }
    assert manager_cols["guid"] == 1

    team_season_cols = {
        row["name"]
        for row in db_conn.execute("PRAGMA table_info(team_seasons)").fetchall()
    }
    assert {
        "season_year",
        "manager_guid",
        "rank",
        "wins",
        "losses",
        "ties",
        "points_for",
        "points_against",
        "is_champion",
    }.issubset(team_season_cols)


def test_foreign_key_constraints_enforced(db_conn: sqlite3.Connection) -> None:
    """Foreign keys prevent orphan team_seasons or matchups."""
    upsert_season(db_conn, 2024)
    with pytest.raises(sqlite3.IntegrityError):
        upsert_team_season(db_conn, 2024, "nonexistent_guid", wins=5, losses=5)


def test_upserts_are_idempotent_and_canonicalize_matchups(
    db_conn: sqlite3.Connection,
) -> None:
    """Re-upserting managers, seasons, team_seasons, and swapped matchups updates in place."""
    upsert_manager(db_conn, "g1", "Alpha", email="alpha@example.com")
    upsert_manager(db_conn, "g1", "Alpha Prime")
    mgr = get_manager(db_conn, "g1")
    assert mgr is not None
    assert mgr["nickname"] == "Alpha Prime"
    assert mgr["email"] == "alpha@example.com"  # preserved via COALESCE

    upsert_manager(db_conn, "g2", "Beta")
    upsert_season(db_conn, 2024, league_key="449.l.99", name="DATD 2024", num_teams=10)
    upsert_season(db_conn, 2024, is_finished=False)
    seasons = list_seasons(db_conn)
    assert len(seasons) == 1
    assert seasons[0]["league_key"] == "449.l.99"
    assert seasons[0]["is_finished"] is False

    # Insert matchup with (g2, g1), then update with (g1, g2)
    first_id = upsert_matchup(db_conn, 2024, 1, "g2", "g1", 101.0, 99.0)
    second_id = upsert_matchup(db_conn, 2024, 1, "g1", "g2", 120.0, 105.0)
    assert first_id == second_id

    count = db_conn.execute("SELECT COUNT(*) AS c FROM matchups").fetchone()["c"]
    assert count == 1

    h2h = get_head_to_head(db_conn, "g1", "g2")
    assert h2h["total_games"] == 1
    assert h2h["manager_a_wins"] == 1
    assert h2h["manager_a_points_for"] == 120.0
    assert h2h["manager_b_points_for"] == 105.0


def test_matchup_explicit_tiebreaker_winner(db_conn: sqlite3.Connection) -> None:
    """Playoff tiebreakers with equal points honor explicit winner_guid."""
    upsert_manager(db_conn, "g1", "Alpha")
    upsert_manager(db_conn, "g2", "Beta")
    upsert_season(db_conn, 2024)

    upsert_matchup(
        db_conn,
        2024,
        16,
        "g1",
        "g2",
        115.0,
        115.0,
        winner_guid="g2",
        is_playoffs=True,
    )
    h2h = get_head_to_head(db_conn, "g1", "g2")
    assert h2h["manager_a_wins"] == 0
    assert h2h["manager_b_wins"] == 1
    assert h2h["ties"] == 0
    assert h2h["manager_b_playoff_wins"] == 1


def test_all_time_standings_sorted_by_win_pct(populated_db: sqlite3.Connection) -> None:
    """All-time standings aggregate multi-year records and sort by win percentage."""
    standings = get_all_time_standings(populated_db)

    assert [row["nickname"] for row in standings] == [
        "Alice",
        "Bob",
        "Carol",
        "Dave",
        "Eve",
    ]
    assert [row["rank"] for row in standings] == [1, 2, 3, 4, 5]

    alice = standings[0]
    assert alice["seasons_played"] == 3
    assert alice["wins"] == 30
    assert alice["losses"] == 11
    assert alice["ties"] == 1
    assert alice["total_games"] == 42
    assert alice["win_pct"] == pytest.approx(30.5 / 42, abs=1e-4)
    assert alice["points_for"] == 5255.5
    assert alice["points_against"] == 4430.5
    assert alice["point_differential"] == 825.0
    assert alice["championships"] == 2
    assert alice["avg_finish"] == 1.33

    # Bob and Carol share identical 24-18-0 (.5714) records; Bob leads on points_for
    bob, carol = standings[1], standings[2]
    assert bob["win_pct"] == carol["win_pct"] == pytest.approx(24 / 42, abs=1e-4)
    assert bob["points_for"] > carol["points_for"]

    # Dave includes a tie in win_pct calculation
    dave = standings[3]
    assert dave["seasons_played"] == 2
    assert dave["wins"] == 8
    assert dave["losses"] == 19
    assert dave["ties"] == 1
    assert dave["win_pct"] == pytest.approx(8.5 / 28, abs=1e-4)

    # Eve has 0 seasons
    eve = standings[4]
    assert eve["seasons_played"] == 0
    assert eve["win_pct"] == 0.0
    assert eve["avg_finish"] is None

    # min_seasons filter excludes Eve
    active_standings = get_all_time_standings(populated_db, min_seasons=1)
    assert [row["nickname"] for row in active_standings] == [
        "Alice",
        "Bob",
        "Carol",
        "Dave",
    ]


def test_championship_totals(populated_db: sqlite3.Connection) -> None:
    """Championship totals count titles and list winning years per manager."""
    totals = get_championship_totals(populated_db)
    assert [row["nickname"] for row in totals] == [
        "Alice",
        "Bob",
        "Carol",
        "Dave",
        "Eve",
    ]
    assert totals[0]["championships"] == 2
    assert totals[0]["championship_years"] == [2021, 2023]
    assert totals[1]["championships"] == 1
    assert totals[1]["championship_years"] == [2022]
    assert totals[2]["championships"] == 0
    assert totals[2]["championship_years"] == []

    champions_only = get_championship_totals(populated_db, include_zero=False)
    assert [row["nickname"] for row in champions_only] == ["Alice", "Bob"]


def test_head_to_head_rivalry_record_and_symmetry(
    populated_db: sqlite3.Connection,
) -> None:
    """Head-to-head computes aggregate rivalry stats, playoff splits, and symmetry."""
    alice_vs_bob = get_head_to_head(populated_db, "guid_alice", "guid_bob")
    assert alice_vs_bob["manager_a"] == {"guid": "guid_alice", "nickname": "Alice"}
    assert alice_vs_bob["manager_b"] == {"guid": "guid_bob", "nickname": "Bob"}
    assert alice_vs_bob["total_games"] == 6
    assert alice_vs_bob["manager_a_wins"] == 3
    assert alice_vs_bob["manager_b_wins"] == 2
    assert alice_vs_bob["ties"] == 1
    assert alice_vs_bob["manager_a_win_pct"] == pytest.approx(3.5 / 6, abs=1e-4)
    assert alice_vs_bob["manager_b_win_pct"] == pytest.approx(2.5 / 6, abs=1e-4)
    assert alice_vs_bob["manager_a_points_for"] == 750.2
    assert alice_vs_bob["manager_b_points_for"] == 706.8
    assert alice_vs_bob["manager_a_avg_points"] == round(750.2 / 6, 2)
    assert alice_vs_bob["manager_b_avg_points"] == round(706.8 / 6, 2)
    assert alice_vs_bob["leader_guid"] == "guid_alice"
    assert alice_vs_bob["playoff_games"] == 2
    assert alice_vs_bob["manager_a_playoff_wins"] == 1
    assert alice_vs_bob["manager_b_playoff_wins"] == 1
    assert alice_vs_bob["playoff_ties"] == 0
    assert [(m["season_year"], m["week"]) for m in alice_vs_bob["matchups"]] == [
        (2021, 1),
        (2021, 16),
        (2022, 3),
        (2022, 16),
        (2023, 5),
        (2023, 15),
    ]

    # Symmetric when called in reverse order
    bob_vs_alice = get_head_to_head(populated_db, "guid_bob", "guid_alice")
    assert bob_vs_alice["manager_a_wins"] == alice_vs_bob["manager_b_wins"]
    assert bob_vs_alice["manager_b_wins"] == alice_vs_bob["manager_a_wins"]
    assert bob_vs_alice["ties"] == alice_vs_bob["ties"]
    assert bob_vs_alice["manager_a_points_for"] == alice_vs_bob["manager_b_points_for"]
    assert bob_vs_alice["leader_guid"] == "guid_alice"


def test_head_to_head_filters_and_empty_series(
    populated_db: sqlite3.Connection,
) -> None:
    """Head-to-head supports playoff/consolation filtering and empty rivalries."""
    no_consolation = get_head_to_head(
        populated_db, "guid_alice", "guid_bob", include_consolation=False
    )
    assert no_consolation["total_games"] == 5
    assert no_consolation["manager_a_wins"] == 2
    assert no_consolation["manager_b_wins"] == 2
    assert no_consolation["ties"] == 1
    assert no_consolation["leader_guid"] is None

    regular_only = get_head_to_head(
        populated_db,
        "guid_alice",
        "guid_bob",
        include_playoffs=False,
        include_consolation=False,
    )
    assert regular_only["total_games"] == 3
    assert regular_only["playoff_games"] == 0
    assert regular_only["manager_a_wins"] == 1
    assert regular_only["manager_b_wins"] == 1
    assert regular_only["ties"] == 1

    # Alice and Carol have never played each other in sample matchups
    never_played = get_head_to_head(populated_db, "guid_alice", "guid_carol")
    assert never_played["total_games"] == 0
    assert never_played["manager_a_wins"] == 0
    assert never_played["manager_b_wins"] == 0
    assert never_played["ties"] == 0
    assert never_played["manager_a_win_pct"] == 0.0
    assert never_played["manager_a_avg_points"] == 0.0
    assert never_played["leader_guid"] is None
    assert never_played["matchups"] == []


def test_head_to_head_handles_raw_noncanonical_rows(
    db_conn: sqlite3.Connection,
) -> None:
    """Head-to-head handles matchups inserted directly without canonical ordering."""
    upsert_manager(db_conn, "z_mgr", "Zed")
    upsert_manager(db_conn, "a_mgr", "Amy")
    upsert_season(db_conn, 2024)

    db_conn.execute(
        """
        INSERT INTO matchups (
            season_year, week, manager1_guid, manager2_guid,
            manager1_points, manager2_points, winner_guid, is_tie
        ) VALUES (2024, 1, 'z_mgr', 'a_mgr', 100.0, 125.0, NULL, 0)
        """
    )
    db_conn.commit()

    record = get_head_to_head(db_conn, "a_mgr", "z_mgr")
    assert record["manager_a_wins"] == 1
    assert record["manager_b_wins"] == 0
    assert record["manager_a_points_for"] == 125.0
    assert record["manager_b_points_for"] == 100.0


def test_validation_errors(db_conn: sqlite3.Connection) -> None:
    """Invalid inputs raise clear ValueErrors."""
    upsert_manager(db_conn, "g1", "Alpha")
    upsert_manager(db_conn, "g2", "Beta")
    upsert_season(db_conn, 2024)

    with pytest.raises(ValueError):
        upsert_manager(db_conn, "", "No Guid")
    with pytest.raises(ValueError):
        upsert_manager(db_conn, "g3", "   ")
    with pytest.raises(ValueError):
        upsert_season(db_conn, True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        upsert_team_season(db_conn, 2024, "g1", wins=-1)
    with pytest.raises(ValueError):
        upsert_team_season(db_conn, 2024, "g1", rank=0)
    with pytest.raises(ValueError):
        upsert_matchup(db_conn, 2024, 0, "g1", "g2", 100.0, 90.0)
    with pytest.raises(ValueError):
        upsert_matchup(db_conn, 2024, 1, "g1", "g1", 100.0, 90.0)
    with pytest.raises(ValueError):
        upsert_matchup(db_conn, 2024, 1, "g1", "g2", 100.0, 90.0, winner_guid="g3")
    with pytest.raises(ValueError):
        upsert_matchup(
            db_conn, 2024, 1, "g1", "g2", 100.0, 100.0, winner_guid="g1", is_tie=True
        )
    with pytest.raises(ValueError):
        get_all_time_standings(db_conn, min_seasons=-1)
    with pytest.raises(ValueError):
        get_head_to_head(db_conn, "g1", "g1")
    with pytest.raises(ValueError):
        get_head_to_head(db_conn, "g1", "missing_guid")


def test_season_and_manager_query_helpers(populated_db: sqlite3.Connection) -> None:
    """Helper queries return ordered managers, seasons, and season standings."""
    assert [m["nickname"] for m in list_managers(populated_db)] == [
        "Alice",
        "Bob",
        "Carol",
        "Dave",
        "Eve",
    ]
    assert [s["year"] for s in list_seasons(populated_db)] == [2023, 2022, 2021]

    standings_2022 = get_season_standings(populated_db, 2022)
    assert [row["nickname"] for row in standings_2022] == [
        "Bob",
        "Alice",
        "Carol",
        "Dave",
    ]
    assert standings_2022[0]["is_champion"] is True

    alice_seasons = get_manager_seasons(populated_db, "guid_alice")
    assert [s["season_year"] for s in alice_seasons] == [2021, 2022, 2023]
    assert [s["is_champion"] for s in alice_seasons] == [True, False, True]


def test_database_session_persistence_and_rollback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """database_session persists commits to disk and rolls back on errors."""
    db_file = tmp_path / "subdir" / "league.db"
    monkeypatch.setenv("FANTASY_DB_PATH", str(db_file))
    assert resolve_db_path() == str(db_file)

    with database_session(initialize=True) as conn:
        upsert_manager(conn, "g1", "Alpha", commit=False)

    with pytest.raises(RuntimeError):
        with database_session(db_file) as conn:
            upsert_manager(conn, "g2", "Rolled Back", commit=False)
            raise RuntimeError("abort transaction")

    with database_session(db_file) as conn:
        assert get_manager(conn, "g1") is not None
        assert get_manager(conn, "g2") is None


def test_dashboard_query_helpers(populated_db: sqlite3.Connection) -> None:
    """Champions history, manager enrichment, and top rivalries reflect real SQLite rows."""
    champs = get_champions_history(populated_db)
    assert [c["season"] for c in champs] == [2023, 2022, 2021]
    assert champs[0]["manager"] == "Alice"
    assert champs[0]["runner_up"] == "Carol"
    assert champs[1]["manager"] == "Bob"
    assert champs[1]["championship_score"] == "139.0 - 131.0"
    assert champs[2]["manager"] == "Alice"
    assert champs[2]["championship_score"] == "145.2 - 128.8"

    enrichment = get_manager_enrichment(populated_db)
    assert enrichment["guid_alice"]["current_team"] == "Alice's Empire"
    assert enrichment["guid_alice"]["best_finish"] == 1
    assert enrichment["guid_alice"]["playoff_appearances"] == 3
    assert enrichment["guid_bob"]["current_team"] == "Bob's Hangover"
    assert enrichment["guid_bob"]["playoff_appearances"] == 2
    assert enrichment["guid_eve"]["best_finish"] is None

    rivalries = get_top_rivalries(populated_db, limit=2)
    assert rivalries[0] == ("guid_alice", "guid_bob")


def test_save_league_history_persists_yahoo_models(db_conn: sqlite3.Connection) -> None:
    """save_league_history converts yahoo_api LeagueHistory objects into SQLite rows."""
    from yahoo_api.models import (
        LeagueHistory,
        LeagueMetadata,
        ManagerProfile,
        Matchup,
        MatchupTeam,
        SeasonData,
        TeamStanding,
    )

    history = LeagueHistory(
        starting_league_key="449.l.100",
        managers={
            "g_a": ManagerProfile(guid="g_a", canonical_name="Alice", emails=["a@x.com"]),
            "g_b": ManagerProfile(guid="g_b", canonical_name="Bob"),
        },
        seasons=[
            SeasonData(
                metadata=LeagueMetadata(
                    league_key="449.l.100",
                    league_id="100",
                    name="Test League",
                    season=2024,
                    num_teams=2,
                    is_finished=True,
                ),
                standings=[
                    TeamStanding(
                        league_key="449.l.100",
                        season=2024,
                        team_key="449.l.100.t.1",
                        team_id="1",
                        team_name="Aces",
                        manager_guid="g_a",
                        manager_nickname="Alice",
                        rank=1,
                        wins=10,
                        losses=4,
                        points_for=1500.0,
                        points_against=1300.0,
                    ),
                    TeamStanding(
                        league_key="449.l.100",
                        season=2024,
                        team_key="449.l.100.t.2",
                        team_id="2",
                        team_name="Blitz",
                        manager_guid="g_b",
                        manager_nickname="Bob",
                        rank=2,
                        wins=8,
                        losses=6,
                        points_for=1400.0,
                        points_against=1450.0,
                    ),
                ],
                matchups=[
                    Matchup(
                        league_key="449.l.100",
                        season=2024,
                        week=16,
                        status="postevent",
                        is_playoffs=True,
                        winner_manager_guid="g_a",
                        teams=[
                            MatchupTeam("449.l.100.t.1", "1", "Aces", "g_a", points=130.5),
                            MatchupTeam("449.l.100.t.2", "2", "Blitz", "g_b", points=112.0),
                        ],
                    ),
                    # Pre-event matchup should be skipped
                    Matchup(
                        league_key="449.l.100",
                        season=2024,
                        week=17,
                        status="preevent",
                        teams=[
                            MatchupTeam("449.l.100.t.1", "1", "Aces", "g_a", points=0.0),
                            MatchupTeam("449.l.100.t.2", "2", "Blitz", "g_b", points=0.0),
                        ],
                    ),
                ],
            )
        ],
    )

    summary = save_league_history(db_conn, history)
    assert summary == {
        "seasons_synced": 1,
        "season_years": [2024],
        "managers_synced": 2,
        "team_seasons_synced": 2,
        "matchups_synced": 1,
    }
    champs = get_champions_history(db_conn)
    assert len(champs) == 1
    assert champs[0]["manager"] == "Alice"
    assert champs[0]["championship_score"] == "130.5 - 112.0"

