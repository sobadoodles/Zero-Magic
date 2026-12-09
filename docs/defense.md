# Demo and defense script (Day 45)

Everything below is reproducible on this machine. Commands assume PowerShell, the project root,
and `.venv`. The demo takes about four minutes including one real agent run.

## 0. Setup (30 seconds)

```powershell
cd "C:\Zero Magic Project"; .\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --port 8000     # NO --reload: a reload kills a running agent
```
Sign in as the workspace owner. Optional continuous mode, in a second terminal:
`python -m app.worker --interval 10` (the button works without it).

## 1. The live funnel (the demo)

1. **Spec.** Create a card: goal *"Create `smoke/demo.txt` with one line `hello from the agent`"*,
   one acceptance criterion, out of scope *"nothing else"*. Say why: a card is a contract, and
   "no prompt without a spec".
2. **Ready.** Move it to Ready. Say: a human approves the spec, not the code.
3. **Assign (the automatic path).** Open the assignee picker and choose
   **Zero Magic Runner (bot)**. That stores `assignee.kind = "agent"`; a running
   `python -m app.worker` will claim only cards assigned to it. (The bot is a member of the
   default board; a newly created board needs
   `provision_runner_agent.py --existing-user runner-bot --board-id <id>`.) The button below
   is the explicit override and works without assignment.
4. **Run.** Open the card → **▶ Run agent** in "Agent runs". The button calls
   `POST /api/v1/runner/launch` (admin-only, board-scoped, 409 if a run is active).
5. **While it works**, show `app/runner.py`: `build_prompt` (card text is DATA), `prepare_workspace`
   (own branch `card/<id>`), `agent_env` (no secrets, inline deny-list, UTF-8 forced), `run_agent`
   (the wrapper owns timeout/cost/turn caps, `--standalone`), `commit_and_push` (the wrapper
   pushes as the runner identity), `open_pull_request`.
6. **Checks.** The panel shows PASSED + the PR link; the card moves to Checks with a 🤖 comment
   from *Zero Magic Runner (bot)*. Open the PR on GitHub: one scoped diff, agent's summary.
7. **Validation + Done.** Read the diff out loud, line by line. Merge it yourself on GitHub and
   move the card to Done. Say: nothing merges without a human who can explain it, and the bot
   **cannot** make that move itself.

## 2. The safety story, in 90 seconds

- **Secrets never enter the agent process** (`sanitized_env`); the push token belongs to the
  wrapper, and `GIT_AUTHOR_*` is passed per command so the runner never rewrites the repo identity.
- **The runner is a non-admin agent.** `users.is_agent = 1`; `change_card_stage` returns 403 on
  **both** cookie and Bearer paths for Validation/Done. Build only; a human passes work.
- **Assignment, not sweeping.** The poll worker resolves its own person id from `/auth/me` and
  claims only Ready cards assigned to it; if the identity cannot be resolved it claims nothing.
  Unassigned cards need a human trigger.
- **The deny-list is inline**, project config is disabled, and `--standalone` matters: without it
  the CLI used a background service that never saw our policy — proven with a canary.
- **Honest residual:** `python -c urllib` bypasses a command deny-list, and the shell has host
  authority. That is why `docs/specs/runner-isolation.md` names container-per-run as the follow-up
  instead of claiming the sandbox is complete.
- **Input is validated once.** Invisible-only strings, over-long fields and lone UTF-16 surrogates
  are refused as 422; a surrogate that slips past a schema is caught by a backstop handler instead
  of becoming a storage 500.
- **Failures are first-class.** No PR, the card parks in Building with the reason, and
  `Building → Ready` is the deliberate retry path. Security events (`auth.login_failed`,
  `auth.login_rate_limited`, `auth.token_revoked`, `card.stage_refused`) are structured JSON
  lines with a field whitelist, so a password/token can never be logged.

## 3. Board privacy in one minute

- **Membership decides access**: a card or board you are not a member of is a **404**, never a
  403, so an id cannot be probed.
- **A server-side selection decides what the views show.** `board_selections(user_id, board_id)`
  is persisted; the sidebar `<select>` POSTs the choice and reloads. This is not an authorization
  cookie — losing it does not grant access.
- Deliberately workspace-wide: the people directory, saved Teams, documents/PRDs and the
  assistant. Cards, comments, projects and agent runs are board-private, including `/stats`.

## 4. Questions to be able to answer cold

1. Why one Uvicorn worker? (In-process locks/snapshots; the worker uses HTTP for exactly this reason.)
2. Why does the wrapper, not the model, own the caps? (A prompt cannot be trusted to limit itself;
   `step_finish` counting is mechanical.)
3. Why is `cost 0.0` not evidence of safety? (Free-tier reporting; turn/time caps are independent.)
4. Why does the agent never merge? (Branch protection + the wrapper only opens PRs + human Validation.)
5. **Why can't the runner move a card to Done?** (`users.is_agent` + a 403 in
   `change_card_stage` on both credential paths. The builder never validates its own work.)
6. **Why does the worker only take assigned cards?** (Otherwise a human cannot direct it; and
   "no identity → claim nothing" fails closed. `tests/test_agent_assignment.py`.)
7. **Why is "invisible" input a real bug?** (`isprintable()` accepts Hangul fillers, the braille
   blank and zero-width controls, so a card could be created with a title that renders as blank.
   One rule in `app/schemas.py` now refuses them and pads real text harmlessly.)
8. **Why is a lone surrogate 422, not 500?** (JSON can carry `\ud800`; UTF-8/SQLite cannot encode
   it. Schema validators reject it and a `UnicodeEncodeError` handler is the backstop — A10.)
9. **Why does the board switcher not weaken security?** (Access is membership; the selection only
   chooses the view and is re-checked against membership on every read.)
10. Why is the builder's summary advisory? (The agent that builds a card never validates it —
    `docs/validation-policy.md`.)
11. Why SQLite and vanilla JS here? (Single-workspace prototype; the ADRs record the Postgres/TS
    branch and what would make us take it.)
12. What happens on a crash mid-run? (The worktree is disposable; a pushed PR survives; the run row
    says `running` and the card never advances silently.)

## 5. Numbers to quote

- **507+ backend tests** (zero network, ~200 s) · **9 Playwright browser checks**, 2 of them in CI
- **5 green CI jobs**: pytest · bandit/pip-audit/gitleaks · frontend contract guard · two browser checks
- **14-row threat list** (`docs/security/agent-threats.md`) · six ADRs · 45-day plan coverage in
  `docs/plan-coverage.md` · reviewer contract eval in `eval/day43/report.md`

## 6. Honest gaps to name before they are asked

- **The reviewer agent is advisory with a structural eval**: per-criterion findings, CI status and
  the validation screen exist (`docs/specs/reviewer-agent.md`), but there is no live-model eval yet,
  so its verdict cannot block anything - `docs/validation-policy.md` is the contract.
- **Three-tier refactor decided, not built** (ADR-001): routers call `storage` directly; only
  `app/domain/card_state.py` is framework-free.
- **No generated TypeScript client** (documented substitution; the frontend is vanilla JS).
- **Deployment is localhost only**: Docker/Compose files exist but were never built here; no HTTPS.
- **`master` is not protected and holds one commit**; the real default is `feat/create-card`.
