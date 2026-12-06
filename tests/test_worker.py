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
