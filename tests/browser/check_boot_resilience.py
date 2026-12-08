"""Browser check: a failing panel must never bounce a signed-in user to login.

Regression for the 2026-12-09 report ("switching boards makes me log in again,
HTTP 500"): a malformed people row made GET /people raise KeyError('id'); the
old boot sequence wrapped BOTH /auth/me and every panel load in one try, so that
500 called configureAuth("login") and looked exactly like a lost session.

Here we intercept the API and force /api/v1/people to 500, reload, and assert the
workspace stays visible (auth screen hidden) with a visible warning. We also
prove a failing *switcher* call cannot log the user out either.

Fresh DB on port 8141:
    $env:ZERO_MAGIC_DB="<temp>\\boot-resilience.sqlite3"
    python -m uvicorn app.main:app --port 8141
    python tests/browser/check_boot_resilience.py
"""
import time
import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8141"
for _ in range(40):
    try:
        if httpx.get(BASE + "/health", timeout=2).status_code == 200:
            break
    except Exception:
        time.sleep(0.5)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(BASE)
    page.wait_for_load_state("networkidle")
    page.fill("#auth-username", "resilient")
    page.fill("#auth-password", "boot-resilience-pass-1")
    if page.locator("#auth-name").is_visible():
        page.fill("#auth-name", "Resilient Owner")
    page.click("#auth-submit")
    page.wait_for_selector("#workspace:not([hidden])")

    # Force one panel API to fail, then reload exactly like a board switch does.
    def fail_people(route):
        route.fulfill(status=500, content_type="application/json", body='{"detail":"boom"}')

    page.route("**/api/v1/people", fail_people)
    page.reload()
    page.wait_for_selector("#workspace:not([hidden])")
    page.wait_for_timeout(1000)
    assert page.locator("#workspace").is_visible()
    assert not page.locator("#auth-screen").is_visible(), "a panel 500 logged the user out"
    message = page.locator("#message").inner_text()
    assert "people" in message.lower() or "boom" in message.lower(), message
    print("a 500 in /people keeps the workspace and shows a warning:", message[:80])

    # A failing switcher read is swallowed (optional chrome) and still no logout.
    page.unroute("**/api/v1/people", fail_people)
    page.route("**/api/v1/team-boards/selection", lambda r: r.fulfill(
        status=500, content_type="application/json", body='{"detail":"boom"}'))
    page.reload()
    page.wait_for_selector("#workspace:not([hidden])")
    page.wait_for_timeout(800)
    assert page.locator("#workspace").is_visible() and not page.locator("#auth-screen").is_visible()
    print("a 500 in the switcher keeps the workspace")

    assert not errors, errors
    print("BOOT RESILIENCE CHECK PASSED")
    browser.close()
