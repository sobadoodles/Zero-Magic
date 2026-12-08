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
3. **Run.** Open the card → **▶ Run agent** in "Agent runs". The button calls
   `POST /api/v1/runner/launch` (admin-only, board-scoped, 409 if a run is active).
4. **While it works**, show `app/runner.py`: `build_prompt` (card text is DATA), `prepare_workspace`
   (own branch `card/<id>`), `agent_env` (no secrets, inline deny-list), `run_agent` (the wrapper
   owns timeout/cost/turn caps, `--standalone`), `commit_and_push` (the wrapper pushes, not the
   agent), `open_pull_request`.
5. **Checks.** The panel shows PASSED + the PR link; the card moves to Checks with a 🤖 comment
   from *Zero Magic Runner (bot)*. Open the PR on GitHub: one scoped diff, agent's summary.
6. **Validation + Done.** Read the diff out loud, line by line. Merge it yourself on GitHub and
   move the card to Done. Say: nothing merges without a human who can explain it.
7. **Conversation.** Add a comment asking for a change and send it back to the agent: the same
   opencode session resumes and pushes a second commit to the **same** PR.

## 2. The safety story, in 60 seconds

- Secrets never enter the agent process (`sanitized_env`); the push token belongs to the wrapper.
- The deny-list is delivered inline, with project config disabled, and `--standalone` matters:
  without it the CLI used a background service that never saw our policy — proven with a canary.
- **Honest residual:** `python -c urllib` bypasses a command deny-list, and the shell has host
  authority. That is why `docs/specs/runner-isolation.md` names container-per-run as the follow-up
  instead of claiming the sandbox is complete.
- Failure is a first-class state: no PR, the card parks in Building with the reason, and
  `Building → Ready` is the deliberate retry path.

## 3. Questions to be able to answer cold

1. Why one Uvicorn worker? (In-process locks/snapshots; the worker uses HTTP for exactly this reason.)
2. Why does the wrapper, not the model, own the caps? (A prompt cannot be trusted to limit itself;
   `step_finish` counting is mechanical.)
3. Why is `cost 0.0` not evidence of safety? (Free-tier reporting; turn/time caps are independent.)
4. Why does the agent never merge? (Branch protection + the wrapper only opens PRs + human Validation.)
5. Why is the builder's summary advisory? (The agent that builds a card never validates it —
   `docs/validation-policy.md`.)
6. Why SQLite and vanilla JS here? (Single-workspace prototype; the ADRs record the Postgres/TS
   branch and what would make us take it.)
7. What happens on a crash mid-run? (The worktree is disposable; a pushed PR survives; the run row
   says `running` and the card never advances silently.)

## 4. Numbers to quote

455 backend tests (zero network) · 5 browser checks · 3 green CI jobs · 14-row threat list ·
45-day plan coverage in `docs/plan-coverage.md`.
