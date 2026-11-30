"""Per-account model budget and per-user proposal cap (recheck report BUG-7 /
OWASP A06:2025 Insecure Design: 30 back-to-back asks cost 30 provider calls,
and 199 previews from one member locked the owner out of previews).

Model calls are mocked; these tests assert the *budget arithmetic*, not any
provider behavior.
"""
import json
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import app.model_limit as model_limit
from app import assistant, storage
from app.main import app

PASSWORD = "test-passphrase-12345"


@pytest.fixture(autouse=True)
def reset():
    with storage.lock, storage.connection() as db:
        for table in ("card_events", "alerts", "comment_reads", "board_members", "team_boards", "audit_log", "api_tokens", "sessions", "invitations", "users",
                      "login_attempts", "model_calls", "prd_generation_requests",
                      "prd_revisions", "prds", "proposals", "comments", "cards",
                      "people", "projects", "counters"):
            db.execute(f"DELETE FROM {table}")
    for data in (storage.cards, storage.people, storage.comments,
                 storage.proposals, storage.projects):
        data.clear()
    yield


def owner():
    client = TestClient(app)
    r = client.post("/api/v1/auth/setup", json={"username": "owner",
                    "password": PASSWORD, "name": "Saba"})
    assert r.status_code == 201, r.text
    return client


def member(client):
    person = client.post("/api/v1/people", json={'name': 'Mina', 'skills': ['QA']}).json()
    invite = client.post("/api/v1/auth/invitations", json={'person_id': person['id']}).json()
    second = TestClient(app)
    accepted = second.post("/api/v1/auth/accept-invite",
                           json={"username": "mina", "password": PASSWORD,
                                 "token": invite["token"]})
    assert accepted.status_code == 201
    return second


def counted_model(monkeypatch):
    calls = []
    monkeypatch.setattr(assistant, "ask_model",
                        lambda messages, **kwargs: calls.append(1) or
                        {"message": "A calm discussion answer.", "model": "mock"})
    return calls


def chat(client):
    return client.post("/api/v1/assistant/chat", json={
        "conversation_id": str(uuid4()), "mode": "discuss",
        "messages": [{"role": "user", "content": "What is due tomorrow?"}]})


def plan_preview(client, monkeypatch):
    monkeypatch.setattr(assistant, "ask_model", lambda messages, **kwargs: {
        "message": json.dumps({"cards": [{"title": "Seed the board", "goal": "Demo data",
                                         "acceptance_criteria": ["People exist"],
                                         "out_of_scope": ""}]}), "model": "mock"})
    return client.post("/api/v1/assistant/chat", json={
        "conversation_id": str(uuid4()), "mode": "plan",
        "messages": [{"role": "user", "content": "Plan it."}],
        "target_card_ids": []})


# --- the rolling budget -------------------------------------------------------

def test_chat_budget_is_enforced_and_the_model_is_not_spend(monkeypatch):
    client = owner()
    calls = counted_model(monkeypatch)
    limit = model_limit.MODEL_CALLS_PER_MINUTE
    for _ in range(limit):
        assert chat(client).status_code == 200
    denied = chat(client)
    assert denied.status_code == 429 and "per minute per account" in denied.json()["detail"]
    # The guard must fire BEFORE the provider call: no spend past the budget.
    assert len(calls) == limit


def test_budget_rolls_over(monkeypatch):
    client = owner()
    counted_model(monkeypatch)
    limit = model_limit.MODEL_CALLS_PER_MINUTE
    for _ in range(limit):
        assert chat(client).status_code == 200
    assert chat(client).status_code == 429
    with storage.connection() as db:
        db.execute("UPDATE model_calls SET started_at=?", (time.time() - 61,))
    assert chat(client).status_code == 200


def test_budget_is_per_account_not_shared(monkeypatch):
    client = owner()
    counted_model(monkeypatch)
    for _ in range(model_limit.MODEL_CALLS_PER_MINUTE + 2):
        chat(client)
    assert chat(client).status_code == 429
    mina = member(client)
    # BUG-7's core complaint: one member's spend must not gate everyone.
    assert chat(mina).status_code == 200


def test_routes_share_one_budget_so_switching_routes_is_not_an_escape(monkeypatch):
    client = owner()
    counted_model(monkeypatch)
    def fake_ask(messages, response_model):
        return {"model": "sim", "parsed": response_model.model_validate(
            {"found": True, "answer": "It fires one day before [K1].", "citations": ["K1"]})}
    monkeypatch.setattr("app.document_qa.ask_structured", fake_ask)
    client.post("/api/v1/knowledge", json={"documents": [{
        "source_name": "rules.pdf", "format": "pdf", "page_count": 1,
        "chunks": [{"page": 1, "heading": None, "text": "Reminder fires one day before."}]}]})

    limit = model_limit.MODEL_CALLS_PER_MINUTE
    for n in range(limit - 1):  # chat ×19, ask ×1 = 20 spent
        assert chat(client).status_code == 200
    asked = client.post("/api/v1/knowledge/ask", json={"question": "reminder"})
    assert asked.status_code == 200, asked.text
    assert chat(client).status_code == 429      # even on the cheaper-looking route
    assert client.post("/api/v1/knowledge/ask",
                       json={"question": "reminder"}).status_code == 429


def test_denied_and_invalid_requests_do_not_cost_budget(monkeypatch):
    client = owner()
    counted_model(monkeypatch)
    # 422 before the reserve (last message must be from the user):
    assert client.post("/api/v1/assistant/chat", json={
        "conversation_id": str(uuid4()), "mode": "discuss",
        "messages": [{"role": "assistant", "content": "hi"}]}).status_code == 422
    # Anonymous: middleware/auth refuses before any spend:
    anon = TestClient(app)
    assert chat(anon).status_code == 401
    with storage.connection() as db:
        assert db.execute("SELECT count(*) FROM model_calls").fetchone()[0] == 0


# --- the per-user proposal cap (BUG-7) ----------------------------------------

def test_preview_cap_is_per_user(monkeypatch):
    monkeypatch.setattr(assistant, "MAX_PROPOSALS", 2)
    client = owner()
    counted_model(monkeypatch)
    mina = member(client)
    assert plan_preview(mina, monkeypatch).status_code == 200
    assert plan_preview(mina, monkeypatch).status_code == 200
    blocked = plan_preview(mina, monkeypatch)
    assert blocked.status_code == 429 and "pending previews" in blocked.json()["detail"]
    # The owner is NOT locked out by the member filling their own cap —
    # this exact probe returned 429 under the old shared MAX_PROPOSALS=200.
    assert plan_preview(client, monkeypatch).status_code == 200
