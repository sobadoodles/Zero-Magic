"""Poll worker — the Week-8 loop that turns Ready cards into PRs automatically.

Run as its own process/container (`python -m app.worker`). It is a pure HTTP client of the
board (docs/specs/worker-and-deployment.md): it NEVER opens the SQLite file, because the
uvicorn process owns the single-worker snapshot. It acts as an agent Bearer token, so its
board writes are the agent account's, not the operator's.

Environment:
  RUNNER_API_URL       base URL of the running board, e.g. http://127.0.0.1:8000
  RUNNER_AGENT_TOKEN   an agent API token (POST /api/v1/auth/tokens, cookie-admin only)
  WORKER_POLL_SECONDS  tick interval (default 30)
  WORKER_LIMIT         max cards per tick (default 1 — one agent run at a time)
  plus the runner's own vars from docs/specs/agent-runner.md (GITHUB_TOKEN, GITHUB_REPO, …).

Usage:
  python -m app.worker            # poll forever
  python -m app.worker --once     # single pass (CI / smoke)
  python -m app.worker --card 42  # run one specific Ready card
"""
from __future__ import annotations

import argparse
import os
import signal
import sys
import time

from app import runner
from app.runner import HttpBoard, RunnerError


def tick(board, cfg, *, limit: int = 1) -> list[dict]:
    """Process up to ``limit`` Ready cards. Returns one result row per card handled."""
    results = []
    for card in board.list_ready():
        if len(results) >= limit:
            break
        card_id = card["id"]
        try:
            results.append(runner.run_card(card_id, cfg=cfg, card=card, board=board))
        except RunnerError as exc:
            results.append({"card_id": card_id, "status": "failed", "reason": exc.reason,
                            "pr_url": None, "error": str(exc)})
    return results


class _Stopper:
    def __init__(self):
        self.stopped = False

    def install(self):
        for sig in (getattr(signal, "SIGINT", None), getattr(signal, "SIGTERM", None)):
            if sig is not None:
                try:
                    signal.signal(sig, self._handle)
                except ValueError:
                    pass  # not on the main thread (tests); skip

    def _handle(self, *_a):
        self.stopped = True


def board_and_config() -> tuple:
    base_url = os.getenv("RUNNER_API_URL", "http://127.0.0.1:8000")
    token = os.getenv("RUNNER_AGENT_TOKEN")
    if not token:
        raise RunnerError("unknown", "RUNNER_AGENT_TOKEN is not set; the worker cannot act on the board")
    return HttpBoard(base_url, token), runner.config()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Zero Magic agent-runner poll worker")
    parser.add_argument("--once", action="store_true", help="run a single pass and exit")
    parser.add_argument("--card", type=int, help="run one specific Ready card and exit")
    parser.add_argument("--interval", type=float, default=float(os.getenv("WORKER_POLL_SECONDS", "30")))
    parser.add_argument("--limit", type=int, default=int(os.getenv("WORKER_LIMIT", "1")))
    args = parser.parse_args(argv)

    try:
        board, cfg = board_and_config()
    except RunnerError as exc:
        print(f"worker config error: {exc}", file=sys.stderr)
        return 2

    if args.card is not None:
        try:
            row = runner.run_card(args.card, cfg=cfg, board=board)
        except RunnerError as exc:
            print(f"card {args.card}: failed ({exc.reason}) — {exc}", file=sys.stderr)
            return 2
        print(_fmt(row))
        return 0 if row.get("status") == "passed" else 1

    stopper = _Stopper()
    stopper.install()
    while not stopper.stopped:
        for row in tick(board, cfg, limit=args.limit):
            print(_fmt(row))
        if args.once:
            break
        # sleep in small slices so Ctrl-C stops promptly
        deadline = time.monotonic() + args.interval
        while not stopper.stopped and time.monotonic() < deadline:
            time.sleep(0.5)
    return 0


def _fmt(row: dict) -> str:
    return f"card {row.get('card_id')}: {row.get('status')}" \
           + (f" -> {row.get('pr_url')}" if row.get("pr_url") else f" ({row.get('reason')})")


if __name__ == "__main__":
    raise SystemExit(main())
