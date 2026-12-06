"""SQLite-backed persistence for user preferences (card #45).

Preferences live in the `preferences` table on disk, not in process memory,
so a server restart does not lose them. Every read goes straight to the
database and every write is committed before the response is returned.

The database file defaults to `data/zero_magic.sqlite3` at the repository
root and can be overridden with the ZERO_MAGIC_DB environment variable,
matching the storage conventions used elsewhere in this project.
"""
import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from fastapi import APIRouter, Request

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = Path(os.environ.get("ZERO_MAGIC_DB", str(ROOT / "data" / "zero_magic.sqlite3")))


class PreferenceStore:
    """Loads and saves the preferences document in SQLite.

    The store is intentionally stateless: it keeps no in-process copy of
    the data, so what a client reads is always what the database holds.
    """

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH):
        self.db_path = Path(db_path)

    @contextmanager
    def _connection(self):
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path, timeout=15)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS preferences (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    data TEXT NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            yield conn
            conn.commit()
        finally:
            conn.close()

    def load(self) -> dict:
        """Return the saved preferences, or {} when nothing was saved yet."""
        with self._connection() as conn:
            row = conn.execute("SELECT data FROM preferences WHERE id = 1").fetchone()
        return json.loads(row[0]) if row else {}

    def save(self, preferences: dict) -> dict:
        """Replace the stored preferences document and return it."""
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO preferences (id, data, updated_at) VALUES (1, ?, ?)
                ON CONFLICT(id) DO UPDATE
                    SET data = excluded.data, updated_at = excluded.updated_at
                """,
                (json.dumps(preferences), time.time()),
            )
        return preferences


router = APIRouter(prefix="/api/v1", tags=["preferences"])


@router.get("/preferences")
def get_preferences(request: Request) -> dict:
    """Read the persisted preferences document."""
    return request.app.state.preferences.load()


@router.put("/preferences")
def put_preferences(preferences: dict, request: Request) -> dict:
    """Replace the persisted preferences document.

    A non-object JSON body (list, string, number) fails validation with 422.
    """
    return request.app.state.preferences.save(preferences)
