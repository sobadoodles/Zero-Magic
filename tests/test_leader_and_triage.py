"""Phase 2 RBAC: Leader powers, personal triage and cross-board references.

Isolation itself is locked by tests/test_board_switching.py. This file covers
the rest of the Team & Me build order (docs/specs/team-system.md items 3-4):

- A Leader may decide join requests and appoint/demote leaders, never the owner.
- A plain member cannot.
- `card_user_state` stores a private priority and one focus pin per (user, board).
- `PATCH /cards/{id}/user-state` is self-only and 404 off-board.
- Cross-board project/dependency/assignee references are refused as 404.
"""
import pytest
from fastapi.testclient import TestClient

from app import storage
from app.main import app

PASS = "test-passphrase-12345"


def owner():
    client = TestClient(app)
    assert client.post("/api/v1/auth/setup",
                       json={"username": "owner", "password": PASS, "name": "Saba"}).status_code == 201
    # Materialise the default board before any second board shifts ids.
    assert client.get("/api/v1/team-boards").status_code == 200
    return client


def account(client, username):
    person = client.post("/api/v1/people",
                         json={"name": username.title(), "skills": []}).json()
    invite = client.post("/api/v1/auth/invitations", json={"person_id": person["id"]}).json()
    member = TestClient(app)
    assert member.post("/api/v1/auth/accept-invite",
                       json={"username": username, "password": PASS,
                             "token": invite["token"]}).status_code == 201
    return member


def user_id(client):
    return client.get("/api/v1/auth/me").json()["id"]


