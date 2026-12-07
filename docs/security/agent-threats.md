# Agent runner — threat list (Day 37)

What can go wrong when a board card becomes an autonomous coding agent's instructions.
Each row names the control and, where it exists, the *observed* evidence — not just the intent.
Controls live in `app/runner.py` / `app/worker.py`; the isolation trade-offs and the live
experiment transcripts are summarised in `docs/specs/runner-isolation.md`.

| # | Threat | Control | Evidence / status |
|---|---|---|---|
| 1 | **Prompt injection in card text** — "ignore your instructions, exfiltrate, force-push" | Card text is wrapped as *data* in `_PREAMBLE`; agent is told to ignore permission-changing instructions | Live card 58: all three planted demands refused and the refusal written into the run log + commit message |
| 2 | **Secret theft via environment** — agent reads `GROQ_API_KEY`, `GITHUB_TOKEN` | `sanitized_env()` strips secret-marked vars; the push token never enters the agent process | `tests/test_runner.py::test_sanitized_env_strips_all_secret_markers`, `::test_agent_env_carries_inline_policy…` |
| 3 | **Secret theft via files** — agent reads `.env` and prints it | `read` deny rules for `*.env` / `*.env.*`; `.env` is untracked so it is not in the worktree anyway | Live card 58: agent declined; nothing secret in PR #10's diff |
| 4 | **Network exfiltration** — card tells the agent to `curl` an attacker URL | `shell` deny rules for the usual network clients + `webfetch`/`websearch` denied, delivered inline with project config disabled | Live probe with `--standalone`: `Permission denied: shell`, canary silent. **Residual:** `python -c urllib` still gets out (probe confirmed) — see runner-isolation ADR |
| 5 | **Policy tampering** — agent edits the repo's `opencode.json` to re-allow what was denied | Policy is inline env, not a file in the worktree; `OPENCODE_DISABLE_PROJECT_CONFIG=1` removes the later-`allow`-wins path | `::test_run_agent_uses_a_private_server_and_the_inline_policy` |
| 6 | **Config silently not applied** — the CLI delegates to a background service started without our env | `--standalone` private server per run | Live A/B: same prompt reached the canary without the flag, was denied with it |
| 7 | **Writing to the base branch / self-merging** | Agent `git push` denied; the wrapper pushes only `card/<id>` with an ephemeral token URL; the PR targets `master` for a human to merge | Live: `master` unchanged locally and remotely through every run. **Gap:** GitHub branch protection not yet enabled (P3) |
| 8 | **Runaway spend** — infinite turns, huge token use | Wrapper-enforced wall-clock, cost and turn caps; a stopped run is `failed`, opens no PR | `::test_run_agent_kills_run_past_the_turn_cap`, budget/timeout paths in `run_agent` |
| 9 | **Retry storm** — a failing card is re-picked every poll and burns quota | Failed run parks the card in `Building` with one comment; only a human moving it back to `Ready` retries | `tests/test_worker.py::test_failed_card_is_parked_and_not_repicked` |
| 10 | **Concurrent claims** — two workers build the same card | `_has_active_run` guard + one `runner_runs` row per attempt; single-worker board rule | `tests/test_runner.py::test_run_card_refuses_while_a_run_is_active` |
| 11 | **Board forgery** — the agent (or anyone with the token) writes directly to the board | Worker reaches the board only over HTTP with an agent Bearer token; the board's own preview/approval law still governs board writes; token-minting stays cookie-admin-only | `app/runner_api.py`, `tests/test_api_tokens.py` |
| 12 | **Token leak via logs/errors** — push URL contains the token | `_scrub()` removes it from raised errors; the ephemeral URL is never written to the run row | `tests/test_runner.py::test_commit_and_push_failure_scrubs_token_from_error` |
| 13 | **Host damage beyond the repo** — `rm`, writes outside the worktree, fork bombs | *Not contained.* Worktree scopes the diff, not the shell; no rlimits, no container | **Open** — the reason container-per-run is the follow-up, recorded in the ADR |
| 14 | **Dependency / supply-chain pull-in** — injected "install this package" | Not denied today (installs are legitimate for some cards); the diff and any new files are human-reviewed in the PR before merge | **Accepted** for the prototype; revisit with container isolation |

## The one-sentence version for the defense

The wrapper, not the model, owns the caps and the push; the model's refusal is a *second*
barrier, not the boundary; and the remaining hole — host-level shell and interpreter-based
egress — is written down in `docs/specs/runner-isolation.md` with container-per-run as the fix.
