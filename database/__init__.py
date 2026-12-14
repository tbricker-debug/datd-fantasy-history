"""SQLite storage and all-time league statistics for DATD Fantasy History."""

from database.connection import (
    DEFAULT_DB_PATH,
    SCHEMA_SQL,
    database_session,
    get_connection,
    init_db,
    resolve_db_path,
)
from database.repository import (
    get_manager,
    get_manager_seasons,
    get_season_standings,
    list_managers,
    list_seasons,
    save_league_history,
    upsert_manager,
    upsert_matchup,
    upsert_season,
    upsert_team_season,
)
from database.stats import (
    get_all_time_standings,
    get_championship_totals,
    get_champions_history,
    get_head_to_head,
    get_manager_enrichment,
    get_top_rivalries,
)

__all__ = [
    "DEFAULT_DB_PATH",
    "SCHEMA_SQL",
    "database_session",
    "get_all_time_standings",
    "get_championship_totals",
    "get_champions_history",
    "get_connection",
    "get_head_to_head",
    "get_manager",
    "get_manager_enrichment",
    "get_manager_seasons",
    "get_season_standings",
    "get_top_rivalries",
    "init_db",
    "list_managers",
    "list_seasons",
    "resolve_db_path",
    "save_league_history",
    "upsert_manager",
    "upsert_matchup",
    "upsert_season",
    "upsert_team_season",
]
