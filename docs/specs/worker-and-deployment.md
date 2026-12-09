# Spec — Poll worker, containers & CI (Week 7 + Week 8 runner loop)

Closes the two biggest remaining gaps at once: the Week-8 **card-in→PR-out loop that runs
itself** (a worker that claims Ready cards with no human trigger) and the Week-7 **deployed
system + CI** (originally flagged as "only deployment left"). This is a distinct slice from
`agent-runner.md` (the one-shot runner) and builds on it.

## The one decision that shapes everything: the worker talks over HTTP, not the DB

`app/runner.py` reads cards and writes `runner_runs` **directly against the live SQLite
file** — acceptable for a one-shot CLI run with the server *stopped* (single-worker rule).
A poll worker is long-running and must coexist with the board server, and two processes
cannot both own the in-memory snapshot (`storage.cards` + `flush()`). So:

> **The worker is a plain HTTP client of the board, authenticated as a dedicated agent
> account with a scoped, revocable Bearer token (`docs/specs/api-tokens.md`).** It never
> opens the DB file. This is also what makes the Week-8 guardrail story honest: the runner
> acts as *the agent*, not as the operator's personal login.

Consequence: `run_card` needs its board access abstracted so the same logic runs in two
modes — see "Board access" below. This is the one refactor; everything else is additive.

## Board access interface (the refactor)

A tiny `BoardClient` with two implementations, injected into the runner:

| Method | `InProcess` (CLI/tests, server stopped) | `Http` (worker, server running) |
|---|---|---|
| `get_card(id)` | `storage.cards.get` | `GET /api/v1/cards/{id}` |
| `list_ready()` | filter `storage.cards` (all Ready) | `GET /api/v1/cards`, filtered to this agent's assignment |
| `claim(id)` | `cards.change_card_stage(Ready→Building)` | `PATCH …/stage` |
| `complete(id, pr, summary)` | stage→Checks + `add_comment` | `PATCH …/stage` + `POST …/comments` |
| `record_run(row)` | insert `runner_runs` | `POST /api/v1/runner/runs` |

Existing tests (which pass `card=` and monkeypatch the primitives) stay on `InProcess`;
new tests exercise `Http` with a mocked transport. `board_writeback()` moves to the client.

**Assignment (N-4, 9 Dec 2026):** the worker no longer sweeps every Ready card. A card
assigned to an agent (`assignee.kind == "agent"`) is claimable only by that agent's person
id; unassigned and human-assigned cards need an explicit human run. See
`agent-runner.md` § Assignment and `tests/test_agent_assignment.py`.

## New endpoints — `app/runner_api.py` router (`/api/v1/runner`, login-required)

Keeps the runner's durable record inside the one DB owner and surfaces it (also closes the
P3 "runs view" item). Agent-token callers are allowed (an API token is how the worker signs).

- `POST /api/v1/runner/runs` → store a `runner_runs` row (id/card_id/status/…/log). 201.
  Owner-checked: `card_id` must belong to the caller's board.
