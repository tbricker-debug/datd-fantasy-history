"""SQLite connection management and schema initialization for fantasy football history."""

from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3
from typing import Iterator

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "fantasy_history.db"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS managers (
    guid TEXT PRIMARY KEY,
    nickname TEXT NOT NULL,
    email TEXT,
    image_url TEXT
);

CREATE TABLE IF NOT EXISTS seasons (
    year INTEGER PRIMARY KEY,
    league_key TEXT UNIQUE,
    name TEXT,
    num_teams INTEGER,
    is_finished INTEGER NOT NULL DEFAULT 1 CHECK (is_finished IN (0, 1))
);

CREATE TABLE IF NOT EXISTS team_seasons (
    season_year INTEGER NOT NULL,
    manager_guid TEXT NOT NULL,
    team_key TEXT,
    team_name TEXT,
    rank INTEGER CHECK (rank IS NULL OR rank >= 1),
    wins INTEGER NOT NULL DEFAULT 0 CHECK (wins >= 0),
    losses INTEGER NOT NULL DEFAULT 0 CHECK (losses >= 0),
    ties INTEGER NOT NULL DEFAULT 0 CHECK (ties >= 0),
    points_for REAL NOT NULL DEFAULT 0.0,
    points_against REAL NOT NULL DEFAULT 0.0,
    is_champion INTEGER NOT NULL DEFAULT 0 CHECK (is_champion IN (0, 1)),
    PRIMARY KEY (season_year, manager_guid),
    FOREIGN KEY (season_year) REFERENCES seasons(year) ON DELETE CASCADE,
    FOREIGN KEY (manager_guid) REFERENCES managers(guid) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS matchups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    season_year INTEGER NOT NULL,
    week INTEGER NOT NULL CHECK (week >= 1),
    manager1_guid TEXT NOT NULL,
    manager2_guid TEXT NOT NULL,
    manager1_points REAL NOT NULL,
    manager2_points REAL NOT NULL,
    winner_guid TEXT,
    is_tie INTEGER NOT NULL DEFAULT 0 CHECK (is_tie IN (0, 1)),
    is_playoffs INTEGER NOT NULL DEFAULT 0 CHECK (is_playoffs IN (0, 1)),
    is_consolation INTEGER NOT NULL DEFAULT 0 CHECK (is_consolation IN (0, 1)),
    CHECK (manager1_guid != manager2_guid),
    UNIQUE (season_year, week, manager1_guid, manager2_guid),
    FOREIGN KEY (season_year) REFERENCES seasons(year) ON DELETE CASCADE,
    FOREIGN KEY (manager1_guid) REFERENCES managers(guid) ON DELETE CASCADE,
    FOREIGN KEY (manager2_guid) REFERENCES managers(guid) ON DELETE CASCADE,
    FOREIGN KEY (winner_guid) REFERENCES managers(guid) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_team_seasons_manager
    ON team_seasons(manager_guid);

CREATE INDEX IF NOT EXISTS idx_team_seasons_champion
    ON team_seasons(is_champion);

CREATE INDEX IF NOT EXISTS idx_matchups_season_week
    ON matchups(season_year, week);

CREATE INDEX IF NOT EXISTS idx_matchups_pair
    ON matchups(manager1_guid, manager2_guid);

CREATE INDEX IF NOT EXISTS idx_matchups_manager2
    ON matchups(manager2_guid);
"""


def resolve_db_path(db_path: str | Path | None = None) -> str:
    """Resolve the SQLite database path from argument, env var, or default."""
    if db_path is not None:
        return str(db_path)
    env_path = os.environ.get("FANTASY_DB_PATH")
    if env_path:
        return env_path
    return str(DEFAULT_DB_PATH)


def get_connection(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with row factory and foreign keys enabled."""
    target = resolve_db_path(db_path)
    if target != ":memory:":
        Path(target).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """Create all tables and indexes if they do not already exist."""
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.executescript(SCHEMA_SQL)
    conn.commit()


@contextmanager
def database_session(
    db_path: str | Path | None = None,
    *,
    initialize: bool = False,
) -> Iterator[sqlite3.Connection]:
    """Context manager yielding a configured SQLite connection."""
    conn = get_connection(db_path)
    try:
        if initialize:
            init_db(conn)
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
