# Zero Magic

Local single-workspace team board: FastAPI backend (`app/`) + dependency-free vanilla-JS
SPA (`frontend/`), SQLite persistence, Groq AI assistant. An internship prototype —
localhost-bound, **exactly one Uvicorn worker** (in-process locks and snapshots break with
multiple workers).

## Read first

- `PROJECT-KNOWLEDGE.md` — exhaustive reference last refreshed **2026-11-09**; newer
  features (board switching, privacy, agent identity) are documented in `docs/` and
  `architecture.md`, so verify against code before trusting an old section.
- `architecture.md` — the six ADRs + the **Security — OWASP Top 10 applied** checklist.
  Any new feature must fit the three-tier dependency direction of ADR-001; any new
  AI-writable operation must match the pattern in `docs/specs/agent-tools.md`; any
  security-relevant change must add a row to the OWASP checklist in the same PR.
- `docs/auth-model.md` — the roles × endpoint-family matrix, plus each AuthN/AuthZ
  "done when" clause mapped to the specific test that proves it.
- Root `*.md` guides are per-week install notes; some are **stale**. `SETUP.md` still says
  "in-memory storage" (superseded by SQLite, see `START-HERE.md`). `PROJECTS-UPDATE.md`
  says a referenced card cannot be deleted — current `delete_card` instead strips
  dependency links (locked by `tests/test_projects.py`). Trust code + PROJECT-KNOWLEDGE.md.

## Commands

```powershell
# Use `.venv` — `.venv-1`/`.venv-2` are stray duplicates (.venv is canonical, has fastembed)
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload      # dev server -> http://127.0.0.1:8000
python -m pytest -q                          # full suite: ~310 tests, ~130 s, zero network
python -m pytest tests/test_cards.py -q      # single file (same for -k selectors)
```

- Tests use a throwaway DB: `tests/conftest.py` sets `ZERO_MAGIC_DB` **before any app
  import**. If pytest raises "Application imported before test database selection",
  something imported `app.storage` too early — restart the pytest session, don't fix by
  reordering inside the app.
- Base dependencies live in `requirements.txt` (added Week 6 to close OWASP A06 and
  PROJECT-KNOWLEDGE.md §11.7 — every direct dep pinned at the exact `.venv` version).
  `requirements-prd.txt` (instructor) and `requirements-documents.txt` (pypdf,
  defusedxml) remain as incremental-install shortcuts; their pins match `requirements.txt`.
  Working env lives only in `.venv`; don't assume a fresh `pip install -r` reproduces
  the transitive closure exactly (a lockfile is not committed).
- No lint/format/typecheck tooling is configured and there are no git hooks. CI **does**
  exist: `.github/workflows/ci.yml` runs pytest, bandit, pip-audit, gitleaks, the
  frontend contract guard, and two Playwright checks (login JS errors + boot
  resilience) on every push/PR.

## Environment

- `.env` (never commit): `GROQ_API_KEY` and `MODELS` (comma-separated, tried in order with
  fallback). `load_dotenv` runs in `app/llm.py` and `app/storage.py` — env is loaded by the
  app, not the shell. `ZERO_MAGIC_DB` overrides DB path; `ALLOWED_HOSTS`, `COOKIE_SECURE`
  are optional switches.
- DB: `data/zero_magic.sqlite3` (WAL). Payloads (cards, people, comments, proposals) are
  JSON records inside SQLite tables. Never edit the live file while the server runs.
- **Never run import/recovery scripts (`import_workspace.py`, `reset_password.py`) while
  the server is running.** `backup_database.py` is safe (SQLite backup API).
- Scripts that hit Groq (`try_model.py`, `answer_questions.py`, `run_day19_evals.py`)
  consume real quota unless run with free/offline flags (e.g. `--no-answering`).
- Test suite mocks model calls; no Groq key needed for `pytest`.

## Architecture & conventions

- Entry point `app/main.py`: mounts routers (`auth`, `team`, `cards`, `assistant`, `prds`,
  `documents`, `knowledge`, `boards`, `projects`), serves `frontend/` at `/static` and
  `index.html` at `/`. Card stage machine is the pure module `app/domain/card_state.py`.
- Frontend is one `app.js` (~1000 lines) + `index.html` + `styles.css`; Marked/DOMPurify
  are vendored in `frontend/vendor` (no npm, no CDN, no build step). UI work is
  governed by **`design.md`** — the token contract; values not in it must be added
  there (and to `:root`) in the same PR before use.
- `index.html` cache-busts `app.js`/`styles.css` with a `?v=` query. The HTML itself is
  served `no-store` but the assets are cached under that URL — **every PR touching the
  frontend must bump `?v=` in the same commit**, or browsers mix new markup with old
  CSS/JS (seen 25 Nov: "it got worse" = sidebar HTML + cached pre-sidebar stylesheet).
- API contract changes must update backend and frontend **together** — a cached old
  frontend against new backend returns 422s (docs blame Ctrl+F5 for this).
- Security middleware rejects cross-origin/cross-site `/api/` mutations and requires
  `application/json` (DELETE is exempt from the content-type check only). Tests must
  respect, not bypass, these guards.
- **Core design law: nothing writes to the board without an explicit, account-bound,
  expiring AI preview → approval → idempotent receipt.** Any new AI-writable operation
  must follow the existing proposal/receipt pattern (`docs/specs/agent-tools.md` is the
  model). Discussion responses and model output can never write directly.
- Sessions/cookies: `localhost` and `127.0.0.1` are different cookie hosts — be consistent.
- Auth surface has **two credential paths and three identity roles**, plus an explicit
  `users.is_agent` flag. `require_user`
  in `app/auth.py` accepts the session cookie first, then `Authorization: Bearer`; both
  resolve to the same account row. Members and owners can both use either path; the
  `/auth/tokens` mint + revoke endpoints additionally require the cookie path
  (`require_cookie_admin`) so a leaked Bearer cannot mint a replacement. Any new
  cookie-only admin surface must follow this pattern. An account with `is_agent=1` is
  the runner/agent identity: it may build and hand off, but `change_card_stage` refuses
  Validation/Done for it on **both** credential paths, and it is never a workspace
  admin (`scripts/provision_runner_agent.py`). See `docs/specs/api-tokens.md`
  and `docs/auth-model.md`.

## Git

- Current feature branch: `feat/boards-p2-scoping` (PR #13) — it also carries the
  board-switching/privacy work. Feature branches were cut from different points; the
  GitHub default branch is `feat/create-card`, `master` holds only the first commit.
- Commit style: Conventional-Commits prefixes (`feat:` `fix:` `refactor:` `test:` `docs:`)
  with long descriptive messages explaining behavior changes and test counts.
