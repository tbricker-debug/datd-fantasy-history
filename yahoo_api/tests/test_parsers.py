"""Unit tests for Yahoo Fantasy Sports API ?format=json payload parsers."""

from __future__ import annotations

import pytest

from yahoo_api.exceptions import YahooParseError
from yahoo_api.parsers import (
    parse_draft_results,
    parse_league_metadata,
    parse_players,
    parse_renew_league_key,
    parse_scoreboard,
    parse_standings,
)
from yahoo_api.tests.fixtures import build_three_season_mock_dataset


@pytest.mark.parametrize(
    ("raw_value", "expected"),
    [
        ("423_55555", "423.l.55555"),
        (" 414_11111 ", "414.l.11111"),
        ("423.l.55555", "423.l.55555"),
        ("", None),
        ("   ", None),
        (None, None),
        ([], None),
    ],
)
def test_parse_renew_league_key_valid(raw_value, expected) -> None:
    assert parse_renew_league_key(raw_value) == expected


def test_parse_renew_league_key_invalid_raises() -> None:
    with pytest.raises(YahooParseError):
        parse_renew_league_key("not-a-valid-key")


def test_parse_standings_extracts_metadata_teams_and_comanagers() -> None:
    dataset = build_three_season_mock_dataset()
    metadata, standings = parse_standings(
        dataset["/fantasy/v2/league/449.l.99999/standings"]
    )

    assert metadata.league_key == "449.l.99999"
    assert metadata.season == 2024
    assert metadata.renew_raw == "423_55555"
    assert metadata.prior_league_key == "423.l.55555"
    assert metadata.is_finished is True

    assert len(standings) == 3
    champ = standings[0]
    assert champ.rank == 1
    assert champ.team_name == "Gridiron Gurus"
    assert champ.manager_guid == "GUID_TOM_001"
    assert champ.manager_guids == ["GUID_TOM_001", "GUID_SAM_099"]
    assert champ.wins == 2
    assert champ.losses == 0
    assert champ.points_for == pytest.approx(265.40)
    assert champ.points_against == pytest.approx(210.10)
    assert champ.team_logo_url == "https://s.yimg.com/logo.png"


def test_parse_scoreboard_extracts_matchups_playoffs_and_ties() -> None:
    dataset = build_three_season_mock_dataset()

    _, w1_matchups = parse_scoreboard(
        dataset["/fantasy/v2/league/449.l.99999/scoreboard;week=1"]
    )
    assert len(w1_matchups) == 1
    m1 = w1_matchups[0]
    assert m1.week == 1
    assert m1.is_playoffs is False
    assert m1.is_tied is False
    assert m1.winner_team_key == "449.l.99999.t.1"
    assert m1.winner_manager_guid == "GUID_TOM_001"
    assert m1.teams[0].points == pytest.approx(132.10)
    assert m1.teams[0].projected_points == pytest.approx(120.00)
    assert m1.teams[1].manager_guid == "GUID_ALEX_002"

    _, w2_matchups = parse_scoreboard(
        dataset["/fantasy/v2/league/449.l.99999/scoreboard;week=2"]
    )
    assert w2_matchups[0].is_playoffs is True

    _, tied_matchups = parse_scoreboard(
        dataset["/fantasy/v2/league/414.l.11111/scoreboard;week=1"]
    )
    assert tied_matchups[0].is_tied is True
    assert tied_matchups[0].winner_team_key is None
    assert tied_matchups[0].winner_manager_guid is None


def test_parse_draft_results_handles_auction_and_snake_picks() -> None:
    dataset = build_three_season_mock_dataset()

    _, picks_2024 = parse_draft_results(
        dataset["/fantasy/v2/league/449.l.99999/draftresults"]
    )
    assert len(picks_2024) == 3
    assert picks_2024[0].pick == 1
    assert picks_2024[0].round == 1
    assert picks_2024[0].cost == 65
    assert picks_2024[0].player_key == "449.p.30972"

    _, picks_2023 = parse_draft_results(
        dataset["/fantasy/v2/league/423.l.55555/draftresults"]
    )
    assert len(picks_2023) == 2
    assert picks_2023[0].cost is None


def test_parse_players_maps_player_keys() -> None:
    dataset = build_three_season_mock_dataset()
    players = parse_players(
        dataset[
            "/fantasy/v2/league/449.l.99999/players;player_keys=449.p.30972,449.p.32671,449.p.33389"
        ]
    )
    assert players["449.p.30972"] == {
        "player_name": "Christian McCaffrey",
        "player_position": "RB",
        "editorial_team_abbr": "SF",
    }


def test_parse_league_metadata_invalid_payload_raises() -> None:
    with pytest.raises(YahooParseError):
        parse_league_metadata({"unexpected": True})
