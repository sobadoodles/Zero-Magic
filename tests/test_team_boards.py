"""Team boards P1: join codes, owner approval, rotation, removal, audit trail.

Every test starts and ends with the board tables cleared, because board rows
reference users and would otherwise block other modules' fixtures.
"""
import pytest
from fastapi.testclient import TestClient

import app.team_boards as team_boards
from app import storage
from app.main import app

PASS = "test-passphrase-12345"


def clear_tables():
    with storage.lock, storage.connection() as db:
        for table in ("board_members", "team_boards", "audit_log", "login_attempts",
                      "api_tokens", "sessions", "invitations", "card_events", "alerts", "comment_reads",
                      "users", "people", "counters"):
            db.execute(f"DELETE FROM {table}")
    for records in (storage.cards, storage.people, storage.comments, storage.proposals):
        records.clear()
    storage.card_ids = storage.Counter(1)
    storage.comment_ids = storage.Counter(1)
    storage.person_ids = storage.Counter(1)


@pytest.fixture(autouse=True)
def clean_boards():
    clear_tables()
    yield
    clear_tables()


def owner_client():
    client = TestClient(app)
    response = client.post("/api/v1/auth/setup", json={"username": "owner", "password": PASS, "name": "Saba"})
    assert response.status_code == 201, response.text
    return client


def teammate(owner, name, username):
    person = owner.post("/api/v1/people", json={"name": name, "skills": ["QA"]}).json()
    invite = owner.post("/api/v1/auth/invitations", json={"person_id": person["id"]}).json()
    client = TestClient(app)
    accepted = client.post("/api/v1/auth/accept-invite",
                           json={"username": username, "password": PASS, "token": invite["token"]})
    assert accepted.status_code == 201, accepted.text
    return client


