"""Worker tests (P4 W2). FakeBoard + faked runner I/O — no HTTP, git, opencode or GitHub."""
from pathlib import Path

import pytest

from app import runner, worker
from app.runner import AgentResult, RunnerConfig, RunnerError

CFG = RunnerConfig(repo="sobadoodles/Zero-Magic", token="gh-secret", base="master")


class FakeBoard(runner.BoardClient):
    def __init__(self, cards):
        self.cards = {c["id"]: c for c in cards}
        self.runs = {}
        self.comments = {}

    def get_card(self, card_id):
        return self.cards.get(card_id)

    def list_ready(self):
        return [c for c in self.cards.values() if c.get("stage") == "Ready"]

    def record_run(self, row):
        self.runs[row["id"]] = dict(row)          # upsert by id

    def active_run_exists(self, card_id):
        return any(r["card_id"] == card_id and r["status"] == "running" for r in self.runs.values())

    def writeback(self, card_id, pr_url, summary, cost):
        self.cards[card_id]["stage"] = "Checks"   # state machine advanced

    def fail_card(self, card_id, reason):
        self.cards[card_id]["stage"] = "Building"  # parked: no longer in list_ready

    def get_runs(self, card_id):
        return sorted([r for r in self.runs.values() if r["card_id"] == card_id],
                      key=lambda r: r.get("created_at") or 0, reverse=True)

    def all_runs(self):
        return sorted(self.runs.values(), key=lambda r: r.get("created_at") or 0, reverse=True)

    def get_comments(self, card_id):
        return self.comments.get(card_id, [])

    def agent_user_id(self):
        return 99  # the agent's identity; any comment with a different user_id is "human"


def _fake_io(monkeypatch, ready=("https://github.com/o/r/pull/7", 7)):
    monkeypatch.setattr(runner, "prepare_workspace", lambda cid, cfg: Path("/tmp/w"))
    monkeypatch.setattr(runner, "run_agent",
                        lambda p, wt, cfg: AgentResult(status="passed", summary="done",
                                                       session_id="ses_1", cost=0.02))
    monkeypatch.setattr(runner, "commit_and_push", lambda wt, card, cfg: "sha-abc")
    monkeypatch.setattr(runner, "open_pull_request", lambda card, head, summary, cfg: ready)
    monkeypatch.setattr(runner, "remove_workspace", lambda wt: None)


def ready(cid):
    return {"id": cid, "title": f"card {cid}", "goal": "G", "acceptance_criteria": [],
            "out_of_scope": "", "stage": "Ready", "depends_on": []}


def test_tick_runs_a_ready_card_to_checks(monkeypatch):
    _fake_io(monkeypatch)
    board = FakeBoard([ready(1)])

    results = worker.tick(board, CFG, limit=1)

    assert results[0]["status"] == "passed" and results[0]["pr_url"] == "https://github.com/o/r/pull/7"
    assert board.cards[1]["stage"] == "Checks"
    final = next(r for r in board.runs.values() if r["status"] == "passed")
    assert final["card_id"] == 1 and final["pr_number"] == 7


def test_tick_respects_limit(monkeypatch):
    _fake_io(monkeypatch)
    board = FakeBoard([ready(1), ready(2)])

    results = worker.tick(board, CFG, limit=1)

    assert len(results) == 1
    assert sum(1 for c in board.cards.values() if c["stage"] == "Ready") == 1  # one left Ready


def test_tick_skips_failed_and_continues(monkeypatch):
    _fake_io(monkeypatch)
    def agent_for_two(p, wt, cfg):
        return AgentResult(status="failed", reason="timeout")
    # make only card 2 fail by switching the agent after the first success
    calls = {"n": 0}
    def agent(p, wt, cfg):
        calls["n"] += 1
        if calls["n"] == 2:
            return AgentResult(status="failed", reason="timeout")
        return AgentResult(status="passed", summary="ok", session_id="s", cost=0.0)
    monkeypatch.setattr(runner, "run_agent", agent)
    board = FakeBoard([ready(1), ready(2)])

    results = worker.tick(board, CFG, limit=5)

    statuses = sorted(r["status"] for r in results)
    assert statuses == ["failed", "passed"]


def test_tick_processes_only_ready():
    board = FakeBoard([{"id": 9, "stage": "Building", "title": "t", "goal": "g",
                        "acceptance_criteria": [], "out_of_scope": "", "depends_on": []}])
    assert worker.tick(board, CFG, limit=5) == []


def test_board_and_config_requires_token(monkeypatch):
    monkeypatch.delenv("RUNNER_AGENT_TOKEN", raising=False)
    with pytest.raises(RunnerError):
        worker.board_and_config()


