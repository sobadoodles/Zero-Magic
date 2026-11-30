"""A throwaway database must be selected BEFORE any application import.

Replace the old tests/conftest.py (which only cleared in-memory dictionaries).
Never run tests using the real workspace database.
"""
import os
import sys
import tempfile
from pathlib import Path

if 'app.storage' in sys.modules:
    raise RuntimeError('Application imported before test database selection. Restart pytest.')
_TEST_DIR=tempfile.TemporaryDirectory(prefix='zero-magic-pytest-')
os.environ['ZERO_MAGIC_DB']=str(Path(_TEST_DIR.name)/'workspace.sqlite3')

os.environ["ALLOWED_HOSTS"]="localhost,127.0.0.1,testserver"


import pytest

# Entity JSON tables that mirror into module-level in-memory dicts on app.storage.
_IN_MEMORY = ("cards", "people", "comments", "proposals", "prds", "projects",
              "doc_files", "doc_chunks")


@pytest.fixture(autouse=True)
def _clean_workspace_autouse():
    """Give every test a clean workspace, regardless of ordering or a failing teardown.

    The suite shares one throwaway DB across the whole session, and per-module fixtures
    each clear their own hand-written list of tables. That broke the moment WIP added
    FK children (alerts, comment_reads, card_events) the lists never learned about: a
    teardown would DELETE FROM users with a child row still present -> FOREIGN KEY error
    -> every later test errored at setup. Clearing ALL tables (discovered dynamically, so
    new tables are covered automatically) with FK enforcement off, in-memory dicts, and
    counters — before *and* after each test — makes the suite order-independent and
    leak-proof by construction. Replaces the per-module cleanups (which remain, harmlessly).
    """
    from app import storage

    def _clear():
        with storage.lock, storage.connection() as db:
            db.execute("PRAGMA foreign_keys=OFF")
            for table in [row[0] for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]:
                db.execute(f'DELETE FROM "{table}"')
            db.execute("PRAGMA foreign_keys=ON")
        for name in _IN_MEMORY:
            getattr(storage, name, {}).clear()
        for counter in ("card_ids", "comment_ids", "person_ids"):
            if hasattr(storage, counter):
                setattr(storage, counter, storage.Counter(1))

    _clear()
    yield
    _clear()
