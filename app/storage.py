"""Transactional SQLite snapshots for this small, single-worker workspace.

Every mutating route and approval is one transaction. In-process snapshots keep
compatibility with the existing card rules; SQLite is the durable source on boot.
Do not run multiple Uvicorn workers against this snapshot implementation.
"""
import json
import os
import sqlite3
from contextlib import contextmanager
from copy import deepcopy
from functools import wraps
from pathlib import Path
from threading import RLock, local

from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("ZERO_MAGIC_DB", str(ROOT / "data" / "zero_magic.sqlite3")))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
lock = RLock()
_local = local()


class ClosingConnection(sqlite3.Connection):
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


def connection():
    conn = sqlite3.connect(DB_PATH, timeout=15, factory=ClosingConnection)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


with connection() as db:
    db.executescript('''
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS cards (id INTEGER PRIMARY KEY, data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS people (id INTEGER PRIMARY KEY, data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS comments (id INTEGER PRIMARY KEY, data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS proposals (id TEXT PRIMARY KEY, data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS doc_files (id TEXT PRIMARY KEY, data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS doc_chunks (id TEXT PRIMARY KEY, data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS doc_vectors (chunk_id TEXT PRIMARY KEY, data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS prds (id TEXT PRIMARY KEY, data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS prd_revisions (prd_id TEXT NOT NULL, revision INTEGER NOT NULL, data TEXT NOT NULL, PRIMARY KEY(prd_id,revision));
    CREATE TABLE IF NOT EXISTS prd_generation_requests (id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, started_at REAL NOT NULL, active INTEGER NOT NULL);
    CREATE INDEX IF NOT EXISTS prd_requests_user ON prd_generation_requests(user_id,started_at);
    CREATE TABLE IF NOT EXISTS model_calls (user_id INTEGER NOT NULL, route TEXT NOT NULL, started_at REAL NOT NULL);
    CREATE INDEX IF NOT EXISTS model_calls_user ON model_calls(user_id,started_at);
    CREATE TABLE IF NOT EXISTS counters (name TEXT PRIMARY KEY, value INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS users (
      id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE,
      password_hash TEXT NOT NULL, person_id INTEGER NOT NULL UNIQUE REFERENCES people(id),
      is_admin INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS sessions (
      token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS invitations (
      token_hash TEXT PRIMARY KEY, person_id INTEGER NOT NULL REFERENCES people(id),
      expires REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS api_tokens (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      token_hash TEXT NOT NULL UNIQUE,
      owner_id INTEGER NOT NULL REFERENCES users(id),
      label TEXT NOT NULL,
      created_at REAL NOT NULL,
      expires_at REAL NOT NULL,
      revoked_at REAL,
      last_used_at REAL);
    CREATE INDEX IF NOT EXISTS api_tokens_owner ON api_tokens(owner_id, revoked_at, expires_at);
    CREATE TABLE IF NOT EXISTS login_attempts (scope TEXT NOT NULL, attempted_at REAL NOT NULL);
    CREATE INDEX IF NOT EXISTS attempts_scope ON login_attempts(scope, attempted_at);
    CREATE TABLE IF NOT EXISTS team_boards (
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
      description TEXT NOT NULL DEFAULT '',
      owner_user_id INTEGER NOT NULL REFERENCES users(id),
      join_code_hash TEXT NOT NULL UNIQUE, join_code_rotated_at REAL NOT NULL, created_at REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS board_members (
      board_id INTEGER NOT NULL REFERENCES team_boards(id), user_id INTEGER NOT NULL REFERENCES users(id),
      role TEXT NOT NULL, status TEXT NOT NULL, requested_at REAL NOT NULL, decided_at REAL,
      PRIMARY KEY(board_id, user_id));
    -- Scoped skill overrides. The global profile stays on people (skills /
    -- responsibility); a row here replaces those two fields for one team board
    -- or one project only. Overrides are never copied into the global profile.
    CREATE TABLE IF NOT EXISTS member_profiles (
      scope TEXT NOT NULL, scope_id TEXT NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id),
      skills TEXT NOT NULL, responsibility TEXT NOT NULL,
      updated_by INTEGER NOT NULL REFERENCES users(id), updated_at REAL NOT NULL,
      PRIMARY KEY(scope, scope_id, user_id));
    CREATE TABLE IF NOT EXISTS audit_log (
      id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, actor_user_id INTEGER,
      action TEXT NOT NULL, board_id INTEGER, subject TEXT);
    CREATE TABLE IF NOT EXISTS alerts (
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
      kind TEXT NOT NULL, text TEXT NOT NULL, card_ids TEXT NOT NULL DEFAULT '[]',
      created_at REAL NOT NULL, read_at REAL);
    CREATE INDEX IF NOT EXISTS alerts_user_unread ON alerts(user_id, read_at);
    -- Reusable squads (Week 7): a named group of directory accounts that can be
    -- invited to any board as a checked snapshot. Membership is a plain list;
    -- inviting a team copies the checked people, never a live sync.
    CREATE TABLE IF NOT EXISTS teams (
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
      description TEXT NOT NULL DEFAULT '',
      owner_user_id INTEGER NOT NULL REFERENCES users(id), created_at REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS team_members (
      team_id INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
      user_id INTEGER NOT NULL REFERENCES users(id), PRIMARY KEY(team_id, user_id));
    -- Personal board invitations. Pending until the invited account accepts or
    -- declines in the notification bell; accepting inserts an active membership.
    CREATE TABLE IF NOT EXISTS board_invites (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      board_id INTEGER NOT NULL REFERENCES team_boards(id), invited_user_id INTEGER NOT NULL REFERENCES users(id),
      invited_by INTEGER NOT NULL REFERENCES users(id), team_id INTEGER REFERENCES teams(id),
      status TEXT NOT NULL DEFAULT 'pending', created_at REAL NOT NULL, decided_at REAL);
    CREATE INDEX IF NOT EXISTS board_invites_user ON board_invites(invited_user_id, status);
    CREATE TABLE IF NOT EXISTS comment_reads (
      user_id INTEGER NOT NULL REFERENCES users(id), card_id INTEGER NOT NULL,
      read_at REAL NOT NULL, PRIMARY KEY(user_id, card_id));
    CREATE TABLE IF NOT EXISTS card_events (
      id INTEGER PRIMARY KEY AUTOINCREMENT, board_id INTEGER, card_id INTEGER NOT NULL,
      project_id TEXT, kind TEXT NOT NULL, actor_user_id INTEGER REFERENCES users(id),
      actor_name TEXT NOT NULL, text TEXT NOT NULL, created_at REAL NOT NULL);
    CREATE INDEX IF NOT EXISTS card_events_project ON card_events(project_id, created_at);
    CREATE INDEX IF NOT EXISTS card_events_card ON card_events(card_id, created_at);
    -- Personal triage (docs/specs/team-system.md): a private priority and one
    -- focus pin per (user, board). This is never card data: other people see
    -- the card, never its owner's ranking.
    CREATE TABLE IF NOT EXISTS card_user_state (
      user_id INTEGER NOT NULL REFERENCES users(id),
      board_id INTEGER NOT NULL REFERENCES team_boards(id),
      card_id INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
      priority TEXT CHECK (priority IS NULL OR priority IN ('high','normal','low')),
      focus INTEGER NOT NULL DEFAULT 0 CHECK (focus IN (0,1)),
      updated_at REAL NOT NULL,
      PRIMARY KEY (user_id, card_id));
    CREATE UNIQUE INDEX IF NOT EXISTS card_user_state_focus
      ON card_user_state(user_id, board_id) WHERE focus=1;
    CREATE TABLE IF NOT EXISTS runner_runs (
      id TEXT PRIMARY KEY, card_id INTEGER NOT NULL, branch TEXT, base TEXT,
      head_sha TEXT, pr_url TEXT, pr_number INTEGER, session_id TEXT,
      status TEXT NOT NULL, reason TEXT, cost REAL, tokens_in INTEGER,
      tokens_out INTEGER, created_at REAL NOT NULL, finished_at REAL, log TEXT);
    CREATE INDEX IF NOT EXISTS runner_runs_card ON runner_runs(card_id, created_at);
    CREATE INDEX IF NOT EXISTS runner_runs_active ON runner_runs(card_id, status);
    ''')
    # N-2: agent accounts are ordinary users with an explicit flag. Existing
    # databases get the column here (idempotent); new ones must match.
    user_columns = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
    if "is_agent" not in user_columns:
        db.execute("ALTER TABLE users ADD COLUMN is_agent INTEGER NOT NULL DEFAULT 0")