def create_board(owner, name="Atlas team"):
    response = owner.post("/api/v1/team-boards", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def test_creating_a_board_returns_the_code_once_and_stores_only_a_digest():
    owner = owner_client()
    created = create_board(owner)
    code = created["join_code"]
    assert created["board"]["is_owner"] is True and created["board"]["status"] == "active"
    with storage.connection() as db:
        stored = db.execute("SELECT join_code_hash FROM team_boards WHERE id=?", (created["board"]["id"],)).fetchone()
        dump = " ".join(str(value) for row in db.execute("SELECT * FROM team_boards") for value in tuple(row))
    assert stored["join_code_hash"] != code and code not in dump
    assert len(team_boards.normalize_code(code)) == 26  # 128 bits in base32


def test_join_creates_a_pending_request_until_the_owner_approves():
    owner = owner_client()
    board = create_board(owner)
    mina = teammate(owner, "Mina Kargar", "mina")

    joined = mina.post("/api/v1/team-boards/join", json={"code": board["join_code"]})
    assert joined.status_code == 200 and joined.json()["board"]["status"] == "pending", joined.text
    # Pending means no access yet, not even to the roster.
    assert mina.get(f"/api/v1/team-boards/{board['board']['id']}/members").status_code == 403

    pending = owner.get(f"/api/v1/team-boards/{board['board']['id']}/members").json()["members"]
    mina_row = [m for m in pending if m["username"] == "mina"][0]
    assert mina_row["status"] == "pending"

    approved = owner.post(f"/api/v1/team-boards/{board['board']['id']}/requests/{mina_row['user_id']}/approve", json={})
    assert approved.status_code == 200 and approved.json() == {"status": "active"}
    roster = mina.get(f"/api/v1/team-boards/{board['board']['id']}/members")
    assert roster.status_code == 200 and roster.json()["is_owner"] is False
    assert all(m["status"] == "active" for m in roster.json()["members"])


def test_rejected_request_leaves_no_access_and_can_be_retried():
    owner = owner_client()
    board = create_board(owner)
    board_id = board["board"]["id"]
    mina = teammate(owner, "Mina Kargar", "mina")
    mina.post("/api/v1/team-boards/join", json={"code": board["join_code"]})
    user_id = [m for m in owner.get(f"/api/v1/team-boards/{board_id}/members").json()["members"]
               if m["username"] == "mina"][0]["user_id"]
    assert owner.post(f"/api/v1/team-boards/{board_id}/requests/{user_id}/reject", json={}).json() == {"status": "rejected"}
    assert all(b["id"] != board_id for b in mina.get("/api/v1/team-boards").json()["boards"])
    again = mina.post("/api/v1/team-boards/join", json={"code": board["join_code"]})
    assert again.status_code == 200 and again.json()["board"]["status"] == "pending"


def test_wrong_code_is_a_generic_404_and_attempts_are_rate_limited(monkeypatch):
    owner = owner_client()
    create_board(owner)
    mina = teammate(owner, "Mina Kargar", "mina")
    wrong = mina.post("/api/v1/team-boards/join", json={"code": "AAAA-BBBB-CCCC-DDDD-EEEE"})
    assert wrong.status_code == 404 and "does not match" in wrong.json()["detail"]
    monkeypatch.setattr(team_boards, "JOIN_ATTEMPTS", 3)
    for _ in range(2):
        mina.post("/api/v1/team-boards/join", json={"code": "AAAA-BBBB-CCCC-DDDD-EEEE"})
    assert mina.post("/api/v1/team-boards/join", json={"code": "AAAA-BBBB-CCCC-DDDD-EEEE"}).status_code == 429


def test_only_the_owner_decides_and_strangers_see_nothing():
    owner = owner_client()
    board = create_board(owner)
    board_id = board["board"]["id"]
    mina = teammate(owner, "Mina Kargar", "mina")
    ali = teammate(owner, "Ali Rezaei", "ali")
    mina.post("/api/v1/team-boards/join", json={"code": board["join_code"]})
    owner_members = owner.get(f"/api/v1/team-boards/{board_id}/members").json()["members"]
    mina_id = [m for m in owner_members if m["username"] == "mina"][0]["user_id"]
    # A stranger who never joined gets 404, not 403, so board ids cannot be probed.
    assert ali.get(f"/api/v1/team-boards/{board_id}/members").status_code == 404
    assert ali.post(f"/api/v1/team-boards/{board_id}/requests/{mina_id}/approve", json={}).status_code == 404
    assert ali.post(f"/api/v1/team-boards/{board_id}/join-code/rotate", json={}).status_code == 404
    assert ali.delete(f"/api/v1/team-boards/{board_id}/members/{mina_id}").status_code == 404


def test_rotating_the_code_revokes_the_old_one():
    owner = owner_client()
    board = create_board(owner)
    board_id = board["board"]["id"]
    rotated = owner.post(f"/api/v1/team-boards/{board_id}/join-code/rotate", json={})
    assert rotated.status_code == 200 and rotated.json()["join_code"] != board["join_code"]
    newcomer = teammate(owner, "Kian Rahimi", "kian")
    assert newcomer.post("/api/v1/team-boards/join", json={"code": board["join_code"]}).status_code == 404
    assert newcomer.post("/api/v1/team-boards/join", json={"code": rotated.json()["join_code"]}).status_code == 200


def test_owner_can_remove_a_member_and_orphans_alert_the_owner():
    owner = owner_client()
    board = create_board(owner)
    board_id = board["board"]["id"]
    mina = teammate(owner, "Mina Kargar", "mina")
    mina.post("/api/v1/team-boards/join", json={"code": board["join_code"]})
    members = owner.get(f"/api/v1/team-boards/{board_id}/members").json()["members"]
    mina_id = [m for m in members if m["username"] == "mina"][0]["user_id"]
    owner_id = [m for m in members if m["role"] == "owner"][0]["user_id"]
    assert owner.delete(f"/api/v1/team-boards/{board_id}/members/{owner_id}").status_code == 422
    owner.post(f"/api/v1/team-boards/{board_id}/requests/{mina_id}/approve", json={})
    assert mina.delete(f"/api/v1/team-boards/{board_id}/members/{owner_id}").status_code == 403
    # Mina holds a card on THIS board.
    mine = mina.post("/api/v1/cards", json={"title": "Mina duty", "goal": "G"}).json()
    assert mine["board_id"] == board_id
    mina_person = [p for p in owner.get("/api/v1/people").json() if p["name"] == "Mina Kargar"][0]["id"]
    assert owner.patch(f"/api/v1/cards/{mine['id']}/assignee",
                       json={"person_id": mina_person}).status_code == 200
    removed = owner.delete(f"/api/v1/team-boards/{board_id}/members/{mina_id}").json()
    assert removed["status"] == "removed" and removed["unassigned_cards"] == [mine["id"]]
    # No silent handoff: the card is unassigned, and the owner is told.
    assert owner.get(f"/api/v1/cards/{mine['id']}").json()["assignee"] is None
    notes = owner.get("/api/v1/notifications").json()
    alerts = [i for i in notes["items"] if i["kind"] == "member_removed"]
    assert len(alerts) == 1 and "1 card(s)" in alerts[0]["text"]
    assert owner.post("/api/v1/notifications/read", json={"alert_id": alerts[0]["alert_id"]}).status_code == 204
    assert [i for i in owner.get("/api/v1/notifications").json()["items"]
            if i["kind"] == "member_removed"] == []
    assert mina.get(f"/api/v1/team-boards/{board_id}/members").status_code == 404


def test_audit_log_records_decisions_and_never_the_code():
    owner = owner_client()
    board = create_board(owner)
    board_id = board["board"]["id"]
    mina = teammate(owner, "Mina Kargar", "mina")
    mina.post("/api/v1/team-boards/join", json={"code": board["join_code"]})
    user_id = [m for m in owner.get(f"/api/v1/team-boards/{board_id}/members").json()["members"]
               if m["username"] == "mina"][0]["user_id"]
    owner.post(f"/api/v1/team-boards/{board_id}/requests/{user_id}/approve", json={})
    owner.post(f"/api/v1/team-boards/{board_id}/join-code/rotate", json={})
    with storage.connection() as db:
        actions = [row["action"] for row in db.execute("SELECT action FROM audit_log ORDER BY id")]
        blob = " ".join(str(value) for row in db.execute("SELECT * FROM audit_log") for value in tuple(row))
    assert actions == ["board.create", "board.join_request", "board.approve", "board.rotate_code"]
    assert board["join_code"] not in blob


def test_existing_accounts_migrate_into_the_default_board_once():
    owner = owner_client()
    mina = teammate(owner, "Mina Kargar", "mina")
    listed = owner.get("/api/v1/team-boards").json()["boards"]
    assert len(listed) == 1 and listed[0]["name"] == "Zero Magic" and listed[0]["is_owner"] is True
    roster = owner.get(f"/api/v1/team-boards/{listed[0]['id']}/members").json()["members"]
    assert sorted(m["username"] for m in roster) == ["mina", "owner"]
    # Second GET does not create a second default board.
    assert len(owner.get("/api/v1/team-boards").json()["boards"]) == 1
    assert len(mina.get("/api/v1/team-boards").json()["boards"]) == 1


def test_owner_board_limit():
    owner = owner_client()
    for index in range(team_boards.MAX_BOARDS_PER_OWNER):
        create_board(owner, f"Team {index}")
    assert owner.post("/api/v1/team-boards", json={"name": "One too many"}).status_code == 409


# --- create / edit with a description ----------------------------------------

def test_board_list_carries_member_card_and_pending_counts():
    owner = owner_client()
    # First write ensures the default board (id 1); a card lands there.
    boost = owner.post("/api/v1/cards", json={"title": "Boost", "goal": "G"}).json()
    default_id = boost["board_id"]
    # Atlas is created AFTER, so it is a distinct board with a higher id.
    atlas = owner.post("/api/v1/team-boards", json={"name": "Atlas", "description": "Rockets"}).json()
    bid = atlas["board"]["id"]
    assert bid != default_id
    # Subsequent writes go to the owner's FIRST membership (the default board).
    land = owner.post("/api/v1/cards", json={"title": "Land", "goal": "G"}).json()
    assert land["board_id"] == default_id
    # Move Land to Atlas (simulating board-scoped authoring).
    with storage.lock, storage.transaction() as db:
        db.execute("UPDATE cards SET data=json_set(data,'$.board_id',?) WHERE id=?", (bid, land["id"]))
        storage.cards[land["id"]]["board_id"] = bid
    mina = teammate(owner, "Mina Kargar", "mina")
    mina.post("/api/v1/team-boards/join", json={"code": atlas["join_code"]})
    listed = {b["id"]: b for b in owner.get("/api/v1/team-boards").json()["boards"]}
    atlas_row = listed[bid]
    assert atlas_row["member_count"] == 1 and atlas_row["pending_count"] == 1
    assert atlas_row["card_count"] == 1  # only Land
    default_row = listed[default_id]
    assert default_row["card_count"] == 1 and default_row["member_count"] == 1  # only Boost


def test_create_and_edit_board_with_description():
    owner = owner_client()
    owner.post("/api/v1/team-boards", json={"name": "Atlas"})  # ensure default exists first
    created = owner.post("/api/v1/team-boards",
                         json={"name": "Orbit", "description": "Satellites and ground ops"}).json()
    assert created["board"]["description"] == "Satellites and ground ops"
    bid = created["board"]["id"]
    edited = owner.patch(f"/api/v1/team-boards/{bid}", json={"name": "Orbit Labs"}).json()
    assert edited["name"] == "Orbit Labs" and edited["description"] == "Satellites and ground ops"
    # description is clearable ("" is allowed; it is not NonBlankText)
    cleared = owner.patch(f"/api/v1/team-boards/{bid}", json={"description": ""}).json()
    assert cleared["description"] == ""


def test_edit_board_validation_and_ownership():
    owner = owner_client()
    owner.post("/api/v1/team-boards", json={"name": "Atlas"})
    bid = owner.get("/api/v1/team-boards").json()["boards"][-1]["id"]
    # Empty PATCH -> 422 (no silent no-op).
    assert owner.patch(f"/api/v1/team-boards/{bid}", json={}).status_code == 422
    # blank name -> 422 (NonBlankText), over-long description -> 422.
    assert owner.patch(f"/api/v1/team-boards/{bid}", json={"name": "   "}).status_code == 422
    assert owner.patch(f"/api/v1/team-boards/{bid}", json={"description": "x" * 301}).status_code == 422
    # A non-owner member cannot edit; a stranger gets 404.
    mina = teammate(owner, "Mina Kargar", "mina")
    code = owner.post(f"/api/v1/team-boards/{bid}/join-code/rotate", json={}).json()["join_code"]
    mina.post("/api/v1/team-boards/join", json={"code": code})
    uid = [m for m in owner.get(f"/api/v1/team-boards/{bid}/members").json()["members"]
           if m["username"] == "mina"][0]["user_id"]
    owner.post(f"/api/v1/team-boards/{bid}/requests/{uid}/approve", json={})
    assert mina.patch(f"/api/v1/team-boards/{bid}", json={"name": "Hijack"}).status_code == 403
    ali = teammate(owner, "Ali Rezaei", "ali")
    assert ali.patch(f"/api/v1/team-boards/{bid}", json={"name": "Nope"}).status_code == 404
    # edit is audited
    owner.patch(f"/api/v1/team-boards/{bid}", json={"name": "Renamed"})
    with storage.connection() as db:
        rows = db.execute("SELECT action FROM audit_log WHERE board_id=? AND action='board.edit'", (bid,)).fetchall()
    assert len(rows) == 1


def test_migration_adds_description_column_to_an_old_schema():
    # Simulate a pre-description database: drop and recreate the table without it.
    owner_client()
    with storage.lock, storage.connection() as db:
        db.execute("DELETE FROM board_members")
        db.execute("DELETE FROM team_boards")
        db.execute("DROP TABLE team_boards")
        db.execute("""CREATE TABLE team_boards (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            owner_user_id INTEGER NOT NULL REFERENCES users(id),
            join_code_hash TEXT NOT NULL UNIQUE, join_code_rotated_at REAL NOT NULL, created_at REAL NOT NULL)""")
    team_boards.migrate_stamp_records()  # must ALTER, not crash
    with storage.connection() as db:
        cols = [row["name"] for row in db.execute("PRAGMA table_info(team_boards)")]
    assert "description" in cols
