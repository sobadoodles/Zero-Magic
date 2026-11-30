"""Project activity log: the full stream, honestly append-only.

Covers the four write hooks (create/move/comment/assign), the read endpoint
(ordering, limit, 404, scope to one project), and persistence to SQLite.
"""
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import tempfile, os
os.environ.setdefault("ZERO_MAGIC_DB", str(Path(tempfile.mkdtemp()) / "activity.sqlite3"))
from app import storage  # noqa: E402
from app.main import app  # noqa: E402
from app.storage import Counter  # noqa: E402

PASSWORD = "test-passphrase-12345"


@pytest.fixture(autouse=True)
def reset():
    with storage.lock, storage.connection() as db:
        for table in ("card_events", "alerts", "comment_reads",
                      "board_members", "team_boards", "audit_log", "login_attempts",
                      "api_tokens", "sessions", "invitations", "users",
                      "prd_generation_requests", "prd_revisions", "prds", "model_calls",
                      "proposals", "comments", "cards", "people", "projects", "counters"):
            db.execute(f"DELETE FROM {table}")
    for records in (storage.cards, storage.people, storage.comments, storage.projects):
        records.clear()
    storage.card_ids = Counter(1)
    storage.comment_ids = Counter(1)
    storage.person_ids = Counter(1)
    yield


def owner():
    client = TestClient(app)
    assert client.post("/api/v1/auth/setup",
                       json={"username": "owner", "password": PASSWORD, "name": "Ada"}).status_code == 201
    return client


def atlas(client):
    return client.post("/api/v1/projects", json={"name": "Atlas"}).json()


def test_full_stream_records_every_action():
    client = owner()
    project = atlas(client)
    card = client.post("/api/v1/cards", json={"title": "Write the spec", "goal": "G",
                                              "project_id": project["id"]}).json()
    person = client.post("/api/v1/people", json={"name": "Grace", "skills": []}).json()
    client.patch(f"/api/v1/cards/{card['id']}/stage", json={"stage": "Ready"})
    client.post(f"/api/v1/cards/{card['id']}/comments", json={"text": "Draft ready for review."})
    client.patch(f"/api/v1/cards/{card['id']}/assignee", json={"person_id": person["id"]})

    activity = client.get(f"/api/v1/projects/{project['id']}/activity").json()
    kinds = [e["kind"] for e in activity["events"]]
    assert kinds == ["assigned", "commented", "moved", "created"]  # newest first
    moved = next(e for e in activity["events"] if e["kind"] == "moved")
    assert moved["text"] == "Spec → Ready"
    assert all(e["actor_name"] == "Ada" for e in activity["events"])
    assert activity["project"]["name"] == "Atlas"


def test_stream_is_scoped_per_project_and_paginates():
    client = owner()
    atlas_id = atlas(client)["id"]
    client.post("/api/v1/projects", json={"name": "Bravo"})
    bravo_id = client.get("/api/v1/projects").json()[-1]["id"]
    atlas_cards = set()
    for _ in range(3):
        card = client.post("/api/v1/cards", json={"title": "Atlas task", "goal": "G",
                                                  "project_id": atlas_id}).json()
        atlas_cards.add(card["id"])
        client.patch(f"/api/v1/cards/{card['id']}/stage", json={"stage": "Ready"})
    unprojected = client.post("/api/v1/cards", json={"title": "No project", "goal": "G"}).json()
    client.patch(f"/api/v1/cards/{unprojected['id']}/stage", json={"stage": "Ready"})

    atlas_events = client.get(f"/api/v1/projects/{atlas_id}/activity").json()["events"]
    bravo_events = client.get(f"/api/v1/projects/{bravo_id}/activity").json()["events"]
    assert len(atlas_events) == 6  # 3x created + 3x moved
    assert bravo_events == []      # untouched project sees nothing
    assert all(e["card_id"] in atlas_cards for e in atlas_events)
    # limit works, newest-first preserved
    two = client.get(f"/api/v1/projects/{atlas_id}/activity?limit=2").json()["events"]
    assert len(two) == 2 and two[0]["created_at"] >= two[1]["created_at"]


def test_stream_validation_and_persistence():
    client = owner()
    from uuid import uuid4
    assert client.get(f"/api/v1/projects/{uuid4()}/activity").status_code == 404
    assert client.get("/api/v1/projects/not-a-uuid/activity").status_code == 422
    project = atlas(client)
    assert client.get(f"/api/v1/projects/{project['id']}/activity?limit=0").status_code == 422
    assert client.get(f"/api/v1/projects/{project['id']}/activity?limit=201").status_code == 422
    card = client.post("/api/v1/cards", json={"title": "Persist", "goal": "G",
                                              "project_id": project["id"]}).json()
    with storage.connection() as db:
        rows = db.execute("SELECT kind, actor_name, text FROM card_events WHERE card_id=?",
                          (card["id"],)).fetchall()
    assert len(rows) == 1 and rows[0]["kind"] == "created" and rows[0]["actor_name"] == "Ada"


def test_removal_unassign_lands_in_the_stream():
    owner_client = owner()
    board = owner_client.post("/api/v1/team-boards", json={"name": "Crew"}).json()
    board_id, code = board["board"]["id"], board["join_code"]
    project = atlas(owner_client)
    person = owner_client.post("/api/v1/people", json={"name": "Mina K", "skills": []}).json()
    invite = owner_client.post("/api/v1/auth/invitations", json={"person_id": person["id"]}).json()
    mina = TestClient(app)
    mina.post("/api/v1/auth/accept-invite",
              json={"username": "mina", "password": PASSWORD, "token": invite["token"]})
    mina.post("/api/v1/team-boards/join", json={"code": code})
    uid = [m for m in owner_client.get(f"/api/v1/team-boards/{board_id}/members").json()["members"]
           if m["username"] == "mina"][0]["user_id"]
    owner_client.post(f"/api/v1/team-boards/{board_id}/requests/{uid}/approve", json={})
    card = mina.post("/api/v1/cards", json={"title": "Handoff", "goal": "G",
                                            "project_id": project["id"]}).json()
    assert card["board_id"] == board_id
    owner_client.patch(f"/api/v1/cards/{card['id']}/assignee", json={"person_id": person["id"]})
    owner_client.delete(f"/api/v1/team-boards/{board_id}/members/{uid}")
    events = owner_client.get(f"/api/v1/projects/{project['id']}/activity").json()["events"]
    kinds = [e["kind"] for e in events]
    assert "assigned" in kinds
    assert events[0]["kind"] == "unassigned"  # newest
    assert "removed from this board" in events[0]["text"]
