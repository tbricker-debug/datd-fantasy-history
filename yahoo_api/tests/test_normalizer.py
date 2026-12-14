"""Unit tests for GUID-based manager normalization across seasons."""

from __future__ import annotations

from yahoo_api.models import RawManagerInfo, TeamStanding
from yahoo_api.normalizer import ManagerRegistry, normalize_guid


def test_manager_normalized_by_guid_across_changing_team_names() -> None:
    registry = ManagerRegistry()

    standings_2024 = [
        TeamStanding(
            league_key="449.l.99999",
            season=2024,
            team_key="449.l.99999.t.1",
            team_id="1",
            team_name="Gridiron Gurus",
            manager_guid="GUID_TOM_001",
            managers=[
                RawManagerInfo(
                    guid="GUID_TOM_001",
                    nickname="Tom",
                    image_url="https://img/2024.jpg",
                    is_commissioner=True,
                )
            ],
        )
    ]
    standings_2023 = [
        TeamStanding(
            league_key="423.l.55555",
            season=2023,
            team_key="423.l.55555.t.2",
            team_id="2",
            team_name="Brady's Bunch",
            manager_guid="GUID_TOM_001",
            managers=[
                RawManagerInfo(
                    guid="GUID_TOM_001",
                    nickname="Tommy",
                    image_url="https://img/2023.jpg",
                )
            ],
        )
    ]
    standings_2022 = [
        TeamStanding(
            league_key="414.l.11111",
            season=2022,
            team_key="414.l.11111.t.1",
            team_id="1",
            team_name="Sunday Slayers",
            manager_guid="GUID_TOM_001",
            managers=[RawManagerInfo(guid="GUID_TOM_001", nickname="Tom")],
        )
    ]

    # Register out of chronological order to ensure canonical_name still reflects newest season.
    registry.normalize_standings(standings_2023)
    registry.normalize_standings(standings_2024)
    registry.normalize_standings(standings_2022)

    assert list(registry.profiles.keys()) == ["GUID_TOM_001"]
    profile = registry.get_profile("GUID_TOM_001")
    assert profile is not None
    assert profile.canonical_name == "Tom"
    assert profile.image_url == "https://img/2024.jpg"
    assert set(profile.nicknames) == {"Tom", "Tommy"}
    assert profile.team_names == [
        "Gridiron Gurus",
        "Brady's Bunch",
        "Sunday Slayers",
    ]
    assert profile.seasons == [2024, 2023, 2022]


def test_comanager_preserved_without_overriding_primary_guid() -> None:
    registry = ManagerRegistry()
    primary, all_guids = registry.register_team(
        season=2024,
        league_key="449.l.99999",
        team_key="449.l.99999.t.1",
        team_id="1",
        team_name="Co-Op Crushers",
        managers=[
            RawManagerInfo(guid="GUID_COMGR", nickname="CoMgr", is_comanager=True),
            RawManagerInfo(guid="GUID_PRIMARY", nickname="Primary", is_comanager=False),
        ],
    )
    assert primary == "GUID_PRIMARY"
    assert set(all_guids) == {"GUID_PRIMARY", "GUID_COMGR"}
    assert set(registry.profiles.keys()) == {"GUID_PRIMARY", "GUID_COMGR"}


def test_missing_or_hidden_guid_gets_unique_synthetic_guid() -> None:
    g1, s1 = normalize_guid("--hidden--", fallback_team_key="414.l.11111.t.5")
    g2, s2 = normalize_guid("", fallback_team_key="414.l.11111.t.6")
    assert s1 is True and s2 is True
    assert g1 != g2
    assert g1 == "missing-guid:414.l.11111.t.5"
    assert g2 == "missing-guid:414.l.11111.t.6"
