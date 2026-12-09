# Test plan — Zero Magic (Days 7 and 41)

What is tested, at which level, and where the honest gaps are. Numbers are from 10 Dec 2026:
**521 backend tests** (zero network, ~200 s) and **9 Playwright browser checks** (2 run in CI).

## Levels

| Level | What runs | Where | What it proves |
|---|---|---|---|
| Pure domain | `tests/test_card_state_machine.py` | `app/domain/card_state.py` | Every legal/illegal stage pair, prerequisite gating, no I/O imports in the domain layer |
| Service + storage | `test_cards.py`, `test_projects.py`, `test_prds.py`, `test_knowledge.py`, `test_documents.py`, `test_persistent_workspace.py`, `test_team_boards.py` | `app/*` against a throwaway SQLite DB | CRUD, validation (422), stage refusals (409), ownership (403/404), SQLite persistence and FK-safe resets |
| AuthN/AuthZ | `test_api_tokens.py`, `test_register.py`, `test_persistent_workspace.py` | `app/auth.py` | Cookie and Bearer paths, cookie-admin-only mint/revoke, CSRF guards, role matrix |
| AI write law | `test_assistant_actions.py`, `test_agent_actions.py` | `app/assistant.py` | No board write without an account-bound, expiring preview → approval → idempotent receipt; injection sweeps |
| Model budget | `test_model_rate_limits.py` | `app/model_limit.py` | Budget charged before the provider call, shared across paid routes, free 4xx |
| Agent runner | `test_runner.py`, `test_worker.py`, `test_runner_api.py` | `app/runner.py`, `app/worker.py`, `app/runner_api.py` | Orchestration with fakes: no real git/opencode/GitHub. Turn cap, budget/timeout stops, park-on-failure, no re-pick, active-run guard, token scrubbing, inline sandbox policy + `--standalone`, launch authorization (202/403/404/409/503), retry path |
| End-to-end (browser) | `tests/browser/check_*.py` (9 checks, real Chromium; 2 run in CI) | the real frontend | Login without JS errors, Me inline reply, nav collapse (+RTL), Team boards create/edit/members/join-code, Agent runs panel + Run button state, board switching, personal triage pin+priority, the review queue's pass/send-back decision, boot resilience after a 500 |
| Reviewer agent | `test_reviewer.py` + `eval/day43` | `app/reviewer.py` | Per-criterion assembly, invented-criterion rejection, derived verdict, evidence bounded to the diff, CI aggregation (unknown never reads as green), admin-only trigger, board-scoped reads, reviewer comment identity |
| Security logging | `test_logging.py` | `app/observability.py` | JSON event lines, whitelisted fields (no secrets), login-failure and rate-limit events, agent-stage refusal |
| Live (manual, scripted) | throwaway cards on the real board + real GitHub | `app/worker.py`, `POST /runner/launch` | Ready → PR → Checks, resume on a human reply, planted-instruction refusal, deny-list A/B with a local canary |

## Rules the suite must keep

- **Zero network in pytest.** Model calls are mocked; `tests/conftest.py` selects a throwaway DB
  before any app import. Browser checks live outside collection on purpose (`check_*.py`).
- **Fixtures must not depend on the developer's `.env`.** (Learned 7 Dec: `RUNNER_AGENT_USER_ID`
  pointed at a bot that did not exist in the test DB and turned launch tests into 503s.)
- **Respect, never bypass, the security middleware** in tests (Origin/CSRF/content-type).
- Any new AI-writable operation adds a preview/receipt test, not just a happy-path test.

## Coverage map for the funnel

Spec → Ready: covered by card create/edit/validation tests and the spec docs.
Ready → Building → Checks: covered by the runner fakes **and** by live runs with real PRs.
Checks → Validation → Done: the **advisory reviewer** (`app/reviewer.py`) and the **review
queue** now cover this leg: per-criterion findings, CI status, and the human Pass/Send-back
decision with a note. The reviewer never moves a card and is never a gate; the stage machine
and the human merge on GitHub remain the control.
Conversation loop: covered by a fake-based resume test and a live resume; UI-triggered resume is
covered by `test_runner_api.py` launch/resume authorization tests.

## Known gaps (filed, not hidden)

1. **Reviewer evals are structural only** – the Day-43 eval measures the reviewer's contract
   (coverage, invented-criterion rejection, derived verdict, bounded evidence), not model
   quality; a model-quality eval needs live provider runs. The review is advisory until then.
2. **No generated-client type test** for the frontend contract beyond the CI cache-buster guard
   and the new OpenAPI drift check (see `docs/frontend-api-guide.md`).
3. **Only two browser checks run in CI** — `check_login_no_js_errors.py` and
   `check_boot_resilience.py` (one server + fresh DB per port). The other seven are local
   scripts because they need their own fresh DB and a longer live flow.
4. **No deployment test** beyond the CI Docker image build; Compose-over-HTTPS is unverified
   because no Docker host or public server is available.
5. **Persian RTL** is partial: the dir toggle exists, names now fold Arabic yeh/kaf to
   Persian (BUG-4), and the nav-collapse check covers RTL layout, but BUG-5
   (Vazirmatn/font + full sweep) is open.
6. Remaining small bugs: BUG-2/3/9/10/11/12 and the lone-surrogate-500 are fixed and
   locked by `tests/test_input_validation.py`; the rest of the hygiene batch
   (raw import-error text, `/docs` outside dev, scrypt cost) is in `docs/backlog.md`.

## Bug reports (Day 7 asks for three; these are real, with the fix that proved them)

- **BUG-A — Infinite retry loop:** a failed agent run left the card Ready, so the worker re-picked
  it every poll and burned quota. Fixed by parking in Building (`641e5cc`), with
  `test_failed_card_is_parked_and_not_repicked`.
- **BUG-B — Sandbox policy silently inert:** `opencode run` delegated to a background service that
  never saw `OPENCODE_CONFIG_CONTENT`; a planted `curl` reached the canary. Fixed with
  `--standalone` (`21d64ab`), with an A/B experiment and a regression test.
- **BUG-C — Retry was impossible:** `Building → Ready` was illegal in the stage machine, so the
  documented "move it back to Ready" could never happen. Found by the first UI click; fixed in
  `65ad34c` with an end-to-end retry test.
- **BUG-D — Nav collapse did nothing:** the Phase-1 stylesheet dropped `.nav-collapsed` /
  `#nav-open` rules. Caught by `check_nav_collapse.py`, fixed in `aca8178`.
