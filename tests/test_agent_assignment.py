"""N-4: a card can be assigned to an agent, and the worker only takes its own.

The poll worker used to sweep every Ready card. Now only an explicit
`kind="agent"` assignment is claimable by that agent; unassigned and
human-assigned cards stay for a human (or an explicit in-app/`--card` run).
"""
import secrets
import time

from fastapi.testclient import TestClient

from app import runner, storage
from app.auth import digest
from app.main import app

PASSWORD = "test-passphrase-12345"


def setup_owner():
    c = TestClient(app)
    assert c.post("/api/v1/auth/setup",
                  json={"username": "owner", "password": PASSWORD,
                        "name": "Owner"}).status_code == 201
    return c


def make_agent(owner):
    person = owner.post("/api/v1/people", json={"name": "Builder", "skills": []}).json()
    invite = owner.post("/api/v1/auth/invitations", json={"person_id": person["id"]}).json()
    agent = TestClient(app)
    assert agent.post("/api/v1/auth/accept-invite",
                      json={"username": "builder", "password": PASSWORD,
                            "token": invite["token"]}).status_code == 201
    raw = secrets.token_urlsafe(32)
    now = time.time()
    with storage.connection() as db:
        db.execute("UPDATE users SET is_agent=1 WHERE username='builder'")
        uid = db.execute("SELECT id FROM users WHERE username='builder'").fetchone()["id"]
        db.execute("INSERT INTO api_tokens(token_hash,owner_id,label,created_at,expires_at) "
                   "VALUES (?,?,?,?,?)", (digest(raw), uid, "runner", now, now + 86400))
    return person["id"], uid, raw


def ready_card(owner, title):
    card = owner.post("/api/v1/cards", json={"title": title, "goal": "g"}).json()
    assert owner.patch(f"/api/v1/cards/{card['id']}/stage", json={"stage": "Ready"}).status_code == 200
    return card["id"]


def test_assigning_an_agent_is_marked_as_such_and_only_it_is_claimable():
    owner = setup_owner()
    agent_person, _, _ = make_agent(owner)
    owner_person = owner.get("/api/v1/auth/me").json()["person_id"]

    agent_card = ready_card(owner, "agent work")
    human_card = ready_card(owner, "human work")
    unassigned = ready_card(owner, "nobody yet")

    assigned = owner.patch(f"/api/v1/cards/{agent_card}/assignee",
                           json={"person_id": agent_person}).json()
    assert assigned["assignee"] == {"kind": "agent", "identifier": str(agent_person)}

    human = owner.patch(f"/api/v1/cards/{human_card}/assignee",
                        json={"person_id": owner_person}).json()
    assert human["assignee"] == {"kind": "human", "identifier": str(owner_person)}

    mine = runner.LocalBoard(agent_user={"person_id": agent_person}).list_ready()
    assert [c["id"] for c in mine] == [agent_card]
    assert unassigned not in {c["id"] for c in mine}

    # The operator CLI (no agent identity) is an explicit action and may still
    # take any Ready card; only the poll worker is assignment-driven.
    everything = runner.LocalBoard().list_ready()
    assert {c["id"] for c in everything} == {agent_card, human_card, unassigned}


def test_http_worker_claims_only_cards_assigned_to_its_person():
    board = runner.HttpBoard("http://x", "tok")
    cards = [
        {"id": 1, "stage": "Ready", "assignee": {"kind": "agent", "identifier": "42"}},
        {"id": 2, "stage": "Ready", "assignee": {"kind": "agent", "identifier": "99"}},
        {"id": 3, "stage": "Ready", "assignee": {"kind": "human", "identifier": "42"}},
        {"id": 4, "stage": "Ready"},
        {"id": 5, "stage": "Building", "assignee": {"kind": "agent", "identifier": "42"}},
    ]

    def fake_request(method, path, body=None):
        if path == "/api/v1/auth/me":
            return 200, {"id": 7, "person_id": 42, "is_agent": True}
        if path == "/api/v1/cards":
            return 200, cards
        raise AssertionError(path)

    board._request = fake_request
    assert [c["id"] for c in board.list_ready()] == [1]


def test_http_worker_fails_closed_when_identity_is_unresolved():
    board = runner.HttpBoard("http://x", "tok")
    board._request = lambda method, path, body=None: (200, [{"id": 1, "stage": "Ready"}]) \
        if path == "/api/v1/cards" else (401, {})
    assert board.list_ready() == []


def test_assigned_agent_id_ignores_humans_and_malformed_rows():
    assert runner.assigned_agent_id({"assignee": {"kind": "human", "identifier": "3"}}) is None
    assert runner.assigned_agent_id({"assignee": {"kind": "agent", "identifier": 3}}) == "3"
    assert runner.assigned_agent_id({"assignee": None}) is None
    assert runner.assigned_agent_id({}) is None
