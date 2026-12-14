"""Automated pytest suite for the Flask web server and REST API endpoints."""

from __future__ import annotations

import pytest

from app import create_app


@pytest.fixture()
def client():
    """Return a Flask test client configured for testing."""
    app = create_app()
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def test_index_serves_dashboard_html(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.content_type
    body = response.get_data(as_text=True)
    assert "Championship Trophy Room" in body
    assert "All-Time Leaderboard" in body
    assert "Head-to-Head Rivalry Selector" in body


def test_champions_endpoint_structure_and_ordering(client):
    response = client.get("/api/champions")
    assert response.status_code == 200
    data = response.get_json()

    assert data["league_name"]
    assert data["total_seasons"] == len(data["champions"])
    assert data["total_seasons"] >= 5
    assert data["reigning_champion"] == data["champions"][0]

    seasons = [c["season"] for c in data["champions"]]
    assert seasons == sorted(seasons, reverse=True)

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

    # Title leader counts should equal the actual championship rows
    total_leader_titles = sum(item["titles"] for item in data["title_leaders"])
    assert total_leader_titles == data["total_seasons"]


def test_champions_manager_filter(client):
    response = client.get("/api/champions?manager=travis%20b.")
    assert response.status_code == 200
    data = response.get_json()
    assert len(data["champions"]) == 3
    assert all(c["manager"] == "Travis B." for c in data["champions"])

    empty_resp = client.get("/api/champions?manager=Riley%20C.")
    assert empty_resp.status_code == 200
    assert empty_resp.get_json()["champions"] == []


def test_all_time_standings_default_and_metrics(client):
    response = client.get("/api/all-time-standings")
    assert response.status_code == 200
    data = response.get_json()

    standings = data["standings"]
    assert data["total_managers"] == len(standings)
    assert data["total_managers"] == 10
    assert data["sort_by"] == "win_pct"
    assert data["order"] == "desc"

    win_pcts = [row["win_pct"] for row in standings]
    assert win_pcts == sorted(win_pcts, reverse=True)

    for row in standings:
        games = row["wins"] + row["losses"] + row["ties"]
        expected_pct = round((row["wins"] + 0.5 * row["ties"]) / games, 4)
        assert row["win_pct"] == pytest.approx(expected_pct)
        assert row["point_diff"] == pytest.approx(
            round(row["points_for"] - row["points_against"], 1)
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

    assert len(data["managers"]) == 10
    assert len(data["featured_rivalries"]) >= 3
    default_matchup = data["default_matchup"]
    assert default_matchup["total_games"] == len(default_matchup["matchups"])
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

    assert ab["total_games"] == ba["total_games"] > 0
    assert ab["manager1_wins"] == ba["manager2_wins"]
    assert ab["manager2_wins"] == ba["manager1_wins"]
    assert ab["ties"] == ba["ties"]
    assert ab["manager1_points"] == pytest.approx(ba["manager2_points"])
    assert ab["manager2_points"] == pytest.approx(ba["manager1_points"])
    assert ab["playoff_record"]["manager1_wins"] == ba["playoff_record"]["manager2_wins"]
    assert ab["playoff_record"]["manager2_wins"] == ba["playoff_record"]["manager1_wins"]
    assert ab["current_streak"] == ba["current_streak"]
    assert ab["largest_win"] == ba["largest_win"]


def test_h2h_error_handling(client):
    missing_one = client.get("/api/h2h?manager1=Travis%20B.")
    assert missing_one.status_code == 400

    same_mgr = client.get("/api/h2h?manager1=Travis%20B.&manager2=travis%20b.")
    assert same_mgr.status_code == 400

    unknown_mgr = client.get("/api/h2h?manager1=Travis%20B.&manager2=Ghost%20Manager")
    assert unknown_mgr.status_code == 404
    assert "Unknown manager" in unknown_mgr.get_json()["error"]
