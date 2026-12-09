"""Browser check: the star collapses and reopens the sidebar; state persists.

Run against a fresh DB on port 8133 (see tests/browser/README.md):
    $env:ZERO_MAGIC_DB="<temp>\nav-smoke.sqlite3"; python -m uvicorn app.main:app --port 8133
    python tests/browser/check_nav_collapse.py
"""
import time
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8133"
for _ in range(40):
    try:
        import httpx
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
    # Fresh DB -> the form switches to setup mode asynchronously (name field
    # visible); used DB -> plain login. Handle both so this check is re-runnable.
    try:
        page.wait_for_selector("#auth-name:visible", timeout=3000)
        page.fill("#auth-name", "Nav Owner")
    except Exception:
        pass
    page.fill("#auth-username", "navowner")
    page.fill("#auth-password", "nav-collapse-pass-1")
    page.click("#auth-submit")
    page.wait_for_selector("#workspace:not([hidden])")

    assert page.locator("#nav-open").is_hidden(), "reopen button must start hidden"

    # Collapse with the star.
    page.click("#nav-collapse")
    assert page.locator(".side-nav").is_hidden(), "sidebar must be hidden when collapsed"
    assert page.locator("#nav-open").is_visible(), "reopen star must appear"
    assert page.locator("#nav-collapse").get_attribute("aria-expanded") == "false"

    # Survives reload.
    page.reload()
    page.wait_for_load_state("networkidle")
    assert page.locator(".side-nav").is_hidden(), "collapse state did not persist"

    # Reopen.
    page.click("#nav-open")
    assert page.locator(".side-nav").is_visible()
    assert page.locator("#nav-open").is_hidden()
    assert page.locator("#nav-collapse").get_attribute("aria-expanded") == "true"
    page.wait_for_timeout(150)

    # Collapses again and the grid really reflows (main gets the freed width).
    page.click("#nav-collapse")
    width = page.eval_on_selector(".app-main", "el => Math.round(el.getBoundingClientRect().width)")
    print("main width when collapsed:", width)
    assert width >= 1400

    # RTL keeps the collapse sane too (reopen first — the toggle lives in the
    # collapsed-away sidebar). Also verify the RTL grid places a 230px sidebar
    # on the RIGHT with a full-width main — a wrong override once made this
    # technically-x-ordered but visually broken.
    page.click("#nav-open")
    page.locator('.side-nav [data-dir="rtl"]').click()
    nav = page.eval_on_selector(".side-nav", "el => ({x: el.getBoundingClientRect().x, w: el.getBoundingClientRect().width})")
    mainw = page.eval_on_selector(".app-main", "el => el.getBoundingClientRect().width")
    print("rtl nav:", nav, "main width:", round(mainw))
    assert nav["w"] < 300 and nav["x"] > 1000 and mainw > 1100
    page.click("#nav-collapse")
    assert page.locator(".side-nav").is_hidden()
    page.click("#nav-open")
    page.locator('.side-nav [data-dir="ltr"]').click()

    assert not errors, errors
    print("NAV COLLAPSE CHECK PASSED")
    browser.close()
