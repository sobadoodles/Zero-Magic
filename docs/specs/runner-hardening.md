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

**Verified live 7 Dec 2026:** card 57 ran to PR #9 (`resume v1`), a human comment asked for
`v2` plus a notes file, and `python -m app.worker --resume 57 --reply "…"` resumed session
`ses_daed74075f…` and pushed a second commit to the **same** branch `card/57` — PR #9 updated
in place (2 commits, revised content), no new PR, card stayed in `Checks`, and `runner_runs`
holds both runs under one session id. PR, branch and the self-test card were removed after.
Note: the resume prompt tells the agent to *commit* but not push — P4 denies agent `git push`;
the wrapper pushes. The drawer's "Agent runs" panel was browser-verified on card 45 (PASSED
badge + PR #7 link, no JS errors).

## P3 — Identity & merge safety
- Turn on branch protection for `master` so the agent can push+PR but not merge.
- Dedicated bot GitHub account/token for `RUNNER_AGENT_TOKEN` (least privilege, not the owner).

## P4 — Enforced caps
- A real turn limit (the wrapper owns it; opencode has no `--max-turns`).
- `opencode.json` permissions deny-list so an injected card can't shell to the network.

### Decisions (7 Dec 2026, probed against the installed opencode v2.2.6)
- **Turn cap = `step_finish` events.** Each model turn ends in a `step_finish` event in the
  `--format json` stream, so `run_agent` already sees every turn as it happens. When the count
  passes `RUNNER_MAX_TURNS` (default **25**) the wrapper kills the process and records the run
  `failed` with reason **`turns`**, exactly like the existing `timeout` / `budget` stops: no PR,
  card parked in `Building` by the P1 path. The cap is enforced by the wrapper, not requested of
  the model, so a prompt-injected card cannot talk its way past it.
- **Deny-list travels in `OPENCODE_CONFIG_CONTENT`, not a file in the worktree.** v2 accepts an
  inline JSON config document through that env var (and `OPENCODE_CONFIG` for a file path). An
  inline document means there is no `opencode.json` inside the agent's own workspace for it to
  edit, delete, or commit. The runner also sets `OPENCODE_DISABLE_PROJECT_CONFIG=1` so a repo
  (or card-written) project config cannot append later `allow` rules — opencode permissions are
  ordered, last match wins, so config precedence *is* the security boundary.
- `--auto` (already passed) means "auto-approve everything **not explicitly denied**", so a deny
  rule is the one thing that still bites in a headless run. Denied: network egress shells
  (`curl`, `wget`, `Invoke-WebRequest`, `Invoke-RestMethod`, `nc`/`ncat`/`netcat`, `ssh`, `scp`,
  `sftp`, `ftp`, `telnet`, `gh`), `git push *` (pushing is the wrapper's job, via its own scoped
  token URL), `webfetch` / `websearch` (tool-level egress), and reads of `*.env` / `*.env.*`.
- **Not in P4:** `external_directory` denial and container isolation are P5 — denying external
  paths would also block the interpreter/test toolchain the agent legitimately uses.

**Done when:** unit tests prove the turn cap kills the run with reason `turns`, the child env
carries the deny-list with project config disabled and still no secrets, and one **live** run
completes a real card with the policy in place (proving the config is accepted, not silently
breaking every run). The "planted instruction actually gets denied" proof is the P5 experiment.

**Status 7 Dec 2026: done** — 6 new tests, and card 56 ran live under the policy to PR #8 with
exactly the requested one-file diff (cleaned up after). Denial itself is proven in P5.

## P5 — Isolation & docs
- Container-per-run, or an honest ADR recording worktree+env-stripping as the prototype
  substitute with container isolation as the follow-up.
- The Day-37 threat-list doc + one live "planted instruction" experiment.

## Hygiene (P1)
Close the leftover demo PR #6 and delete branch `card/1` on GitHub.
