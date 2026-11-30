# Browser checks

These are NOT part of the default pytest suite (the suite must stay
zero-network). Files are named check_*.py so collection skips them.

Run: start the app on the port the check expects with a throwaway DB
      (check_login_no_js_errors.py -> 8130, check_me_inline_actions.py -> 8131,
       check_nav_collapse.py -> 8133, check_team_boards_ui.py -> 8136), then
    .\.venv\Scripts\python.exe tests\browser\check_login_no_js_errors.py
    .\.venv\Scripts\python.exe tests\browser\check_me_inline_actions.py
    .\.venv\Scripts\python.exe tests\browser\check_nav_collapse.py
    .\.venv\Scripts\python.exe tests\browser\check_team_boards_ui.py

Each check that creates its own owner ASSUMES A FRESH DATABASE — wipe the
DB file (or change its name) before re-running.

Playwright is a dev tool only - it is NOT in requirements.txt.
