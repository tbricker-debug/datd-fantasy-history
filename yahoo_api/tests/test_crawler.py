"""End-to-end unit tests for LeagueHistoryCrawler with mocked Yahoo JSON responses."""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from yahoo_api.auth import HTTPResponse, YAHOO_TOKEN_URL, YahooOAuthClient
from yahoo_api.client import YahooFantasyClient
from yahoo_api.crawler import LeagueHistoryCrawler
from yahoo_api.tests.fixtures import (
    build_three_season_mock_dataset,
    make_draft_results_payload,
    make_league_meta,
    make_scoreboard_payload,
    make_standings_payload,
)


def _build_mock_transport(
    routes: dict[str, dict],
    recorded_urls: list[str] | None = None,
):
    def transport(method, url, headers, body, timeout):
        if recorded_urls is not None:
            recorded_urls.append(url)
        if url == YAHOO_TOKEN_URL:
            assert method == "POST"
            return HTTPResponse(
                status=200,
                body=json.dumps(
                    {"access_token": "mock-bearer-token", "expires_in": 3600}
                ).encode("utf-8"),
                headers={"content-type": "application/json"},
            )

        assert method == "GET"
        assert headers["Authorization"] == "Bearer mock-bearer-token"
        parsed = urlsplit(url)
        assert parse_qs(parsed.query).get("format") == ["json"]

        payload = routes.get(parsed.path)
        if payload is None:
            return HTTPResponse(
                status=404,
                body=f"Unmocked path: {parsed.path}".encode("utf-8"),
                headers={},
            )
        return HTTPResponse(
            status=200,
            body=json.dumps(payload).encode("utf-8"),
            headers={"content-type": "application/json"},
        )

    return transport


def test_crawler_walks_backward_through_renew_and_normalizes_managers() -> None:
    dataset = build_three_season_mock_dataset()
    recorded_urls: list[str] = []
    transport = _build_mock_transport(dataset, recorded_urls=recorded_urls)

    oauth = YahooOAuthClient(
        "test-client-id",
        "test-client-secret",
        "test-refresh-token",
        transport=transport,
    )
    client = YahooFantasyClient(oauth, transport=transport)
    crawler = LeagueHistoryCrawler(client)

    history = crawler.crawl("449.l.99999")

    # Walked backward from 2024 -> 2023 -> 2022 and stopped when renew was empty.
    assert history.league_keys == ["449.l.99999", "423.l.55555", "414.l.11111"]
    assert [s.metadata.season for s in history.seasons] == [2024, 2023, 2022]

    # Verify standings, matchups, and draft picks downloaded for all 3 seasons.
    s2024, s2023, s2022 = history.seasons
    assert len(s2024.standings) == 3
    assert len(s2024.matchups) == 2
    assert len(s2024.draft_picks) == 3

    assert len(s2023.standings) == 2
    assert len(s2023.matchups) == 1
    assert len(s2023.draft_picks) == 2

    assert len(s2022.standings) == 2
    assert len(s2022.matchups) == 1
    assert len(s2022.draft_picks) == 2

    # Permanent GUID normalization: Tom and Alex kept linked across 3 different team names.
    tom = history.managers["GUID_TOM_001"]
    assert tom.canonical_name == "Tom"
    assert tom.team_names == ["Gridiron Gurus", "Brady's Bunch", "Sunday Slayers"]
    assert tom.seasons == [2024, 2023, 2022]
    assert set(tom.nicknames) == {"Tom", "Tommy"}

    alex = history.managers["GUID_ALEX_002"]
    assert alex.team_names == ["Touchdown Titans", "Redzone Raiders", "Hail Marys"]
    assert alex.seasons == [2024, 2023, 2022]

    # Draft picks across all seasons are linked back to the permanent manager GUID.
    assert s2024.draft_picks[0].manager_guid == "GUID_TOM_001"
    assert s2024.draft_picks[0].team_name == "Gridiron Gurus"
    assert s2024.draft_picks[0].cost == 65
    assert s2023.draft_picks[1].manager_guid == "GUID_TOM_001"
    assert s2023.draft_picks[1].team_name == "Brady's Bunch"
    assert s2022.draft_picks[0].manager_guid == "GUID_TOM_001"
    assert s2022.draft_picks[0].team_name == "Sunday Slayers"

    # Matchup winners are also linked to permanent manager GUIDs.
    assert s2024.matchups[0].winner_manager_guid == "GUID_TOM_001"
    assert s2023.matchups[0].winner_manager_guid == "GUID_ALEX_002"
    assert s2022.matchups[0].is_tied is True
    assert s2022.matchups[0].winner_manager_guid is None

    # Entire crawl result cleanly serializes to JSON.
    serialized = json.dumps(history.to_dict())
    decoded = json.loads(serialized)
    assert decoded["league_keys"] == ["449.l.99999", "423.l.55555", "414.l.11111"]
    assert decoded["managers"]["GUID_TOM_001"]["team_names"] == [
        "Gridiron Gurus",
        "Brady's Bunch",
        "Sunday Slayers",
    ]


