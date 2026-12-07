"""Prompt 6: reusable Teams, automatic directory, board invitations and the
privacy-safe "most handled" track record."""
import pytest
from fastapi.testclient import TestClient

from app import storage
from app.main import app

PASSWORD = "test-passphrase-12345"


def owner_client():
    client = TestClient(app)
    response = client.post("/api/v1/auth/setup",
                           json={"username": "owner", "password": PASSWORD, "name": "Saba"})
    assert response.status_code == 201, response.text
    return client


def account(name, username):
    client = TestClient(app)
    response = client.post("/api/v1/auth/register", json={
        "name": name, "username": username, "password": PASSWORD,
        "skills": ["Python"], "responsibility": "Generalist",
    })
    assert response.status_code == 201, response.text
    return client, response.json()


def default_board(owner):
    listed = owner.get("/api/v1/team-boards").json()["boards"]
    return listed[0]


def add_to_board(owner, board_id, user_id):
    response = owner.post(f"/api/v1/team-boards/{board_id}/members", json={"user_id": user_id})
    assert response.status_code == 201, response.text
    return response.json()


def make_team(owner, name, user_ids):
    response = owner.post("/api/v1/teams", json={"name": name, "member_user_ids": user_ids})
    assert response.status_code == 201, response.text
    return response.json()


# --------------------------------------------------------------- directory

def test_directory_only_lists_people_who_are_active_on_a_board():
    owner = owner_client()
    board = default_board(owner)
    mina, mina_user = account("Mina Kargar", "mina")
    # Registered but never joined a board: not in the directory yet.
    assert all(p["username"] != "mina" for p in owner.get("/api/v1/directory").json()["people"])
    add_to_board(owner, board["id"], mina_user["id"])
    people = owner.get("/api/v1/directory").json()["people"]
    assert {p["username"] for p in people} == {"owner", "mina"}
    mine = [p for p in people if p["username"] == "mina"][0]
    assert mine["name"] == "Mina Kargar" and mine["skills"] == ["Python"]
    assert mine["most_handled"] == []


# --------------------------------------------------------------- teams

def test_team_crud_replaces_members_and_validates_the_directory():
    owner = owner_client()
    board = default_board(owner)
    mina, mina_user = account("Mina Kargar", "mina")
    sara, sara_user = account("Sara Musavi", "sara")
    add_to_board(owner, board["id"], mina_user["id"])

    # Sara is not on a board, so she cannot be placed in a team yet.
    rejected = owner.post("/api/v1/teams", json={"name": "Backend", "member_user_ids": [sara_user["id"]]})
    assert rejected.status_code == 422

    team = make_team(owner, "Backend", [mina_user["id"]])
    assert team["member_count"] == 1 and team["members"][0]["username"] == "mina"
    listed = owner.get("/api/v1/teams").json()["teams"]
    assert [t["name"] for t in listed] == ["Backend"]

    add_to_board(owner, board["id"], sara_user["id"])
    edited = owner.patch(f"/api/v1/teams/{team['id']}",
                         json={"name": "Backend & QA", "member_user_ids": [mina_user["id"], sara_user["id"]]})
    assert edited.status_code == 200, edited.text
    assert edited.json()["name"] == "Backend & QA"
    assert {m["username"] for m in edited.json()["members"]} == {"mina", "sara"}

    # Only the team owner can edit or delete.
    assert mina.patch(f"/api/v1/teams/{team['id']}", json={"name": "Hijack"}).status_code == 403
    assert mina.delete(f"/api/v1/teams/{team['id']}").status_code == 403
    assert owner.delete(f"/api/v1/teams/{team['id']}").status_code == 204
    assert owner.get("/api/v1/teams").json()["teams"] == []


# --------------------------------------------------------------- invitations

