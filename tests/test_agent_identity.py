"""Agent identity (N-2): a runner token is an ordinary account with `is_agent`,
and the card rules refuse Validation/Done moves for it — whichever credential
path it uses (session cookie or Bearer token).

The runner may still create/move cards up to Checks and comment on them.
"""
import secrets
import time

from fastapi.testclient import TestClient

from app import storage
from app.auth import digest
from app.main import app

PASSWORD = "test-passphrase-12345"


def owner():
    c = TestClient(app)
    assert c.post("/api/v1/auth/setup",
                  json={"username": "owner", "password": PASSWORD, "name": "Saba"}).status_code == 201
    return c


def agent_account(owner_client, username="builder"):
    """An invited member, flagged as an agent. Returns (client, bearer token, user id)."""
    person = owner_client.post("/api/v1/people", json={"name": username.title(), "skills": []}).json()
    invite = owner_client.post("/api/v1/auth/invitations", json={"person_id": person["id"]}).json()
    c = TestClient(app)
    assert c.post("/api/v1/auth/accept-invite",
                  json={"username": username, "password": PASSWORD,
                        "token": invite["token"]}).status_code == 201
    raw = secrets.token_urlsafe(32)
    now = time.time()
    with storage.connection() as db:
        db.execute("UPDATE users SET is_agent=1 WHERE username=?", (username,))
        uid = db.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()["id"]
        db.execute("INSERT INTO api_tokens(token_hash,owner_id,label,created_at,expires_at) "
                   "VALUES (?,?,?,?,?)", (digest(raw), uid, "runner", now, now + 86400))
    return c, raw, uid


def stage(c, card_id, target):
    return c.patch(f"/api/v1/cards/{card_id}/stage", json={"stage": target})


def ready_card(owner_client):
    card = owner_client.post("/api/v1/cards",
                             json={"title": "Build the thing", "goal": "It works"}).json()
    assert stage(owner_client, card["id"], "Ready").status_code == 200
    return card["id"]


def test_agent_reaches_checks_but_never_validation_or_done_with_a_cookie():
    o = owner()
    card_id = ready_card(o)
    agent, _, _ = agent_account(o)

    assert agent.get("/api/v1/auth/me").json()["is_agent"] is True
    assert stage(agent, card_id, "Building").status_code == 200
    assert stage(agent, card_id, "Checks").status_code == 200
    refused = stage(agent, card_id, "Validation")
    assert refused.status_code == 403
    assert "human" in refused.json()["detail"].lower()

    # A human moves it into Validation; the agent still cannot finish it.
    assert stage(o, card_id, "Validation").status_code == 200
    assert stage(agent, card_id, "Done").status_code == 403


def test_agent_bearer_token_cannot_reach_done_either():
    o = owner()
    card_id = ready_card(o)
    _, raw, _ = agent_account(o)
    bearer = {"Authorization": f"Bearer {raw}"}

    me = TestClient(app).get("/api/v1/auth/me", headers=bearer).json()
    assert me["is_agent"] is True and me["auth_via"] == "token"

    assert TestClient(app).patch(f"/api/v1/cards/{card_id}/stage",
                                 json={"stage": "Building"}, headers=bearer).status_code == 200
    assert TestClient(app).patch(f"/api/v1/cards/{card_id}/stage",
                                 json={"stage": "Checks"}, headers=bearer).status_code == 200
    assert TestClient(app).patch(f"/api/v1/cards/{card_id}/stage",
                                 json={"stage": "Validation"}, headers=bearer).status_code == 403
    # ... while the human owner still can.
    assert stage(o, card_id, "Validation").status_code == 200
    assert TestClient(app).patch(f"/api/v1/cards/{card_id}/stage",
                                 json={"stage": "Done"}, headers=bearer).status_code == 403
    assert stage(o, card_id, "Done").status_code == 200


def test_agent_can_still_work_normally():
    o = owner()
    card_id = ready_card(o)
    agent, _, _ = agent_account(o)
    assert agent.post("/api/v1/cards",
                      json={"title": "Agent note card", "goal": "prove writes still work"}).status_code == 201
    assert agent.post(f"/api/v1/cards/{card_id}/comments", json={"text": "built it"}).status_code == 201
    assert stage(agent, card_id, "Building").status_code == 200


def test_humans_are_not_flagged_and_can_finish_their_own_work():
    o = owner()
    card_id = ready_card(o)
    assert o.get("/api/v1/auth/me").json()["is_agent"] is False
    assert stage(o, card_id, "Building").status_code == 200
    assert stage(o, card_id, "Checks").status_code == 200
    assert stage(o, card_id, "Validation").status_code == 200
    assert stage(o, card_id, "Done").status_code == 200
