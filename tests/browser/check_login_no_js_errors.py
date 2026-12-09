"""Regression: signing in must not surface a JS error or an empty avatar.

The 2026-11-30 incident: kpiNode's edit deleted the initials() helper;
login rendered the account button by calling initials(undefined-name)
inside enterWorkspace, threw a ReferenceError, and the sign-in card
showed red 'initials is not defined' text. Backend tests and node
--check both passed — only a browser catches this class.
"""
import time
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8130"
for _ in range(40):
    try:
        import httpx
        if httpx.get(BASE + "/health", timeout=2).status_code == 200:
            break
    except Exception:
        time.sleep(0.5)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(BASE)
    page.wait_for_load_state("networkidle")
    page.fill("#auth-username", "owner")
    page.fill("#auth-password", "regression-pass-123")
    if page.locator("#auth-name").is_visible():
        page.fill("#auth-name", "Saba Sadeghi")
    page.click("#auth-submit")
    page.wait_for_selector("#workspace:not([hidden])")
    page.wait_for_timeout(300)

    auth_error = page.locator("#auth-error").text_content().strip()
    print("auth error field:", repr(auth_error))
    account = page.locator("#account-open .avatar").text_content().strip()
    print("account avatar initials:", repr(account))
    assert auth_error == "", auth_error
    assert account == "SS", account
    board = page.locator("#board .board-column").count()
    print("board columns rendered:", board)
    assert board == 6
    assert not errors, errors
    print("LOGIN REGRESSION PASSED")
    browser.close()