def test_crawler_enriches_draft_players_when_enabled() -> None:
    dataset = build_three_season_mock_dataset()
    transport = _build_mock_transport(dataset)
    oauth = YahooOAuthClient("id", "secret", "refresh", transport=transport)
    client = YahooFantasyClient(oauth, transport=transport)

    crawler = LeagueHistoryCrawler(client, enrich_players=True, max_seasons=1)
    history = crawler.crawl("449.l.99999")

    assert len(history.seasons) == 1
    picks = history.seasons[0].draft_picks
    assert picks[0].player_name == "Christian McCaffrey"
    assert picks[0].player_position == "RB"
    assert picks[0].editorial_team_abbr == "SF"
    assert picks[1].player_name == "CeeDee Lamb"


def test_crawler_handles_in_progress_season_and_stops_at_current_week() -> None:
    mgr = {"manager_id": "1", "nickname": "Tom", "guid": "GUID_TOM_001"}
    meta = make_league_meta(
        league_key="461.l.77777",
        league_id="77777",
        name="Active Season",
        season="2025",
        renew="",
        num_teams=1,
        start_week="1",
        end_week="17",
        current_week=1,
        is_finished=0,
    )
    routes = {
        "/fantasy/v2/league/461.l.77777/standings": make_standings_payload(
            meta,
            [
                {
                    "team_key": "461.l.77777.t.1",
                    "team_id": "1",
                    "name": "Active Squad",
                    "managers": [mgr],
                    "rank": 1,
                    "wins": 1,
                    "losses": 0,
                    "points_for": "120.0",
                    "points_against": "100.0",
                }
            ],
        ),
        "/fantasy/v2/league/461.l.77777/scoreboard;week=1": make_scoreboard_payload(
            meta, week=1, matchups_spec=[]
        ),
        "/fantasy/v2/league/461.l.77777/draftresults": make_draft_results_payload(
            meta, []
        ),
    }
    recorded: list[str] = []
    transport = _build_mock_transport(routes, recorded_urls=recorded)
    oauth = YahooOAuthClient("id", "secret", "refresh", transport=transport)
    crawler = LeagueHistoryCrawler(YahooFantasyClient(oauth, transport=transport))

    history = crawler.crawl("461.l.77777")
    assert len(history.seasons) == 1
    assert any("scoreboard;week=1" in u for u in recorded)
    assert not any("scoreboard;week=2" in u for u in recorded)


def test_crawler_guards_against_renew_cycle() -> None:
    mgr = {"manager_id": "1", "nickname": "Tom", "guid": "GUID_TOM_001"}
    meta_a = make_league_meta(
        league_key="449.l.100",
        league_id="100",
        name="Season A",
        season="2024",
        renew="423_200",
        num_teams=1,
        start_week="1",
        end_week="1",
        current_week=1,
        is_finished=1,
    )
    meta_b = make_league_meta(
        league_key="423.l.200",
        league_id="200",
        name="Season B",
        season="2023",
        renew="449_100",  # Cycle back to Season A!
        num_teams=1,
        start_week="1",
        end_week="1",
        current_week=1,
        is_finished=1,
    )
    routes = {
        "/fantasy/v2/league/449.l.100/standings": make_standings_payload(
            meta_a,
            [
                {
                    "team_key": "449.l.100.t.1",
                    "team_id": "1",
                    "name": "Team A",
                    "managers": [mgr],
                    "rank": 1,
                    "wins": 1,
                    "losses": 0,
                    "points_for": "100",
                    "points_against": "90",
                }
            ],
        ),
        "/fantasy/v2/league/449.l.100/scoreboard;week=1": make_scoreboard_payload(
            meta_a, week=1, matchups_spec=[]
        ),
        "/fantasy/v2/league/449.l.100/draftresults": make_draft_results_payload(
            meta_a, []
        ),
        "/fantasy/v2/league/423.l.200/standings": make_standings_payload(
            meta_b,
            [
                {
                    "team_key": "423.l.200.t.1",
                    "team_id": "1",
                    "name": "Team B",
                    "managers": [mgr],
                    "rank": 1,
                    "wins": 1,
                    "losses": 0,
                    "points_for": "100",
                    "points_against": "90",
                }
            ],
        ),
        "/fantasy/v2/league/423.l.200/scoreboard;week=1": make_scoreboard_payload(
            meta_b, week=1, matchups_spec=[]
        ),
        "/fantasy/v2/league/423.l.200/draftresults": make_draft_results_payload(
            meta_b, []
        ),
    }
    transport = _build_mock_transport(routes)
    oauth = YahooOAuthClient("id", "secret", "refresh", transport=transport)
    crawler = LeagueHistoryCrawler(YahooFantasyClient(oauth, transport=transport))

    history = crawler.crawl("449.l.100")
    assert history.league_keys == ["449.l.100", "423.l.200"]


def test_crawler_rejects_empty_league_key() -> None:
    oauth = YahooOAuthClient("id", "secret", "refresh")
    crawler = LeagueHistoryCrawler(YahooFantasyClient(oauth))
    with pytest.raises(ValueError):
        crawler.crawl("   ")