- `GET  /api/v1/runner/runs?card_id=` → list runs for a card (or the caller's recent runs),
  newest first. `log` is truncated and **not** returned to non-admin members (recheck A10 —
  server-path leak).
- (No new write surface for stage/comment — the worker uses the existing card endpoints, so
  the state machine + validation still govern, same as P2.)

`runner_runs` stays created by the runner module today; on landing, move the `CREATE TABLE`
into `storage.py`'s init (it is now a first-class table the server owns and writes), and
`runner._ensure_table` becomes a no-op fallback. Note: this re-adds it to the core schema
that the team-board tests FK-clean — the new central `conftest` reset (bc91428) clears all
tables dynamically, so that hazard is already neutralised.

## Agent identity & least privilege (Week-7 guardrails)

- A dedicated **bot user** (person + account) mints an API token via `/auth/tokens`
  (cookie-admin only, per api-tokens.md). `RUNNER_AGENT_USER_ID` + the board token go in
  `.env`; the token is sent only as `Authorization: Bearer`, never logged.
- **GitHub**: the same repo-scoped PAT as `agent-runner.md` (contents + pull_requests write).
- **Branch protection** on `master` so the agent can push + open PRs but **cannot merge** —
  the "nothing merges without a human" rule enforced at the platform layer, not in code.
- The agent subprocess still gets **no** `.env` (secrets stripped) and, in W4, an
  `opencode.json` permissions deny-list so a prompt-injected card can't make it shell to
  the network. (The worker holds the board token; the *agent* must not, or injection = writes.)

## The worker loop — `app/worker.py`

`python -m app.worker` (its own process/container). Each tick:

1. `GET /api/v1/cards?stage=Ready` (agent token) → candidates.
2. For each, **claim** it: `PATCH stage Ready→Building`. A 409 (someone moved it first) means
   skip — the durable claim makes the loop safe even if more than one tick overlaps. (Only
   one worker is expected — single-worker rule — but the claim is still correct hygiene.)
3. `run_card(card_id, board=HttpBoard(token))` → worktree → `opencode` → commit → push →
   PR → **complete** (stage→Checks + PR comment) → `record_run`.
4. On failure: release/leave the card in Building is *not* silent — record a failed run and
   post a short comment, then leave the card in Building for a human to see (a failed claim
   is visible, not lost).
- `WORKER_POLL_SECONDS` (default 30), one card per tick by default, graceful shutdown on
  SIGINT/SIGTERM, structured one-line log per run. Turn/budget caps inherited from the runner.
- **No model call runs while holding a board transaction** (unchanged law: the board token
  is only used for reads + the short claim/complete writes).

## Deployment (Week 7 — our stack, not the plan's)

The plan assumed Vue + PostgreSQL + Alembic + separate frontend container. This project is a
dependency-free vanilla SPA served **by FastAPI** (`/` and `/static`) over **SQLite**. The
deployment therefore differs but still satisfies the rubric ("Compose deployment over
HTTPS"):

- **`Dockerfile`** — `python:3.12-slim`, non-root user, `pip install -r requirements.txt`,
  copy `app/` + `frontend/`, **exactly one** uvicorn worker (`--workers 1`, per the invariant),
  `EXPOSE 8000`, `HEALTHCHECK CMD curl -f http://127.0.0.1:8000/health`. Secrets come from the
  environment at runtime; never copied into the image (OWASP A05).
- **`compose.yaml`** — services:
  - `web`: the image, `ports: "127.0.0.1:8000:8000"` (localhost-bound prototype),
    `env_file: .env`, `volumes: zm-data:/app/data` (SQLite + WAL live on a named volume so
    they survive `docker compose up/down`), healthcheck, `restart: unless-stopped`.
  - `worker`: **same image**, `command: python -m app.worker`, `depends_on: web: condition:
    service_healthy`, same `env_file`, no extra volume (it is a pure HTTP client).
  - `volumes: zm-data`.
  - `.env` is gitignored and **never** baked into either image.
- **HTTPS/TLS + a domain (public exposure):** documented as the one deliberately-skipped
  step for a localhost internship prototype. To expose it, put Nginx/Caddy + Certbot in front
  and set `COOKIE_SECURE=1`, `ALLOWED_HOSTS=<domain>`, add a CSP, and turn `/docs` off outside
  dev (recheck A02/A05 rows). The compose file is structured so adding a `proxy` service is the
  only change — recorded as a follow-up, not silently omitted.
- **Data safety:** the single-worker + WAL invariant must hold in the container too — the
  compose sets no `--workers`/replicas that would break it. Never run `import_workspace.py` /
  `reset_password.py` against the volume while `web` is up (same rule as AGENTS.md).

## CI (Week 7) — GitHub Actions, because the remote is GitHub not Gitea

The plan says "Gitea Actions (same syntax)". Our origin is `github.com/sobadoodles/Zero-Magic`,
so the workflow lives at `.github/workflows/ci.yml`, triggered on pull request to `master`/`main`
and on push to `master`. Jobs:

- `test`: setup-python 3.12, `pip install -r requirements.txt`, `pytest -q` (no network —
  tests mock model calls).
- `security`: `bandit -r app`, `pip-audit -r requirements.txt` (closes recheck A06 — pinned
  is not safe), and a secret scan (gitleaks) — the OWASP checklist requires a `pip-audit` step.
- `frontend-contract`: assert `index.html`'s `?v=` cache-buster changed whenever
  `frontend/app.js`/`styles.css` changed in the same PR (the AGENTS.md rule that burned the
  team on 25 Nov), and that API-contract changes touch both backend and frontend together.
- Require the checks green before merge; branch protection on `master` (also what stops the
  runner's token from merging). No auto-deploy job (localhost prototype).

## Phasing (each step testable)

- **W1** — `BoardClient` interface + `Http`/`InProcess` impls; `app/runner_api.py` router
  (`POST/GET /runner/runs`) with owner/board checks; `run_card` uses the injected board; move
  `runner_runs` into `storage.py` init. Fake-`Http` tests; keep the 21 runner tests green.
- **W2** — `app/worker.py` poll loop + claim-on-Ready + failure visibility; `WORKER_*` env.
  Tests: a tick claims a Ready card, runs a faked `run_card`, and a second tick skips it.
  (Now assignment-driven — see the N-4 note above.)
- **W3** — `Dockerfile` + `compose.yaml` (`web` + `worker`, volume, healthcheck, 1 worker).
  Validate with `docker compose config` in CI; the local dev flow stays `uvicorn --reload`.
- **W4** — `.github/workflows/ci.yml` (pytest + bandit + pip-audit + secret scan + the
  `?v=` cache-bust guard + 2 Playwright checks); protect `master`; add the OWASP rows
  (A02/A03/A05) to architecture.md.
- **W5 (stretch)** — per-run container for the agent + `opencode.json` deny-list + a runs
  panel in the board UI.

## Out of scope (this spec)

PostgreSQL/Alembic (we ship SQLite + startup migration); a real domain + TLS + reverse proxy
(documented as the localhost-proprototype exception); Gitea; the Week-9 reviewer agent and
Validation screen; auto-merge (a human always merges).

## References

- Builds on `docs/specs/agent-runner.md` (P1–P3 runner).
- `docs/specs/api-tokens.md` — the agent Bearer credential the worker uses.
- `docs/auth-model.md` — bot-user role; `docs/specs/boards.md` — board scoping the router checks.
- `architecture.md` — OWASP checklist rows to add for deployment/CI; ADR on the HTTP-client worker.
