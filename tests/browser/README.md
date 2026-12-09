# Browser checks

These are NOT part of the default pytest suite (the suite must stay
zero-network). Files are named check_*.py so collection skips them.

Run: start the app on the port the check expects with a throwaway DB
      (check_login_no_js_errors.py -> 8130, check_me_inline_actions.py -> 8131,
       check_nav_collapse.py -> 8133, check_team_boards_ui.py -> 8136,
       check_card_agent_runs.py -> 8137, check_board_switching.py -> 8138,
       check_triage.py -> 8139, check_validation_screen.py -> 8140,
       check_boot_resilience.py -> 8141), then
    .\.venv\Scripts\python.exe tests\browser\check_login_no_js_errors.py
    .\.venv\Scripts\python.exe tests\browser\check_me_inline_actions.py
    .\.venv\Scripts\python.exe tests\browser\check_nav_collapse.py
    .\.venv\Scripts\python.exe tests\browser\check_team_boards_ui.py
    .\.venv\Scripts\python.exe tests\browser\check_card_agent_runs.py
    .\.venv\Scripts\python.exe tests\browser\check_board_switching.py
    .\.venv\Scripts\python.exe tests\browser\check_triage.py
    .\.venv\Scripts\python.exe tests\browser\check_validation_screen.py
    .\.venv\Scripts\python.exe tests\browser\check_boot_resilience.py

Each check that creates its own owner ASSUMES A FRESH DATABASE — wipe the
DB file (or change its name) before re-running. Reusing a DB leaves duplicate
cards/boards behind, and several selectors are (deliberately) strict-mode.

Playwright is a dev tool only - it is NOT in requirements.txt.

Status 10 Dec 2026: all nine pass. Notes:
- `check_board_switching.py` proves the sidebar dropdown swaps the visible
  cards (and that a single-board account gets a disabled control).
- `check_validation_screen.py` opens the review queue from the Validation
  column, checks the advisory empty state, then passes one card to Done and
  sends another back to Building, asserting each note landed as a comment.
  (Starting a real review would spend model quota, so findings rendering is
  covered by `tests/test_reviewer.py` + `scripts/run_reviewer_evals.py`.)
- `check_boot_resilience.py` is the regression for the "switching boards makes
  me log in again / HTTP 500" report: a single failing panel used to call
  `configureAuth("login")`. The boot sequence now separates `/auth/me` from
  panel loads, so the workspace survives a 500 and shows a warning instead.
- The nav-collapse check caught a REAL regression, not a stale selector: the
  Phase-1 stylesheet had no `.nav-collapsed` / `#nav-open` rules at all, so the
  collapse star did nothing. Fixed in `frontend/styles.css`.
- check_card_agent_runs.py spends no model quota and opens no real PR: it seeds
  the run row through `POST /api/v1/runner/runs` and only asserts the panel and
  the button's enabled state. The real button click-through was verified live
  separately (Ready card -> PR, card lands in Checks).
