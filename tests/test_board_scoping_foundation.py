"""P2 foundation: board_id stamping and the startup migration.

These prove the *machinery* only — reads are not yet filtered by board (that
is the next P2 slice), so the whole existing suite must stay green. Tests use
a throwaway DB and never call the model. Board ids come from SQLite
AUTOINCREMENT and accumulate within the file, so nothing here hardcodes 1.
"""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import tempfile, os
os.environ.setdefault("ZERO_MAGIC_DB", str(Path(tempfile.mkdtemp()) / "p2f.sqlite3"))
from app import storage  # noqa: E402
from app.main import app  # noqa: E402
from app import team_boards  # noqa: E402
from app.storage import Counter  # noqa: E402

PASSWORD = "test-passphrase-12345"


@pytest.fixture(autouse=True)
def reset():
    with storage.lock, storage.connection() as db:
        for table in ("card_events", "alerts", "comment_reads", "board_members", "team_boards", "audit_log", "login_attempts",
                      "api_tokens", "sessions", "invitations", "users",
                      "prd_generation_requests", "prd_revisions", "prds",
                      "proposals", "comments", "cards", "people", "projects", "counters"):
            db.execute(f"DELETE FROM {table}")
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'").fetchone():
            db.execute("DELETE FROM sqlite_sequence WHERE name IN ('team_boards','cards','people','comments')")
    for records in (storage.cards, storage.people, storage.comments,
                    storage.proposals, storage.projects, storage.prds):
        records.clear()
    storage.card_ids = Counter(1)
    storage.comment_ids = Counter(1)
    storage.person_ids = Counter(1)
    yield


def owner():
    client = TestClient(app)
    assert client.post("/api/v1/auth/setup",
                       json={"username": "owner", "password": PASSWORD, "name": "Saba"}).status_code == 201
    return client


def default_board_id():
    with storage.connection() as db:
        row = db.execute("SELECT id FROM team_boards ORDER BY id LIMIT 1").fetchone()
    return row["id"] if row else None


def test_write_stamps_card_and_project_and_comment_with_a_board():
    client = owner()
    card = client.post("/api/v1/cards", json={"title": "Scoped", "goal": "G"}).json()
    board = card["board_id"]  # the first write creates the default board
    assert board is not None
    with storage.connection() as db:
        name = db.execute("SELECT name FROM team_boards WHERE id=?", (board,)).fetchone()[0]
    assert name == "Zero Magic"
    project = client.post("/api/v1/projects", json={"name": "Atlas"}).json()
    with storage.lock:
        assert storage.projects[project["id"]]["board_id"] == board
    comment = client.post(f"/api/v1/cards/{card['id']}/comments", json={"text": "hi"}).json()
    assert comment["board_id"] == board  # inherited from the card, one source of truth


def test_migration_stamps_legacy_records_exactly_once():
    owner()
    # Simulate pre-tenancy data: cards and projects with no board_id.
    with storage.lock, storage.transaction() as db:
        storage.cards[999] = {"id": 999, "title": "Legacy", "goal": "G", "stage": "Spec",
                              "assignee": None, "depends_on": [], "project_id": None}
        storage.projects["legacy-proj"] = {"id": "legacy-proj", "name": "Old", "owner_id": 1}
        db.execute("DELETE FROM board_members")
        db.execute("DELETE FROM team_boards")
    team_boards.migrate_stamp_records()
    board = default_board_id()
    team_boards.migrate_stamp_records()  # idempotent
    assert storage.cards[999]["board_id"] == board
    assert storage.projects["legacy-proj"]["board_id"] == board
    with storage.connection() as db:
        assert db.execute("SELECT count(*) FROM team_boards").fetchone()[0] == 1


def test_migration_persists_the_stamp_to_sqlite():
    client = owner()
    card = client.post("/api/v1/cards", json={"title": "Persist", "goal": "G"}).json()
    board = card["board_id"]  # created on this first write
    with storage.connection() as db:
        row = db.execute("SELECT data FROM cards WHERE id=?", (card["id"],)).fetchone()
    assert json.loads(row[0])["board_id"] == board


def test_lifespan_boots_clean_on_a_fresh_database():
    # The context-manager TestClient runs the real startup path (lifespan)
    # that plain TestClient construction silently skips — the gap that let
    # the empty-DB crash reach a live server.
    with storage.lock, storage.connection() as db:
        for table in ("card_events", "alerts", "comment_reads", "board_members", "team_boards", "audit_log", "users"):
            db.execute(f"DELETE FROM {table}")
    storage.people.clear()
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        status = client.get("/api/v1/auth/status").json()
    assert status["setup_required"] is True


def test_startup_migration_on_an_empty_database_does_not_crash():
    # Fresh install: lifespan runs migrate_stamp_records before ANY user
    # exists, so ensure_default_board correctly creates nothing. This used
    # to raise TypeError (None["id"]) and block the very first boot.
    with storage.lock, storage.connection() as db:
        for table in ("card_events", "alerts", "comment_reads", "board_members", "team_boards", "audit_log", "users"):
            db.execute(f"DELETE FROM {table}")
    storage.people.clear()
    team_boards.migrate_stamp_records()  # must not raise
    assert default_board_id() is None
    # The first write after boot then creates the default board lazily.
    client = owner()
    card = client.post("/api/v1/cards", json={"title": "First", "goal": "G"}).json()
    assert card["board_id"] is not None
    assert default_board_id() == card["board_id"]


def test_a_new_board_member_writes_to_their_only_board():
    owner_client = owner()
    # Owner's first write creates + names the default board deterministically.
    default = owner_client.post("/api/v1/cards", json={"title": "Seed", "goal": "G"}).json()["board_id"]
    atlas = owner_client.post("/api/v1/team-boards", json={"name": "Atlas"}).json()
    atlas_id = atlas["board"]["id"]
    assert atlas_id != default
    person = owner_client.post("/api/v1/people", json={"name": "Mina", "skills": []}).json()
    invite = owner_client.post("/api/v1/auth/invitations", json={"person_id": person["id"]}).json()
    mina = TestClient(app)
    assert mina.post("/api/v1/auth/accept-invite",
                     json={"username": "mina", "password": PASSWORD, "token": invite["token"]}).status_code == 201
    mina.post("/api/v1/team-boards/join", json={"code": atlas["join_code"]})
    member_row = [m for m in owner_client.get(f"/api/v1/team-boards/{atlas_id}/members").json()["members"]
                  if m["username"] == "mina"][0]
    owner_client.post(f"/api/v1/team-boards/{atlas_id}/requests/{member_row['user_id']}/approve", json={})
    # Mina's ONLY active membership is Atlas, so her write lands there — the
    # isolation primitive the next slice will read-filter on.
    card = mina.post("/api/v1/cards", json={"title": "Mina", "goal": "G"}).json()
    assert card["board_id"] == atlas_id
    with storage.lock:
        assert storage.cards[card["id"]]["board_id"] == atlas_id
