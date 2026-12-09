"""Card ownership: destructive actions are owner-gated (BUG-1/8 decision, 10 Dec 2026).

The owner's decision is "owner-gate destructive actions only": any board member
keeps editing, moving and commenting on any card, but **deleting** a card or
**reassigning** it needs the card's creator, a board leader or a workspace owner.
Project deletion must not become a side door to someone else's cards.
"""
from fastapi.testclient import TestClient

from app import storage
from app.main import app

PASS = "test-passphrase-12345"


def owner():
    client = TestClient(app)
    assert client.post("/api/v1/auth/setup",
                       json={"username": "owner", "password": PASS, "name": "Saba"}).status_code == 201
    return client


def account(client, username="mina"):
    person = client.post("/api/v1/people", json={"name": username.title(), "skills": []}).json()
    invite = client.post("/api/v1/auth/invitations", json={"person_id": person["id"]}).json()
    member = TestClient(app)
    assert member.post("/api/v1/auth/accept-invite",
                       json={"username": username, "password": PASS,
                             "token": invite["token"]}).status_code == 201
    return member


def me(client):
    return client.get("/api/v1/auth/me").json()


def home_id(client):
    return min(board["id"] for board in client.get("/api/v1/team-boards").json()["boards"])


def new_card(client, title="Shared card"):
    response = client.post("/api/v1/cards", json={"title": title, "goal": "G"})
    assert response.status_code == 201, response.text
    return response.json()


def assign(client, card_id, person_id):
    return client.patch(f"/api/v1/cards/{card_id}/assignee", json={"person_id": person_id})


def test_a_member_cannot_delete_or_reassign_someone_elses_card():
    o = owner()
    card = new_card(o)
    m = account(o)

    # Board-wide collaboration is unchanged: a member still edits and moves it.
    assert m.patch(f"/api/v1/cards/{card['id']}", json={"title": "Edited by Mina"}).status_code == 200
    assert m.patch(f"/api/v1/cards/{card['id']}/stage", json={"stage": "Ready"}).status_code == 200

    # Reassign and delete are the destructive pair - 403, and nothing changed.
    assert assign(m, card["id"], me(m)["person_id"]).status_code == 403
    assert m.delete(f"/api/v1/cards/{card['id']}").status_code == 403
    assert storage.cards[card["id"]]["assignee"] is None

    # The creator and the workspace owner keep both powers.
    assert assign(o, card["id"], me(m)["person_id"]).status_code == 200
    assert o.delete(f"/api/v1/cards/{card['id']}").status_code == 204


def test_a_member_still_manages_their_own_card():
    o = owner()
    m = account(o)
    mine = new_card(m, "Mina's card")
    assert assign(m, mine["id"], me(o)["person_id"]).status_code == 200
    assert m.delete(f"/api/v1/cards/{mine['id']}").status_code == 204


def test_a_board_leader_can_delete_and_reassign_any_card():
    o = owner()
    card = new_card(o)
    m = account(o)
    board = home_id(o)
    promoted = o.post(f"/api/v1/team-boards/{board}/members",
                      json={"user_id": me(m)["id"], "role": "leader"})
    assert promoted.status_code in (200, 201), promoted.text

    assert assign(m, card["id"], me(m)["person_id"]).status_code == 200
    assert m.delete(f"/api/v1/cards/{card['id']}").status_code == 204


def test_legacy_cards_without_a_creator_are_owner_or_leader_only():
    o = owner()
    m = account(o)
    legacy = new_card(o)
    storage.cards[legacy["id"]].pop("created_by")  # a card written before ownership existed

    assert assign(m, legacy["id"], me(m)["person_id"]).status_code == 403
    assert m.delete(f"/api/v1/cards/{legacy['id']}").status_code == 403
    assert o.delete(f"/api/v1/cards/{legacy['id']}").status_code == 204


def test_project_deletion_cannot_take_another_members_card():
    o = owner()
    m = account(o)
    theirs = new_card(o, "Owned by the owner")
    project = m.post("/api/v1/projects", json={"name": "Mina's cleanup"}).json()
    # A member may edit a card's project (board-wide editing), which is exactly
    # the BUG-8 path: move someone else's card in, then delete the project.
    assert m.patch(f"/api/v1/cards/{theirs['id']}", json={"project_id": project["id"]}).status_code == 200

    preview = m.post(f"/api/v1/projects/{project['id']}/deletion-preview", json={})
    assert preview.status_code == 409, preview.text
    assert f"#{theirs['id']}" in preview.json()["detail"]
    # Nothing was deleted by the refused preview.
    assert theirs["id"] in storage.cards

    # Once the card is out, the member's own project deletes normally.
    assert m.patch(f"/api/v1/cards/{theirs['id']}", json={"project_id": None}).status_code == 200
    assert m.post(f"/api/v1/projects/{project['id']}/deletion-preview", json={}).status_code == 200


def test_the_workspace_owner_is_not_blocked_by_foreign_cards():
    o = owner()
    m = account(o)
    theirs = new_card(m, "Mina's card")
    project = o.post("/api/v1/projects", json={"name": "Owner cleanup"}).json()
    assert o.patch(f"/api/v1/cards/{theirs['id']}", json={"project_id": project["id"]}).status_code == 200
    assert o.post(f"/api/v1/projects/{project['id']}/deletion-preview", json={}).status_code == 200