def test_inviting_a_team_and_an_extra_person_waits_for_acceptance():
    owner = owner_client()
    default = default_board(owner)
    mina, mina_user = account("Mina Kargar", "mina")
    sara, sara_user = account("Sara Musavi", "sara")
    add_to_board(owner, default["id"], mina_user["id"])
    team = make_team(owner, "Design", [mina_user["id"]])
    target = owner.post("/api/v1/team-boards", json={"name": "Orbit"}).json()["board"]

    invited = owner.post(f"/api/v1/team-boards/{target['id']}/invites",
                         json={"team_ids": [team["id"]], "user_ids": [sara_user["id"]]})
    assert invited.status_code == 201, invited.text
    body = invited.json()
    assert body["count"] == 2
    assert {row["username"] for row in body["invited"]} == {"mina", "sara"}

    # Pending invitations appear in the bell with Accept / Decline.
    notes = mina.get("/api/v1/notifications").json()["items"]
    invite = [i for i in notes if i["kind"] == "board_invite"][0]
    assert invite["board_name"] == "Orbit" and invite["inviter_name"] == "Saba"
    assert invite["team_name"] == "Design"

    # Nobody is a member until they accept.
    assert all(b["id"] != target["id"] for b in mina.get("/api/v1/team-boards").json()["boards"])
    accepted = mina.post(f"/api/v1/invites/{invite['invite_id']}/accept", json={})
    assert accepted.status_code == 200 and accepted.json()["status"] == "accepted"
    assert any(b["id"] == target["id"] for b in mina.get("/api/v1/team-boards").json()["boards"])

    # Declining leaves the person out and clears the invitation.
    sara_invite = [i for i in sara.get("/api/v1/notifications").json()["items"]
                   if i["kind"] == "board_invite"][0]
    declined = sara.post(f"/api/v1/invites/{sara_invite['invite_id']}/decline", json={})
    assert declined.status_code == 200 and declined.json()["status"] == "declined"
    assert all(b["id"] != target["id"] for b in sara.get("/api/v1/team-boards").json()["boards"])
    assert all(i["kind"] != "board_invite" for i in sara.get("/api/v1/notifications").json()["items"])

    # Accepting twice is a conflict, not a second membership.
    assert mina.post(f"/api/v1/invites/{invite['invite_id']}/accept", json={}).status_code == 409


def test_only_board_managers_invite_and_duplicates_are_skipped():
    owner = owner_client()
    default = default_board(owner)
    mina, mina_user = account("Mina Kargar", "mina")
    sara, sara_user = account("Sara Musavi", "sara")
    add_to_board(owner, default["id"], mina_user["id"])
    target = owner.post("/api/v1/team-boards", json={"name": "Orbit"}).json()["board"]
    add_to_board(owner, target["id"], mina_user["id"])

    # A plain member cannot invite.
    assert mina.post(f"/api/v1/team-boards/{target['id']}/invites",
                     json={"user_ids": [sara_user["id"]]}).status_code == 403

    first = owner.post(f"/api/v1/team-boards/{target['id']}/invites",
                       json={"user_ids": [sara_user["id"]]}).json()
    assert first["count"] == 1
    again = owner.post(f"/api/v1/team-boards/{target['id']}/invites",
                       json={"user_ids": [sara_user["id"]]}).json()
    assert again["count"] == 0 and again["skipped"][0]["reason"] == "already_invited"


# --------------------------------------------------------------- work record

def test_most_handled_uses_work_type_then_project_name_and_hides_timing():
    owner = owner_client()
    board = default_board(owner)
    mina, mina_user = account("Mina Kargar", "mina")
    add_to_board(owner, board["id"], mina_user["id"])
    person_id = mina_user["person_id"]

    def done_card(title, work_type=None, project_id=None):
        payload = {"title": title, "goal": "G"}
        if work_type:
            payload["work_type"] = work_type
        if project_id:
            payload["project_id"] = project_id
        card = owner.post("/api/v1/cards", json=payload).json()
        assert card["work_type"] == (work_type or "")
        owner.patch(f"/api/v1/cards/{card['id']}/assignee", json={"person_id": person_id})
        for stage in ("Ready", "Building", "Checks", "Validation", "Done"):
            moved = owner.patch(f"/api/v1/cards/{card['id']}/stage", json={"stage": stage})
            assert moved.status_code == 200, moved.text
        return card

    done_card("Tagged QA pass", work_type="Testing")
    done_card("Another tagged QA pass", work_type="Testing")
    project = owner.post("/api/v1/projects", json={"name": "Billing", "color": "blue"}).json()
    done_card("Untagged billing work", project_id=project["id"])

    summary = owner.get(f"/api/v1/people/{person_id}/summary").json()
    labels = [row["label"] for row in summary["most_handled"]]
    assert labels[:2] == ["Testing", "Billing"]
    assert summary["done_cards"] == 3 and summary["open_cards"] == 0
    # Privacy: only labels and counts leave the server.
    assert all(set(row) == {"label", "count"} for row in summary["most_handled"])
    assert "created_at" not in summary and "cycle" not in summary

    # The directory row carries the same privacy-safe record.
    mine = [p for p in owner.get("/api/v1/directory").json()["people"] if p["username"] == "mina"][0]
    assert [row["label"] for row in mine["most_handled"]][:2] == ["Testing", "Billing"]


def test_work_type_is_optional_and_clearable():
    owner = owner_client()
    card = owner.post("/api/v1/cards", json={"title": "No tag", "goal": "G"}).json()
    assert card["work_type"] == ""
    tagged = owner.patch(f"/api/v1/cards/{card['id']}", json={"work_type": "Docs"}).json()
    assert tagged["work_type"] == "Docs"
    cleared = owner.patch(f"/api/v1/cards/{card['id']}", json={"work_type": None}).json()
    assert cleared["work_type"] == ""
    assert owner.patch(f"/api/v1/cards/{card['id']}", json={"work_type": "x" * 41}).status_code == 422
