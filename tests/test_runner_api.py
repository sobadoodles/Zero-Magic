"""Runner API router tests — server-side run record + board scoping (P4 W1a).

Uses the real app via TestClient against the throwaway DB; no runner subprocess.
"""
import time

import pytest
from fastapi.testclient import TestClient

from app.main import app

PASS = "test-passphrase-12345"


def owner():
    c = TestClient(app)
    assert c.post("/api/v1/auth/setup",
                  json={"username": "owner", "password": PASS, "name": "Saba"}).status_code == 201
    return c


def new_card(c):
    return c.post("/api/v1/cards", json={"title": "Run me", "goal": "G"}).json()["id"]


def body(card_id, **over):
    b = {"run_id": "run-1", "card_id": card_id, "status": "passed",
         "pr_url": "https://github.com/o/r/pull/1", "pr_number": 1, "session_id": "ses_1",
         "cost": 0.01, "created_at": time.time(), "finished_at": time.time(),
         "log": "traceback leaked C:\\srv\\zero-magic\\data\\cache.bin"}
    b.update(over)
    return b


def test_owner_records_and_lists_run():
    c = owner()
    cid = new_card(c)
    assert c.post("/api/v1/runner/runs", json=body(cid)).status_code == 201
    runs = c.get(f"/api/v1/runner/runs?card_id={cid}").json()["runs"]
    assert len(runs) == 1
    assert runs[0]["status"] == "passed" and runs[0]["pr_number"] == 1
    assert runs[0]["log"] is not None  # admin sees the triage log


def test_anonymous_cannot_record():
    c = owner()
    cid = new_card(c)
    anon = TestClient(app)
    assert anon.post("/api/v1/runner/runs", json=body(cid)).status_code == 401
    assert anon.get(f"/api/v1/runner/runs?card_id={cid}").status_code == 401


def test_unknown_card_is_404_not_403():
    c = owner()
    assert c.post("/api/v1/runner/runs", json=body(999999, run_id="r2")).status_code == 404


def test_invalid_status_rejected():
    c = owner()
    cid = new_card(c)
    assert c.post("/api/v1/runner/runs", json=body(cid, run_id="r3", status="weird")).status_code == 422


def test_upsert_same_run_id_updates_state():
    c = owner()
    cid = new_card(c)
    c.post("/api/v1/runner/runs", json=body(cid, run_id="r4", status="running"))
    c.post("/api/v1/runner/runs", json=body(cid, run_id="r4", status="passed"))
    runs = c.get(f"/api/v1/runner/runs?card_id={cid}").json()["runs"]
    assert len(runs) == 1 and runs[0]["status"] == "passed"  # INSERT OR REPLACE by id


def test_list_without_card_returns_caller_board_runs():
    c = owner()
    cid = new_card(c)
    c.post("/api/v1/runner/runs", json=body(cid, run_id="r5"))
    runs = c.get("/api/v1/runner/runs").json()["runs"]
    assert any(r["id"] == "r5" for r in runs)


# --- in-app launch (the site's "Run agent" button) ------------------------------

from app import runner, runner_api  # noqa: E402
from app.runner import RunnerError  # noqa: E402


@pytest.fixture
def launched(monkeypatch):
    """No real agent, no real thread: run_card is recorded and the thread runs inline."""
    calls = []

    class InlineThread:
        def __init__(self, target=None, args=(), daemon=None, **kw):
            self._target, self._args = target, args

        def start(self):
            self._target(*self._args)

    monkeypatch.setattr(runner_api.threading, "Thread", InlineThread)
    # Stub the environment-dependent halves too: a developer .env may point
    # RUNNER_AGENT_USER_ID at a bot that does not exist in the throwaway test DB
    # (and GITHUB_TOKEN may be absent), neither of which is what these tests assert.
    monkeypatch.setattr(runner, "config", lambda: runner.RunnerConfig(repo="o/r", token="t"))
    monkeypatch.setattr(runner, "resolve_agent_user", lambda: {"id": 1, "username": "owner", "is_admin": True})
    monkeypatch.setattr(runner, "run_card",
                        lambda card_id, cfg=None, board=None: calls.append(card_id) or {"status": "passed"})
    return calls


def ready(c):
    cid = new_card(c)
    assert c.patch(f"/api/v1/cards/{cid}/stage", json={"stage": "Ready"}).status_code == 200
    return cid


def test_launch_starts_a_run_for_a_ready_card(launched):
    c = owner()
    cid = ready(c)
    r = c.post("/api/v1/runner/launch", json={"card_id": cid})
    assert r.status_code == 202, r.text
    assert r.json()["status"] == "running"
    assert launched == [cid]


def test_launch_requires_ready_stage(launched):
    c = owner()
    cid = new_card(c)  # Spec
    r = c.post("/api/v1/runner/launch", json={"card_id": cid})
    assert r.status_code == 409 and "Ready" in r.json()["detail"]
    assert launched == []


def test_launch_unknown_card_is_404_and_anonymous_is_401(launched):
    c = owner()
    assert c.post("/api/v1/runner/launch", json={"card_id": 999999}).status_code == 404
    assert TestClient(app).post("/api/v1/runner/launch", json={"card_id": 1}).status_code == 401


def test_launch_rejects_a_card_with_an_active_run(launched):
    c = owner()
    cid = ready(c)
    c.post("/api/v1/runner/runs", json=body(cid, run_id="live", status="running"))
    r = c.post("/api/v1/runner/launch", json={"card_id": cid})
    assert r.status_code == 409 and "already in progress" in r.json()["detail"]
    assert launched == []


def test_launch_reports_503_when_the_server_is_not_configured(launched, monkeypatch):
    c = owner()
    cid = ready(c)
    monkeypatch.setattr(runner, "config",
                        lambda: (_ for _ in ()).throw(RunnerError("push", "GITHUB_TOKEN is not set")))
    r = c.post("/api/v1/runner/launch", json={"card_id": cid})
    assert r.status_code == 503 and "not configured" in r.json()["detail"]
    assert launched == []


def test_a_parked_failed_card_can_be_sent_back_to_ready_and_retried(launched):
    """The UI retry exposed that Building -> Ready used to be illegal, so a failed
    (parked) card could never actually be re-run despite the P1 comment saying so."""
    c = owner()
    cid = ready(c)
    assert c.patch(f"/api/v1/cards/{cid}/stage", json={"stage": "Building"}).status_code == 200
    retry = c.patch(f"/api/v1/cards/{cid}/stage", json={"stage": "Ready"})
    assert retry.status_code == 200, retry.text
    assert c.post("/api/v1/runner/launch", json={"card_id": cid}).status_code == 202
    assert launched == [cid]


def test_launch_is_admin_only(launched):
    c = owner()
    cid = ready(c)
    person = c.post("/api/v1/people", json={"name": "Mina", "skills": ["Testing"]}).json()
    invite = c.post("/api/v1/auth/invitations", json={"person_id": person["id"]}).json()
    m = TestClient(app)
    assert m.post("/api/v1/auth/accept-invite",
                  json={"username": "mina", "password": PASS, "token": invite["token"]}).status_code == 201
    r = m.post("/api/v1/runner/launch", json={"card_id": cid})
    assert r.status_code == 403, r.text
    assert launched == []

