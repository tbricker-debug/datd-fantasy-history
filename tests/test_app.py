"""Automated pytest suite for the Flask web server, SQLite integration, and /api/sync."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest

from app import create_app
from database import (
    database_session,
    upsert_manager,
    upsert_matchup,
    upsert_season,
    upsert_team_season,
)
from yahoo_api import (
    HTTPResponse,
    LeagueHistoryCrawler,
    YahooAPIError,
    YahooAuthError,
    YahooConfigError,
    YahooFantasyClient,
    YahooOAuthClient,
    YahooRateLimitError,
)
from yahoo_api.tests.fixtures import build_three_season_mock_dataset


def _seed_sample_db(db_path: Path) -> None:
    """Populate a temporary SQLite DB with realistic multi-season league data."""
    with database_session(db_path, initialize=True) as conn:
        for guid, nickname in [
            ("guid_travis", "Travis B."),
            ("guid_elena", "Elena R."),
            ("guid_marcus", "Marcus V."),
            ("guid_riley", "Riley C."),
        ]:
            upsert_manager(conn, guid, nickname, commit=False)

        upsert_season(
            conn,
            2023,
            league_key="423.l.1001",
            name="DATD Fantasy League",
            num_teams=4,
            is_finished=True,
            commit=False,
        )
        upsert_season(
            conn,
            2024,
            league_key="449.l.2002",
            name="DATD Fantasy League",
            num_teams=4,
            is_finished=True,
            commit=False,
        )
        upsert_season(
            conn,
            2025,
            league_key="461.l.3003",
            name="DATD Fantasy League",
            num_teams=4,
            is_finished=True,
            commit=False,
        )

        # 2023: Travis wins title over Marcus
        upsert_team_season(
            conn, 2023, "guid_travis", rank=1, wins=11, losses=3, ties=0,
            points_for=1850.5, points_against=1590.0, is_champion=True,
            team_name="Gridiron Syndicate", commit=False,
        )
        upsert_team_season(
            conn, 2023, "guid_marcus", rank=2, wins=9, losses=5, ties=0,
            points_for=1780.0, points_against=1650.2, is_champion=False,
            team_name="Sunday Blitzers", commit=False,
        )
        upsert_team_season(
            conn, 2023, "guid_elena", rank=3, wins=7, losses=7, ties=0,
            points_for=1690.4, points_against=1700.0, is_champion=False,
            team_name="Fourth & Glory", commit=False,
        )
        upsert_team_season(
            conn, 2023, "guid_riley", rank=4, wins=4, losses=10, ties=0,
            points_for=1490.0, points_against=1870.7, is_champion=False,
            team_name="Waiver Wire Wolves", commit=False,
        )

        # 2024: Elena wins title over Travis
        upsert_team_season(
            conn, 2024, "guid_elena", rank=1, wins=12, losses=2, ties=0,
            points_for=1920.2, points_against=1550.0, is_champion=True,
            team_name="Fourth & Glory", commit=False,
        )
        upsert_team_season(
            conn, 2024, "guid_travis", rank=2, wins=10, losses=4, ties=0,
            points_for=1840.0, points_against=1620.5, is_champion=False,
            team_name="Gridiron Syndicate", commit=False,
        )
        upsert_team_season(
            conn, 2024, "guid_marcus", rank=3, wins=8, losses=5, ties=1,
            points_for=1725.5, points_against=1680.0, is_champion=False,
            team_name="Sunday Blitzers", commit=False,
        )
        upsert_team_season(
            conn, 2024, "guid_riley", rank=4, wins=3, losses=10, ties=1,
            points_for=1420.3, points_against=1855.5, is_champion=False,
            team_name="Waiver Wire Wolves", commit=False,
        )

        # 2025: Travis wins second title over Marcus
        upsert_team_season(
            conn, 2025, "guid_travis", rank=1, wins=12, losses=2, ties=0,
            points_for=1948.6, points_against=1610.1, is_champion=True,
            team_name="Gridiron Syndicate", commit=False,
        )
        upsert_team_season(
            conn, 2025, "guid_marcus", rank=2, wins=10, losses=4, ties=0,
            points_for=1812.0, points_against=1665.4, is_champion=False,
            team_name="Sunday Blitzers", commit=False,
        )
        upsert_team_season(
            conn, 2025, "guid_elena", rank=3, wins=8, losses=6, ties=0,
            points_for=1755.8, points_against=1702.0, is_champion=False,
            team_name="Fourth & Glory", commit=False,
        )
        upsert_team_season(
            conn, 2025, "guid_riley", rank=4, wins=5, losses=9, ties=0,
            points_for=1510.2, points_against=1849.1, is_champion=False,
            team_name="Waiver Wire Wolves", commit=False,
        )

        # Matchups across seasons
        upsert_matchup(conn, 2023, 2, "guid_travis", "guid_marcus", 131.5, 118.2, commit=False)
        upsert_matchup(
            conn, 2023, 17, "guid_travis", "guid_marcus", 144.0, 121.5,
            is_playoffs=True, commit=False,
        )
        upsert_matchup(conn, 2024, 4, "guid_travis", "guid_marcus", 112.0, 126.4, commit=False)
        upsert_matchup(
            conn, 2024, 17, "guid_elena", "guid_travis", 136.2, 131.7,
            is_playoffs=True, commit=False,
        )
        upsert_matchup(conn, 2025, 5, "guid_travis", "guid_marcus", 128.0, 128.0, commit=False)
        upsert_matchup(
            conn, 2025, 17, "guid_travis", "guid_marcus", 142.8, 129.4,
            is_playoffs=True, commit=False,
        )
        upsert_matchup(conn, 2025, 6, "guid_elena", "guid_riley", 140.2, 98.5, commit=False)


def _make_mock_crawler_factory(dataset: dict[str, dict[str, Any]]):
    """Build a crawler_factory backed by an in-memory Yahoo API fixture dataset."""

    def transport(
        method: str,
        url: str,
        headers: Any,
        body: bytes | None,
        timeout: float,
    ) -> HTTPResponse:
        if method == "POST" and "get_token" in url:
            payload = {"access_token": "mock-access-token", "expires_in": 3600}
            return HTTPResponse(
                status=200,
                body=json.dumps(payload).encode("utf-8"),
                headers={"content-type": "application/json"},
            )
        path = urlsplit(url).path
        if path not in dataset:
            return HTTPResponse(status=404, body=f"Unmocked path: {path}".encode("utf-8"), headers={})
        return HTTPResponse(
            status=200,
            body=json.dumps(dataset[path]).encode("utf-8"),
            headers={"content-type": "application/json"},
        )

    def factory() -> LeagueHistoryCrawler:
        oauth = YahooOAuthClient(
            client_id="test-client-id",
            client_secret="test-client-secret",
            refresh_token="test-refresh-token",
            transport=transport,
        )
        client = YahooFantasyClient(
            oauth_client=oauth,
            transport=transport,
            sleep_fn=lambda _: None,
        )
        return LeagueHistoryCrawler(client=client)

    return factory


@pytest.fixture()
def empty_client(tmp_path: Path):
    """Return a Flask test client backed by a fresh, empty SQLite database."""
    db_file = tmp_path / "empty.db"
    flask_app = create_app(db_path=db_file)
    flask_app.config["TESTING"] = True
    with flask_app.test_client() as test_client:
        yield test_client


@pytest.fixture()
def client(tmp_path: Path):
    """Return a Flask test client backed by a seeded SQLite database."""
    db_file = tmp_path / "seeded.db"
    _seed_sample_db(db_file)
    flask_app = create_app(db_path=db_file)
    flask_app.config["TESTING"] = True
    with flask_app.test_client() as test_client:
        yield test_client


def test_index_serves_dashboard_html_with_sync_button(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.content_type
    body = response.get_data(as_text=True)
    assert "Championship Trophy Room" in body
    assert "All-Time Leaderboard" in body
    assert "Head-to-Head Rivalry Selector" in body
    assert "Sync League Data" in body
    assert "/api/sync" in body


def test_empty_database_endpoints_return_clean_empty_payloads(empty_client):
    champs = empty_client.get("/api/champions")
    assert champs.status_code == 200
    champs_data = champs.get_json()
    assert champs_data["total_seasons"] == 0
    assert champs_data["reigning_champion"] is None
    assert champs_data["title_leaders"] == []
    assert champs_data["champions"] == []

    standings = empty_client.get("/api/all-time-standings")
    assert standings.status_code == 200
    standings_data = standings.get_json()
    assert standings_data["total_managers"] == 0
    assert standings_data["standings"] == []

    h2h = empty_client.get("/api/h2h")
    assert h2h.status_code == 200
    h2h_data = h2h.get_json()
    assert h2h_data["managers"] == []
    assert h2h_data["featured_rivalries"] == []
    assert h2h_data["default_matchup"] is None


def test_champions_endpoint_structure_and_ordering(client):
    response = client.get("/api/champions")
    assert response.status_code == 200
    data = response.get_json()

    assert data["league_name"] == "DATD Fantasy League"
    assert data["seasons_span"] == "2023–2025"
    assert data["total_seasons"] == 3
    assert data["latest_league_key"] == "461.l.3003"
    assert data["reigning_champion"] == data["champions"][0]
    assert data["reigning_champion"]["season"] == 2025
    assert data["reigning_champion"]["manager"] == "Travis B."
    assert data["reigning_champion"]["championship_score"] == "142.8 - 129.4"
    assert data["reigning_champion"]["runner_up"] == "Marcus V."

    seasons = [c["season"] for c in data["champions"]]
    assert seasons == [2025, 2024, 2023]

    required_keys = {
        "season",
        "manager",
        "team_name",
        "record",
        "points_for",
        "runner_up",
        "championship_score",
        "mvp",
    }
    for champ in data["champions"]:
        assert required_keys.issubset(champ.keys())

    total_leader_titles = sum(item["titles"] for item in data["title_leaders"])
    assert total_leader_titles == 3
    assert data["title_leaders"][0]["manager"] == "Travis B."
    assert data["title_leaders"][0]["titles"] == 2


def test_champions_manager_filter(client):
    response = client.get("/api/champions?manager=travis%20b.")
    assert response.status_code == 200
    data = response.get_json()
    assert len(data["champions"]) == 2
    assert all(c["manager"] == "Travis B." for c in data["champions"])

    empty_resp = client.get("/api/champions?manager=Riley%20C.")
    assert empty_resp.status_code == 200
    assert empty_resp.get_json()["champions"] == []


def test_all_time_standings_default_and_metrics(client):
    response = client.get("/api/all-time-standings")
    assert response.status_code == 200
    data = response.get_json()

    standings = data["standings"]
    assert data["total_managers"] == len(standings) == 4
    assert data["sort_by"] == "win_pct"
    assert data["order"] == "desc"

    win_pcts = [row["win_pct"] for row in standings]
    assert win_pcts == sorted(win_pcts, reverse=True)
    assert standings[0]["manager"] == "Travis B."
    assert standings[0]["championships"] == 2
    assert standings[0]["playoff_appearances"] == 3

    for row in standings:
        games = row["wins"] + row["losses"] + row["ties"]
        expected_pct = round((row["wins"] + 0.5 * row["ties"]) / games, 4)
        assert row["win_pct"] == pytest.approx(expected_pct)
        assert row["point_diff"] == pytest.approx(
            round(row["points_for"] - row["points_against"], 2)
        )
        assert row["ppg"] == pytest.approx(round(row["points_for"] / games, 2))


def test_all_time_standings_sorting_and_validation(client):
    resp_pf = client.get("/api/all-time-standings?sort_by=points_for&order=desc")
    assert resp_pf.status_code == 200
    pf_values = [r["points_for"] for r in resp_pf.get_json()["standings"]]
    assert pf_values == sorted(pf_values, reverse=True)

    resp_mgr = client.get("/api/all-time-standings?sort_by=manager&order=asc")
    assert resp_mgr.status_code == 200
    names = [r["manager"] for r in resp_mgr.get_json()["standings"]]
    assert names == sorted(names, key=str.lower)

    bad_field = client.get("/api/all-time-standings?sort_by=invalid_col")
    assert bad_field.status_code == 400
    assert "error" in bad_field.get_json()

    bad_order = client.get("/api/all-time-standings?sort_by=wins&order=sideways")
    assert bad_order.status_code == 400
    assert "error" in bad_order.get_json()


def test_h2h_default_overview(client):
    response = client.get("/api/h2h")
    assert response.status_code == 200
    data = response.get_json()

    assert len(data["managers"]) == 4
    assert len(data["featured_rivalries"]) >= 1
    default_matchup = data["default_matchup"]
    assert default_matchup["total_games"] == len(default_matchup["matchups"]) == 5
    assert (
        default_matchup["manager1_wins"]
        + default_matchup["manager2_wins"]
        + default_matchup["ties"]
        == default_matchup["total_games"]
    )


def test_h2h_pair_query_and_symmetry(client):
    resp_ab = client.get("/api/h2h?manager1=Travis%20B.&manager2=Marcus%20V.")
    resp_ba = client.get("/api/h2h?manager1=marcus%20v.&manager2=travis%20b.")
    assert resp_ab.status_code == 200
    assert resp_ba.status_code == 200

    ab = resp_ab.get_json()
    ba = resp_ba.get_json()

    assert ab["manager1"] == "Travis B."
    assert ab["manager2"] == "Marcus V."
    assert ba["manager1"] == "Marcus V."
    assert ba["manager2"] == "Travis B."

    assert ab["total_games"] == ba["total_games"] == 5
    assert ab["manager1_wins"] == ba["manager2_wins"] == 3
    assert ab["manager2_wins"] == ba["manager1_wins"] == 1
    assert ab["ties"] == ba["ties"] == 1
    assert ab["manager1_points"] == pytest.approx(ba["manager2_points"])
    assert ab["manager2_points"] == pytest.approx(ba["manager1_points"])
    assert ab["playoff_record"]["manager1_wins"] == ba["playoff_record"]["manager2_wins"] == 2
    assert ab["playoff_record"]["manager2_wins"] == ba["playoff_record"]["manager1_wins"] == 0
    assert ab["current_streak"] == ba["current_streak"] == {"manager": "Travis B.", "count": 1}
    assert ab["largest_win"] == ba["largest_win"]

    # Also supports resolving by GUID directly
    resp_guid = client.get("/api/h2h?manager1=guid_travis&manager2=guid_marcus")
    assert resp_guid.status_code == 200
    assert resp_guid.get_json()["total_games"] == 5


def test_h2h_error_handling(client):
    missing_one = client.get("/api/h2h?manager1=Travis%20B.")
    assert missing_one.status_code == 400

    same_mgr = client.get("/api/h2h?manager1=Travis%20B.&manager2=travis%20b.")
    assert same_mgr.status_code == 400

    same_guid_and_nick = client.get("/api/h2h?manager1=guid_travis&manager2=Travis%20B.")
    assert same_guid_and_nick.status_code == 400

    unknown_mgr = client.get("/api/h2h?manager1=Travis%20B.&manager2=Ghost%20Manager")
    assert unknown_mgr.status_code == 404
    assert "Unknown manager" in unknown_mgr.get_json()["error"]


def test_post_sync_end_to_end_populates_sqlite_and_dashboard_apis(tmp_path: Path):
    """POST /api/sync crawls 3 Yahoo seasons, saves to SQLite, and powers all GET APIs."""
    db_file = tmp_path / "synced.db"
    dataset = build_three_season_mock_dataset()
    flask_app = create_app(
        db_path=db_file,
        crawler_factory=_make_mock_crawler_factory(dataset),
    )
    flask_app.config["TESTING"] = True

    with flask_app.test_client() as test_client:
        # Before sync, database is empty
        assert test_client.get("/api/champions").get_json()["total_seasons"] == 0

        # Trigger POST /api/sync with the 2024 league key (which renews 2023 -> 2022)
        sync_resp = test_client.post("/api/sync", json={"league_key": "449.l.99999"})
        assert sync_resp.status_code == 200
        sync_data = sync_resp.get_json()
        assert sync_data["status"] == "ok"
        assert sync_data["league_key"] == "449.l.99999"
        assert sync_data["seasons_synced"] == 3
        assert sync_data["season_years"] == [2024, 2023, 2022]
        assert sync_data["managers_synced"] == 4
        assert sync_data["team_seasons_synced"] == 7
        assert sync_data["matchups_synced"] == 4

        # Verify /api/champions reflects all 3 crawled seasons
        champs = test_client.get("/api/champions").get_json()
        assert champs["league_name"] == "DATD Fantasy League"
        assert champs["seasons_span"] == "2022–2024"
        assert champs["total_seasons"] == 3
        assert champs["latest_league_key"] == "449.l.99999"
        assert len(champs["champions"]) == 3
        assert champs["reigning_champion"]["season"] == 2024
        assert champs["reigning_champion"]["manager"] == "Tom"
        assert champs["reigning_champion"]["team_name"] == "Gridiron Gurus"

        # Verify /api/all-time-standings aggregates across seasons (and excludes 0-season co-manager)
        standings = test_client.get("/api/all-time-standings").get_json()
        assert standings["total_managers"] == 3
        manager_names = {row["manager"] for row in standings["standings"]}
        assert manager_names == {"Tom", "Alex", "Maya"}

        # Verify /api/h2h uses real synced matchups
        h2h_overview = test_client.get("/api/h2h").get_json()
        assert set(h2h_overview["managers"]) == {"Tom", "Alex", "Maya"}
        assert h2h_overview["default_matchup"] is not None
        assert h2h_overview["default_matchup"]["total_games"] > 0

        # Re-running sync is idempotent (no duplicate seasons or matchups)
        sync_again = test_client.post("/api/sync", json={"league_key": "449.l.99999"})
        assert sync_again.status_code == 200
        standings_after = test_client.get("/api/all-time-standings").get_json()
        assert standings_after["standings"] == standings["standings"]


@pytest.mark.parametrize(
    ("exc", "expected_status"),
    [
        (YahooConfigError("Missing YAHOO_REFRESH_TOKEN"), 503),
        (YahooAuthError("Invalid refresh token"), 401),
        (YahooRateLimitError("Too many requests"), 429),
        (YahooAPIError("Upstream 500"), 502),
    ],
)
def test_post_sync_error_mapping(tmp_path: Path, exc: Exception, expected_status: int):
    class FailingCrawler:
        def crawl(self, league_key: str):
            raise exc

    flask_app = create_app(
        db_path=tmp_path / "err.db",
        crawler_factory=lambda: FailingCrawler(),  # type: ignore[return-value]
    )
    flask_app.config["TESTING"] = True

    with flask_app.test_client() as test_client:
        missing_key = test_client.post("/api/sync", json={"league_key": "   "})
        assert missing_key.status_code == 400
        assert "error" in missing_key.get_json()

        resp = test_client.post("/api/sync", json={"league_key": "449.l.99999"})
        assert resp.status_code == expected_status
        assert "error" in resp.get_json()