def load_table(name):
    with connection() as db:
        # Table name is an internal collection constant, never request input.
        records = {}
        for row in db.execute(f"SELECT * FROM {name} ORDER BY id"):  # nosec B608
            data = json.loads(row["data"])
            # The row id is the source of truth. Some historical payloads (and the
            # provisioned runner bot) were written without it, which used to crash
            # list_people with KeyError('id'); heal such records on load.
            data.setdefault("id", row["id"])
            records[row["id"]] = data
        return records


cards = load_table("cards")
people = load_table("people")
comments = load_table("comments")
proposals = load_table("proposals")
prds = load_table("prds")
projects = load_table("projects")
doc_files = load_table("doc_files")
doc_chunks = load_table("doc_chunks")


class Counter:
    def __init__(self, value=1):
        self.value = value
    def __next__(self):
        value = self.value
        self.value += 1
        return value
    def __iter__(self):
        return self


def counter(name, records):
    with connection() as db:
        row = db.execute("SELECT value FROM counters WHERE name=?", (name,)).fetchone()
    return Counter(max(max(records, default=0) + 1, row[0] if row else 1))


card_ids = counter("cards", cards)
comment_ids = counter("comments", comments)
person_ids = counter("people", people)


def snapshot():
    return deepcopy((cards, people, comments, proposals, card_ids, comment_ids, person_ids, prds, projects, doc_files, doc_chunks))


