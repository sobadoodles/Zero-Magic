"""SQLite-backed storage for user preferences (Card #45).

Preferences live in a file-based SQLite database so they survive
server restarts. The store connects lazily: merely importing or
building the app does not touch the filesystem; the database file
and its schema are created on first use.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

ENV_DB_PATH = "PREFS_DB_PATH"
DEFAULT_DB_PATH = "preferences.db"

# Sentinel distinguishing "key not present" from a stored value of None.
MISSING = object()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS preferences (
    key        TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
"""


def resolve_db_path(explicit: str | Path | None = None) -> str:
    """Choose the database file: explicit argument > env var > default."""
    if explicit is not None:
        return str(explicit)
    return os.environ.get(ENV_DB_PATH, DEFAULT_DB_PATH)


class PreferenceStore:
    """Small repository over the ``preferences`` table."""

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(_SCHEMA)
            conn.commit()
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def get_all(self) -> dict[str, Any]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT key, value_json FROM preferences ORDER BY key"
            ).fetchall()
        return {key: json.loads(value_json) for key, value_json in rows}

    def get(self, key: str) -> Any:
        """Return the stored value, or ``MISSING`` if the key is absent."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value_json FROM preferences WHERE key = ?", (key,)
            ).fetchone()
        if row is None:
            return MISSING
        return json.loads(row[0])

    def set(self, key: str, value: Any) -> None:
        """Insert or overwrite a preference."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO preferences (key, value_json)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE
                SET value_json = excluded.value_json,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (key, json.dumps(value)),
            )

    def delete(self, key: str) -> bool:
        """Delete a preference; True if a row was removed."""
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM preferences WHERE key = ?", (key,)
            )
            return cur.rowcount > 0
