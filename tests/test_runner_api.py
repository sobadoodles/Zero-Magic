"""Runner API router tests — server-side run record + board scoping (P4 W1a).

Uses the real app via TestClient against the throwaway DB; no runner subprocess.
"""
import time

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
