---
name: webapp-testing
description: Test the Zero Magic web app in a real browser with Playwright — verify board, Me/Team views, dialogs, drag-and-drop, RTL and the four states; capture screenshots and console errors.
---

# Web application testing (Zero Magic adaptation)

Adapted from `anthropics/skills` (Apache 2.0) for this dependency-free vanilla
SPA. The deck's basic Q/A skill: catch a planted UI problem on the board.
Playwright is a **dev tool only** — never add it to `requirements.txt` (that
manifest is the pinned runtime contract). Install in the working `.venv` if
absent: `.\.venv\Scripts\python.exe -m pip install playwright` and
`playwright install chromium`.

## Decision tree

- Static HTML (e.g. the deck in Downloads): read selectors from the file.
- Dynamic app: check whether a server is already running
  (`Get-NetTCPConnection -LocalPort 8300`). If not, start one with a
  **throwaway DB** in the background:
  `$env:ZERO_MAGIC_DB="<temp>\playwright-smoke.sqlite3"; .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8300`
- Never run against `data/zero_magic.sqlite3` while the real server is up.
- Fakes: use a bogus `GROQ_API_KEY` so model calls cannot spend quota.

## Reconnaissance, then action

1. `page.goto("http://127.0.0.1:8300")`; `page.wait_for_load_state("networkidle")`
   — CRITICAL: the SPA renders after JS runs.
2. Set up via `/auth/setup` through the login form, or seed with
   `python scripts/seed_demo.py <username> <password>` over HTTP.
3. Screenshot + inspect the rendered DOM before choosing selectors
   (`page.locator('button').all()`, `page.content()`).
4. Use role/text/CSS selectors: `get_by_role("button", name="Me")`,
   `page.locator(".board-card")`, `page.locator(".nav-view")`.

## Checks specific to this board

- Cache-buster: after any frontend change, confirm the served HTML has a new
  `?v=` on `app.js`/`styles.css` (the Nov-25 "it got worse" failure).
- Six stage columns, legal moves only (`MOVES` in app.js); drag or click
  `.move-next` on a Me row and assert the stage changed via the API.
- Four states: empty column, loading skeleton, error with Try again.
- RTL: click the `.dir-toggle` فارسی button; assert `<html dir="rtl">` and
  that the sidebar moved to the inline-end side; Persian skill text stays
  readable via `dir="auto"`.
- Generated avatars: choose a palette colour in the account dialog; assert
  the tint class propagates to the board card chip and people row.
- Console: collect `page.on("console", ...)`, fail on any error; the deck's
  own "not defined" text is lesson content, not an app bug.

Write the automation as a Python script using `sync_playwright()`, always
`browser.close()`, and keep it in a temp folder (not the repo) unless the
test is worth committing to `tests/`.

## Reference files

Upstream skill ships `scripts/with_server.py` (server lifecycle) and
`examples/` (element discovery, static HTML, console logging). Run any helper
with `--help` first; treat it as a black box.
