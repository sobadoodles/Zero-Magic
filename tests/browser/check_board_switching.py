"""Browser check: the sidebar board switcher changes which board you work in.

Owner creates a second board and a card in it; switching the dropdown reloads the
page and shows ONLY that board's cards; switching back shows the home cards again.
Also asserts a single-board account gets a disabled (no-op) switcher.

Fresh DB on port 8138:
    $env:ZERO_MAGIC_DB="<temp>\board-switch.sqlite3"; python -m uvicorn app.main:app --port 8138
    python tests/browser/check_board_switching.py
"""
import time
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8138"
for _ in range(40):
    try:
        import httpx
        if httpx.get(BASE + "/health", timeout=2).status_code == 200:
            break
    except Exception:
        time.sleep(0.5)


def make_card(page, title):
    return page.evaluate("""async (title) => {
      const r = await fetch('/api/v1/cards', {method:'POST',
        headers:{'Content-Type':'application/json'}, body: JSON.stringify({title, goal:'G'})});
      if (!r.ok) throw new Error('create card failed: ' + r.status + ' ' + (await r.text()).slice(0,200));
      return (await r.json()).id;
    }""", title)


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(BASE)
    page.wait_for_load_state("networkidle")
    page.fill("#auth-username", "switchowner")
    page.fill("#auth-password", "board-switch-pass-1")
    if page.locator("#auth-name").is_visible():
        page.fill("#auth-name", "Switch Owner")
    page.click("#auth-submit")
    page.wait_for_selector("#workspace:not([hidden])")
    page.wait_for_function("() => document.querySelectorAll('#board-switcher option').length > 0")

    # One board -> the switcher is present but disabled (nothing to switch to).
    assert page.locator("#board-switcher").is_disabled()
    make_card(page, "Home card")

    # Create a second board via the API, then let the switcher re-read its boards.
    board_id = page.evaluate("""async () => {
      const r = await fetch('/api/v1/team-boards', {method:'POST',
        headers:{'Content-Type':'application/json'},
        body: JSON.stringify({name:'Orbit', description:'second board'})});
      return (await r.json()).board.id;
    }""")
    page.evaluate("() => loadBoardSwitcher()")
    page.wait_for_timeout(600)
    assert page.locator("#board-switcher option").count() == 2
    assert not page.locator("#board-switcher").is_disabled()

    # Work in Orbit: switch, the page reloads, and a card made there is stamped Orbit.
    with page.expect_navigation():
        page.select_option("#board-switcher", str(board_id))
    page.wait_for_selector("#workspace:not([hidden])")
    page.wait_for_function("() => document.querySelectorAll('#board-switcher option').length > 0")
    assert page.locator("#board-switcher").input_value() == str(board_id)
    make_card(page, "Orbit card")
    page.reload()
    page.wait_for_selector("#workspace:not([hidden])")
    page.wait_for_timeout(800)
    board_text = page.locator("#board").inner_text()
    assert "Orbit card" in board_text and "Home card" not in board_text, board_text[:300]
    print("switching to Orbit shows only Orbit cards")

    # And back: the home board's card is still there, untouched.
    options = page.locator("#board-switcher option").all()
    other = [o.get_attribute("value") for o in options if o.get_attribute("value") != str(board_id)][0]
    with page.expect_navigation():
        page.select_option("#board-switcher", other)
    page.wait_for_selector("#workspace:not([hidden])")
    page.wait_for_function("() => document.querySelectorAll('#board-switcher option').length > 0")
    page.wait_for_timeout(800)
    board_text = page.locator("#board").inner_text()
    assert "Home card" in board_text and "Orbit card" not in board_text, board_text[:300]
    print("switching back shows only home cards")

    assert not errors, errors
    print("BOARD SWITCHER CHECK PASSED")
    browser.close()