def restore(data):
    global card_ids, comment_ids, person_ids
    for current, old in zip((cards, people, comments, proposals), data[:4]):
        current.clear()
        current.update(old)
    card_ids, comment_ids, person_ids = data[4:7]
    prds.clear()
    prds.update(data[7])
    projects.clear()
    projects.update(data[8])
    doc_files.clear()
    doc_files.update(data[9])
    doc_chunks.clear()
    doc_chunks.update(data[10])


def flush(db):
    # Small-workspace unit of work: update snapshots atomically; never persist
    # passwords or tokens in entity JSON. Separate credential tables below.
    for table, records in (("people", people), ("cards", cards), ("comments", comments), ("proposals", proposals), ("prds", prds), ("projects", projects), ("doc_files", doc_files), ("doc_chunks", doc_chunks)):
        # Fixed table names from the tuple above; every value is a bound parameter.
        db.executemany(f"INSERT INTO {table}(id,data) VALUES (?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",  # nosec B608
                       [(key, json.dumps(value, ensure_ascii=False)) for key, value in records.items()])
        existing = {row[0] for row in db.execute(f"SELECT id FROM {table}")}  # nosec B608
        db.executemany(f"DELETE FROM {table} WHERE id=?", [(key,) for key in existing - records.keys()])  # nosec B608
    db.execute("DELETE FROM prd_revisions WHERE prd_id NOT IN (SELECT id FROM prds)")
    db.execute("DELETE FROM doc_vectors WHERE chunk_id NOT IN (SELECT id FROM doc_chunks)")
    for doc in prds.values():
        db.execute("INSERT OR IGNORE INTO prd_revisions VALUES (?,?,?)", (doc["id"],doc["revision"],json.dumps(doc,ensure_ascii=False)))
    for name, iterator in (("cards", card_ids), ("comments", comment_ids), ("people", person_ids)):
        db.execute("INSERT INTO counters VALUES (?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
                   (name, iterator.value))


@contextmanager
def transaction():
    """Nested route calls share one SQLite commit, including approval receipts."""
    with lock:
        if getattr(_local, "db", None) is not None:
            yield _local.db
            return
        before = snapshot()
        db = connection()
        try:
            db.execute("BEGIN IMMEDIATE")
            _local.db = db
            yield db
            flush(db)
            db.commit()
        except BaseException:
            db.rollback()
            restore(before)
            raise
        finally:
            _local.db = None
            db.close()


def synchronized(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        with transaction():
            return deepcopy(function(*args, **kwargs))
    return wrapped