def new_board(client, name="Orbit"):
    response = client.post("/api/v1/team-boards", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["board"]["id"]


def add(client, board_id, target_user_id, role="member"):
    response = client.post(f"/api/v1/team-boards/{board_id}/members",
                           json={"user_id": target_user_id, "role": role})
    assert response.status_code in (200, 201), response.text
    return response


def select(client, board_id):
    assert client.post(f"/api/v1/team-boards/{board_id}/select", json={}).status_code == 200


def home_id(client):
    return min(board["id"] for board in client.get("/api/v1/team-boards").json()["boards"])


def new_card(client, title):
    response = client.post("/api/v1/cards", json={"title": title, "goal": "G"})
    assert response.status_code == 201, response.text
    return response.json()


def roster(client, board_id):
    return client.get(f"/api/v1/team-boards/{board_id}/members").json()


# --- Leader powers -----------------------------------------------------------

def test_leader_decides_join_requests_and_appoints_leaders_but_not_the_owner():
    boss = owner()
    board_id = new_board(boss)
    mina = account(boss, "mina")
    ali = account(boss, "ali")
    kian = account(boss, "kian")
    sara = account(boss, "sara")
    add(boss, board_id, user_id(mina))
    # Owner appoints the first leader.
    assert boss.patch(f"/api/v1/team-boards/{board_id}/members/{user_id(mina)}",
                      json={"role": "leader"}).status_code == 200

    # A leader's addition is pending; the leader may approve it.
    add(mina, board_id, user_id(ali))
    assert [m for m in roster(boss, board_id)["members"]
            if m["user_id"] == user_id(ali)][0]["status"] == "pending"
    approved = mina.post(
        f"/api/v1/team-boards/{board_id}/requests/{user_id(ali)}/approve", json={})
    assert approved.status_code == 200 and approved.json()["status"] == "active"

    # And reject one.
    add(mina, board_id, user_id(kian))
    rejected = mina.post(
        f"/api/v1/team-boards/{board_id}/requests/{user_id(kian)}/reject", json={})
    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"
    assert all(m["user_id"] != user_id(kian) for m in roster(boss, board_id)["members"])

    # Leader appoints and demotes another leader.
    assert mina.patch(f"/api/v1/team-boards/{board_id}/members/{user_id(ali)}",
                      json={"role": "leader"}).status_code == 200
    assert mina.patch(f"/api/v1/team-boards/{board_id}/members/{user_id(ali)}",
                      json={"role": "member"}).status_code == 200

    # Never the owner.
    owner_member = [m for m in roster(boss, board_id)["members"] if m["role"] == "owner"][0]
    assert mina.patch(f"/api/v1/team-boards/{board_id}/members/{owner_member['user_id']}",
                      json={"role": "member"}).status_code == 422

    # A plain member holds none of these powers.
    add(boss, board_id, user_id(sara))
    add(mina, board_id, user_id(kian))  # a fresh pending row (Kian was deleted)
    assert sara.post(
        f"/api/v1/team-boards/{board_id}/requests/{user_id(kian)}/approve",
        json={}).status_code == 403
    assert sara.patch(f"/api/v1/team-boards/{board_id}/members/{user_id(ali)}",
                      json={"role": "leader"}).status_code == 403
    # Board settings stay owner-only.
    assert mina.patch(f"/api/v1/team-boards/{board_id}",
                      json={"name": "Hijacked"}).status_code == 403


# --- Personal triage ---------------------------------------------------------

def _state(user_id_value, card_id):
    with storage.connection() as db:
        row = db.execute(
            "SELECT priority, focus FROM card_user_state WHERE user_id=? AND card_id=?",
            (user_id_value, card_id)).fetchone()
    return dict(row) if row else None


def test_triage_is_private_and_one_focus_pin_per_board():
    boss = owner()
    mina = account(boss, "mina")
    first = new_card(boss, "First")
    second = new_card(boss, "Second")

    pinned = mina.patch(f"/api/v1/cards/{first['id']}/user-state",
                        json={"priority": "high", "focus": True})
    assert pinned.status_code == 200, pinned.text
    assert pinned.json()["priority"] == "high" and pinned.json()["focus"] is True

    moved = mina.patch(f"/api/v1/cards/{second['id']}/user-state", json={"focus": True})
    assert moved.status_code == 200 and moved.json()["focus"] is True
    assert _state(user_id(mina), first["id"])["focus"] == 0, "pinning another card moves the pin"
    assert _state(user_id(mina), second["id"])["focus"] == 1

    # The owner's own triage is separate.
    assert boss.patch(f"/api/v1/cards/{first['id']}/user-state",
                      json={"priority": "low", "focus": True}).status_code == 200
    assert _state(user_id(boss), first["id"])["priority"] == "low"
    assert _state(user_id(mina), first["id"])["priority"] == "high"

    # Triage never leaks into the card payload other people read.
    card = boss.get(f"/api/v1/cards/{first['id']}").json()
    assert "priority" not in card and "focus" not in card

    # Explicit null clears the priority; an empty body is a client bug.
    cleared = mina.patch(f"/api/v1/cards/{first['id']}/user-state", json={"priority": None})
    assert cleared.status_code == 200 and cleared.json()["priority"] is None
    assert mina.patch(f"/api/v1/cards/{first['id']}/user-state", json={}).status_code == 422
    assert mina.patch(f"/api/v1/cards/{first['id']}/user-state",
                      json={"priority": "urgent"}).status_code == 422
    assert mina.patch(f"/api/v1/cards/{first['id']}/user-state",
                      json={"focus": None}).status_code == 422


def test_user_state_is_404_for_a_card_on_another_board():
    boss = owner()
    other = new_board(boss)
    select(boss, other)
    secret = new_card(boss, "Orbit secret")
    mina = account(boss, "mina")  # home board only
    assert mina.patch(f"/api/v1/cards/{secret['id']}/user-state",
                      json={"priority": "high"}).status_code == 404
    assert _state(user_id(mina), secret["id"]) is None


# --- Cross-board references --------------------------------------------------

def test_a_card_cannot_link_a_project_from_another_board():
    boss = owner()
    other = new_board(boss)
    select(boss, other)
    project = boss.post("/api/v1/projects", json={"name": "Orbit project"}).json()
    mina = account(boss, "mina")  # home board only
    home_card = new_card(mina, "Mina home card")

    created = mina.post("/api/v1/cards",
                        json={"title": "Sneaky", "goal": "G", "project_id": project["id"]})
    assert created.status_code == 404
    assert mina.patch(f"/api/v1/cards/{home_card['id']}",
                      json={"project_id": project["id"]}).status_code == 404


def test_dependencies_and_assignees_cannot_cross_boards():
    boss = owner()
    other = new_board(boss)
    select(boss, other)
    orbit_card = new_card(boss, "Orbit card")
    mina = account(boss, "mina")
    home_card = new_card(mina, "Mina home card")

    # Another board's card cannot be a prerequisite (404, not a probe oracle).
    assert mina.patch(f"/api/v1/cards/{home_card['id']}/dependencies",
                      json={"depends_on": [orbit_card["id"]]}).status_code == 404

    # A person without membership in the card's board cannot be assigned.
    ali = account(boss, "ali")
    ali_person = ali.get("/api/v1/auth/me").json()["person_id"]
    assert boss.patch(f"/api/v1/cards/{orbit_card['id']}/assignee",
                      json={"person_id": ali_person}).status_code == 404
    add(boss, other, user_id(ali))
    assert boss.patch(f"/api/v1/cards/{orbit_card['id']}/assignee",
                      json={"person_id": ali_person}).status_code == 200

    # A profile-only legacy person has no board; only the workspace owner may assign one.
    ghost = boss.post("/api/v1/people", json={"name": "Ghost", "skills": []}).json()
    assert mina.patch(f"/api/v1/cards/{home_card['id']}/assignee",
                      json={"person_id": ghost["id"]}).status_code == 404
    assert boss.patch(f"/api/v1/cards/{home_card['id']}/assignee",
                      json={"person_id": ghost["id"]}).status_code == 200
