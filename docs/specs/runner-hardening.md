# Spec — Agent-runner hardening phases

Follow-on to `agent-runner.md` / `worker-and-deployment.md`. Orders the outstanding gaps
so each ships as a small, independently-testable change.

## P1 — Reliability: no infinite retry loop
**Bug:** a failed run leaves the card in `Ready`, and `worker.tick` returns every Ready card
each poll — so a card that fails is re-picked on the very next tick, forever, spending model
quota. (`cost 0.0` from the provider is *not* proof of no spend.)

**Decision:** a failed run now **parks** the card: move it `Ready → Building` (claimed but
incomplete — the funnel's "in progress" state) and post one comment with the failure reason.
A parked card is no longer `Ready`, so the worker won't re-grab it; a human reviews and drags
it back to `Ready` to retry. Runs on both boards (`LocalBoard` / `HttpBoard`). A failed run
still never opens a PR and never advances to `Checks`, and the `runner_runs` row stays
`failed` with its reason. This deliberately *changes* P2's earlier "failure leaves the board
untouched" contract; that test is updated to encode the new contract instead.

**Done when:** a failed run lands the card in `Building` with a failure comment; a subsequent
`worker.tick` does not re-pick it; a `Done` card still can't be moved (409, rolled back).

## P2 — Conversation loop (Day 40)
- Human reply on a card → resume the same agent run: `opencode run --session <session_id>`
  (id already stored on the run), in the same worktree, push a fixup, update the PR.
- Live run status on the card, backed by `GET /api/v1/runner/runs`.

## P3 — Identity & merge safety
- Turn on branch protection for `master` so the agent can push+PR but not merge.
- Dedicated bot GitHub account/token for `RUNNER_AGENT_TOKEN` (least privilege, not the owner).

## P4 — Enforced caps
- A real turn limit (the wrapper owns it; opencode has no `--max-turns`).
- `opencode.json` permissions deny-list so an injected card can't shell to the network.

## P5 — Isolation & docs
- Container-per-run, or an honest ADR recording worktree+env-stripping as the prototype
  substitute with container isolation as the follow-up.
- The Day-37 threat-list doc + one live "planted instruction" experiment.

## Hygiene (P1)
Close the leftover demo PR #6 and delete branch `card/1` on GitHub.
