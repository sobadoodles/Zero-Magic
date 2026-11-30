# Browser checks

These are NOT part of the default pytest suite (the suite must stay
zero-network). Files are named check_*.py so collection skips them.

Run: start the app on port 8130 with a throwaway DB, then
    .\.venv\Scripts\python.exe tests\browser\check_login_no_js_errors.py

Playwright is a dev tool only - it is NOT in requirements.txt.
