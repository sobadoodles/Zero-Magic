# Skill verification run — 30 Nov 2026

All five skills invoked together. Three were read-only validations; two
produced code changes (committed separately).

## @owasp-audit — knowledge routes

Probes against a throwaway DB (mock-free, model not called):

| Probe | Expected | Actual |
|---|---|---|
| Member `POST /knowledge` `replace=true` over owner's policy.pdf | 403 | **403** |
| importer after failed replace | owner id | **unchanged** |
| chunk text after failed replace | original | **unchanged** |
| Cookie request from evil.example + junk Bearer | 403 | **403** |
| Cookie-only request from evil.example | 403 | **403** |

Verdict: **A01 Holds** on these routes. No drift in `architecture.md`'s
claims. No fix needed.

## @architecture-validation — today's change

| Rule | Evidence | Verdict |
|---|---|---|
| ADR-001 dependency direction | `stats.py` / `team_boards.py` are routers over `storage.transaction()`; no domain imports from routers | Holds |
| Write law | Me `move-next` → `moveCardStage()` → validated `PATCH /cards/{id}/stage`; no direct write | Holds |
| One fact, one place | Stage moves live in `MOVES` + `card_state.py`; frontend copy is display-only | Holds |
| Contract coupling | No API field renamed; `?v=` bumped with the frontend change | Holds |
| Single worker | Unchanged (`AGENTS.md` law) | Holds |
| Explainability | `design.md`, `docs/specs/boards.md`, `AGENTS.md` point agents to the rules | Holds |

2-minute defense script: decision → cost → why not the other option → the
line in code. See `architecture.md` for the ADR text.

## @database-design-validation — new board tables

Concurrency probe, two simultaneous owner approvals of one pending request:

```
two approvals -> [200, 409]
active membership rows: 1 | approve audit rows: 1
TWO CLAIMS, ONE WINNER PASSED
```

Keys/FKs, `PRAGMA foreign_keys=ON`, transaction atomicity, idempotent
approve (409 on second) and the deliberately separate join-attempt counter
all hold.

- **Gaps (recorded, not fixed):** `team_boards.owner_user_id` and
  `board_members.role='owner'` both store the owner fact. They are written
  together in `create_board_row()` inside one transaction, so they cannot
  disagree through the API; a migration or script could. Smallest future
  fix: derive the role from `owner_user_id` in queries, or add a named
  constraint/test that forbids a member row with the owner's user id.

## @frontend-design + @webapp-testing — Me view / RTL

- Design: quiet rail panels (no shadow, hairline separators) keep the
  attention KPI strip as the one bold element; move actions are labeled
  text revealed on row hover/focus, always visible on touch. Rejected the
  all-caps tracked eyebrow default during self-critique. `design.md`
  updated in the same commit.
- Browser (Playwright, headless Chromium, throwaway DB): `html dir` flips
  ltr→rtl on click, `.side-nav` moves to the inline-end side
  (`grid-template-columns: 1210px 230px`, nav x=230 > main x=0),
  `aria-pressed=true`, direction survives reload, console errors: **none**.
- Bug caught by the browser run: `#auth-username` HTML `pattern` regex
  (`[a-zA-Z0-9_.-]{3,40}`) is invalid under modern `/v` regex semantics.
  Removed the browser-side pattern; the backend `normalized_username()`
  already owns the rule (API-enforced, cannot be skipped).
- Playwright installed in `.venv` as a dev tool only; **not** added to
  `requirements.txt` (runtime contract unchanged).
