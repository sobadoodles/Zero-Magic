# Internship plan vs the build (7 Dec 2026)

Source: `Zero Magic Internship Plan.html` (45 days, 100-point capstone rubric).
Status legend: **âœ…** built and verified آ· **ًںں،** partially there / evidence to finish آ·
**ًں”¶** deliberate deviation, documented آ· **â¬œ** not done.

Two **structural substitutions** to say out loud in the defense, both pre-existing decisions:
**GitHub + opencode** instead of Gitea + Claude Code/`tea`, and **SQLite + vanilla-JS SPA**
instead of PostgreSQL + Vue 3/TypeScript. Everything below is scored against the *intent* of
the deliverable, with the deviation named where it costs rubric points.

## Weeks 1â€“2 â€” Git, agents, cards API

| Day | Deliverable | Status | Evidence / gap |
|---|---|---|---|
| 1 | Repo, 8+ commits, a revert, a pull | âœ… (GitHub) | Long conventional-commit history on `sobadoodles/Zero-Magic` |
| 2 | Merged PR with a hand-resolved conflict + stash | ًںں، | Six-branch integration `398a46c` reconciled real drift; the stash anecdote is yours to tell |
| 3 | `architecture.md`: lifecycle, endpoints, stages | âœ… | `architecture.md`, `PROJECT-KNOWLEDGE.md` (55 ops) |
| 4 | OWASP checklist | âœ… | `architecture.md` "Security â€” OWASP Top 10 applied", mapped to the 2025 list |
| 5 | Both rules files + spec-driven changes + tool note | âœ… | `AGENTS.md`, `CLAUDE.md`, `SKILLS.md`, `docs/specs/*` |
| 6 | Reviewed card specs | âœ… | `docs/specs/create-card.md`, `comments.md`, `agent-runner.md` |
| 7 | Test plan + three bug reports | ًںں، | BUG-1â€¦12 in `docs/backlog.md`; **no standalone test-plan doc** (shared with Day 41) |
| 8 | Two written reviews + committed checklist | ًںں، | `docs/specs/review-checklist.md`; written PR reviews still thin |
| 9 | Cards API: `/docs`, 422, 409, reviewed PR | âœ… | `app/cards.py`, `app/domain/card_state.py`; PR #1 is open, not merged |
| 10 | Green suite, comments + assignment test-first | âœ… | 507 backend tests, zero network |
| 11 | One-page "how an LLM works" + token/cost table | ًںں، | Cost data is tracked per run; the explainer page is not its own doc |
| 12 | Two-model fallback script + comparison + similarity ranking | âœ… | `scripts/try_model.py`, `MODELS` fallback in `app/llm.py`, `scripts/search_semantic.py`; near-duplicate card search `app/card_similarity.py` + `scripts/card_similarity_threshold.py` (`docs/card-similarity.md`) |
| 13 | <150-line agent that explains a failing test | ًںں، | `app/assistant.py` is far bigger; no minimal teaching agent |
| 14 | PRD â†’ typed draft cards in Spec | âœ… | `app/prds.py`, `docs/specs/prd-breakdown.md` |
| 15 | Breakdown eval report, before/after | ًںں، | Only `eval/day19/` exists â€” **no Day-15 breakdown eval report** |
| 16 | Ingestion â†’ clean labelled chunks | âœ… | `scripts/ingest_documents.py`, `app/documents.py` |
| 17 | CLI answerer with citations + observed failures | âœ… | `scripts/answer_questions.py` |
| 18 | Documents via API, cards cite sources | âœ… | `app/knowledge.py`, `source_passages` on cards |
| 19 | Groundedness eval report | âœ… | `eval/day19/eval_report.md`, `scripts/run_day19_evals.py` |
| 20 | Assistant that acts, preview â†’ confirm | âœ… | The core design law: account-bound, expiring preview â†’ approval â†’ idempotent receipt |

## Weeks 3â€“4 â€” Architecture, database, state machine

| Day | Deliverable | Status | Evidence / gap |
|---|---|---|---|
| 21 | Written backend critique | âœ… | `docs/architecture-critique.md` |
| 22 | Component diagram + card path + 4 ADRs | âœ… | Six ADRs in `architecture.md` |
| 23 | Three-tier refactor, same tests | ًںں، | **ADR-001 decided, refactor not built.** Routers call `storage` directly and raise `HTTPException`; only `app/domain/card_state.py` is framework-free, and the board-scoping rules live in `app/team_boards.py`. The old âœ… was inaccurate. |
| 24 | PostgreSQL persistence | ًں”¶ | **SQLite + WAL** instead; the Postgres branch is documented, not taken |
| 25 | DI + fully tested state machine | âœ… | `app/domain/card_state.py` is pure, I/O-free, exhaustively tested |

## Weeks 5â€“6 â€” Frontend, identity, deployment