def test_board_and_config_builds_http_board(monkeypatch):
    monkeypatch.setenv("RUNNER_AGENT_TOKEN", "tok")
    monkeypatch.setenv("RUNNER_API_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("GITHUB_TOKEN", "ghx")
    monkeypatch.setenv("GITHUB_REPO", "o/r")
    board, cfg = worker.board_and_config()
    assert isinstance(board, runner.HttpBoard)
    assert board.base == "http://127.0.0.1:8000" and cfg.repo == "o/r"


def test_httpboard_record_run_maps_id_to_run_id(monkeypatch):
    board = runner.HttpBoard("http://x", "tok")
    captured = {}
    monkeypatch.setattr(board, "_request",
                        lambda method, path, body=None: captured.update(m=method, p=path, b=body) or (201, {}))
    board.record_run({"id": "r1", "card_id": 3, "status": "passed"})
    assert captured["m"] == "POST" and captured["p"] == "/api/v1/runner/runs"
    assert captured["b"]["run_id"] == "r1" and "id" not in captured["b"]
    assert captured["b"]["status"] == "passed" and captured["b"]["card_id"] == 3


def test_failed_card_is_parked_and_not_repicked(monkeypatch):
    """P1 regression: a failing run used to leave the card in Ready, so the worker
    re-picked it every poll. Now fail_card parks it in Building, so it is not re-picked."""
    _fake_io(monkeypatch)
    monkeypatch.setattr(runner, "run_agent",
                        lambda p, wt, cfg: AgentResult(status="failed", reason="timeout"))
    board = FakeBoard([ready(1)])

    first = worker.tick(board, CFG, limit=1)
    assert first[0]["status"] == "failed"
    assert board.cards[1]["stage"] == "Building"

    # Second tick: the failed card is no longer Ready, so nothing to do.
    assert worker.tick(board, CFG, limit=1) == []


def test_worker_exposes_main_and_stopper():
    """Regression: P2 accidentally dropped `class _Stopper`, crashing `python -m app.worker`
    on startup with NameError. Guard the public entrypoints so it cannot silently vanish."""
    assert hasattr(worker, "_Stopper")
    assert callable(worker.main)
    stopper = worker._Stopper()
    assert stopper.stopped is False


# --- P2: conversation loop (resume on human reply) ------------------------------

def _iso(ts):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def _prior_run(card_id=1, session="ses_1"):
    return {"id": "old", "card_id": card_id, "session_id": session, "branch": f"card/{card_id}",
            "base": "master", "pr_url": "https://github.com/o/r/pull/5", "pr_number": 5,
            "status": "passed", "created_at": 90.0, "finished_at": 100.0, "cost": 0.01}


def test_resume_card_reuses_session_and_existing_pr(monkeypatch):
    seen = {}
    monkeypatch.setattr(runner, "prepare_resume_workspace", lambda cid, cfg: Path("/tmp/w"))
    def fake_agent(prompt, wt, cfg, session=None):
        seen["session"] = session
        return AgentResult(status="passed", summary="revised", session_id=session, cost=0.03)
    monkeypatch.setattr(runner, "run_agent", fake_agent)
    monkeypatch.setattr(runner, "commit_and_push", lambda wt, card, cfg: seen.setdefault("pushed", True) or "head2")
    board = FakeBoard([])
    board.runs["old"] = _prior_run()

    row = runner.resume_card(1, board, CFG, reply="please add tests")

    assert seen["session"] == "ses_1"               # resumed the same opencode session
    assert seen["pushed"] is True                    # pushed to the same branch (PR updates)
    assert row["status"] == "passed" and row["pr_number"] == 5 and row["pr_url"].endswith("/pull/5")
    assert board.runs[row["id"]]["session_id"] == "ses_1"   # new run recorded


def test_resume_card_without_prior_session_refuses():
    board = FakeBoard([])
    with pytest.raises(RunnerError):
        runner.resume_card(1, board, CFG, reply="hello")


def test_pending_replies_detects_human_after_run_not_agent():
    board = FakeBoard([])
    board.runs["old"] = _prior_run()
    board.comments[1] = [
        {"text": "agent summary", "user_id": 99, "created_at": _iso(110)},  # agent's own (skip)
        {"text": "please fix the failing test", "user_id": 7, "created_at": _iso(120)},  # human
    ]
    assert worker.pending_replies(board) == [(1, "please fix the failing test")]


def test_pending_replies_ignores_agent_only_and_older_comments():
    board = FakeBoard([])
    board.runs["old"] = _prior_run()
    board.comments[1] = [{"text": "agent note", "user_id": 99, "created_at": _iso(120)},
                         {"text": "old human", "user_id": 7, "created_at": _iso(50)}]  # before run
    assert worker.pending_replies(board) == []


def test_revision_tick_resumes_pending_reply(monkeypatch):
    called = []
    monkeypatch.setattr(runner, "resume_card",
                        lambda cid, board, cfg, reply: called.append((cid, reply)) or
                        {"card_id": cid, "status": "passed", "pr_url": "x"})
    board = FakeBoard([])
    board.runs["old"] = _prior_run()
    board.comments[1] = [{"text": "revise it", "user_id": 7, "created_at": _iso(120)}]

    worker.revision_tick(board, CFG, limit=1)

    assert called == [(1, "revise it")]