| Day | Deliverable | Status | Evidence / gap |
|---|---|---|---|
| 26 | Vue 3 + TS, two routes | ًں”¶ | Vanilla-JS SPA (`frontend/app.js`), many views, no framework |
| 27 | Roles أ— permissions table | âœ… | `docs/auth-model.md` |
| 28 | Board UI | âœ… | Real board, Me/Team views, design system in `design.md` |
| 29 | Generated API client + stores; fails to compile on drift | â¬œ | **No generated TypeScript client.** Only `docs/frontend-api-guide.md` + the CI cache-buster guard |
| 30 | Login; an agent token cannot move to Done | âœ… | Cookie + Bearer paths; `users.is_agent` + `change_card_stage` refuse Validation/Done for agents â€” `tests/test_agent_identity.py` (both credential paths) |
| 31 | SSH keys + self-restarting service | â¬œ | No server deployment (localhost prototype) |
| 32 | Deployment diagram | ًںں، | Topology is described in `docs/specs/worker-and-deployment.md`; no single diagram |
| 33 | Three images running locally | ًںں، | `Dockerfile` + `compose.yaml` (web + worker) written, **never built** â€” no Docker here |
| 34 | `compose up` at an `https://` address | â¬œ | Not deployed; TLS is the recorded localhost exception |
| 35 | Required green check on every PR | ًںں، | **CI is green on PR #13** (pytest, bandit, pip-audit, gitleaks, frontend guard, 2 Playwright checks) â€” but not *required* until `master` is protected |

## Weeks 7â€“8 â€” Agent runner, validation, delivery

| Day | Deliverable | Status | Evidence / gap |
|---|---|---|---|
| 36 | One function: card id + harness â†’ typed result + draft PR | âœ… | `app/runner.py::run_card` (+ `AgentResult`); harness is opencode only, no second harness name |
| 37 | Runner threat list with guardrails | âœ… | `docs/security/agent-threats.md` (14 rows) |
| 38 | Ready â†’ PR with no human involved | âœ… | Proven live repeatedly; also from the site's **Run agent** button |
| 39 | A passing test per guardrail | ًںں، | Most rows have tests; two are honestly open (host shell authority, supply-chain installs) â€” see `docs/specs/runner-isolation.md` |
| 40 | Human comment â†’ revised PR | âœ… | Live-verified: same session, second commit on the same PR. **UI replyâ†’resume still needs the worker running** |
| 41 | Whole-funnel test plan + gaps + bugs filed | âœ… | `docs/test-plan.md` (521 backend tests, 9 browser checks, 2 of them now in CI) and the filed bug reports |
| 42 | CI status + per-criterion review on each Checks card | ًںں، | Reviewer agent built (`app/reviewer.py`, `docs/specs/reviewer-agent.md`): per-criterion findings with file/line evidence + CI check status, shown in the review queue. It is **advisory by policy** (never gates) and the card itself shows the PR, not a live CI badge |
| 43 | Reviewer eval report + one-page validation policy | âœ… | `eval/day43/report.md` (structural eval via `scripts/run_reviewer_evals.py`) + `docs/validation-policy.md` |
| 44 | Dogfood a feature through the funnel, human-passed on a validation screen | ًںں، | The **review queue** exists (Pass to Done / Send back, note as comment; browser-verified). A full dogfood pass is still to do |
| 45 | Demo + defense | â¬œ | Everything is demoable; the defense script itself is not written |

## Rubric read (100 points)

| Block | Pts | Where I stand |
|---|---|---|
| Agent runner & guardrails | 25 | **Strong.** Cardâ†’PR live, isolation ADR, scoped bot token, caps, clean failure states, in-app trigger. Residual: container-per-run |
| Architecture & type safety | 20 | **Good except type safety.** ADRs + the pure state machine are real; the three-tier split is decided but **not built** (routers call storage); the *generated TypeScript client* is missing and the frontend is JS by decision |
| QA, review & evals | 20 | **Improved.** 507+ tests + green CI + day-19 evals + `docs/test-plan.md` + the advisory reviewer (per-criterion, CI status, review queue) + `eval/day43` + the validation policy. Remaining: the eval is structural, not model-quality |
| Explainability & defense | 20 | **Good material.** Live funnel demo works end to end; `docs/defense.md` is refreshed with the demo script, cold questions and honest gaps |
| Git discipline, security & deployment | 15 | **Half.** Readable history, branch per card, OWASP review with no open high-severity findings. **Missing: protected `master` (one settings click) and Compose-over-HTTPS deployment** |

## The shortest path to the remaining points

1. **Day 44 dogfood + a model-quality reviewer eval.** The reviewer agent, the review queue,
   the structural eval and the policy page now exist; what is left is a full dogfood pass
   through the funnel and a live-model eval before the verdict could ever matter.
2. **Deployment (Days 31â€“34).** Build the images on a Docker machine, `compose up` behind
   Nginx/Caddy + Certbot, add the deployment diagram.
3. **Branch protection on `master`** â€” makes Day 35's "required green check" true.
4. **Remaining written artifacts (Days 11, 15).** The one-page LLM explainer and the
   breakdown eval report; the test plan, validation policy and defense pack now exist.
5. **Generated TypeScript client (Day 29).** Optional given the JS frontend decision; if
   skipped, say so explicitly and show the CI contract guard instead.

