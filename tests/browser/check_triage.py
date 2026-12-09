"""Browser check: personal triage (priority + focus pin) end to end.

Covers the Me-row controls, the PATCH /cards/{id}/user-state wiring, the
one-focus-per-board rule after a reload, and the read-only board card marks.
Backend scoping/privacy is locked by tests/test_leader_and_triage.py; this
check is about the UI actually talking to it.
"""
import time
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8139"
for _ in range(40):
    try:
        import httpx
        if httpx.get(BASE + "/health", timeout=2).status_code == 200:
            break
    except Exception:
        time.sleep(0.5)

TITLE = "Triage this card"
SECOND = "Triage follows the pin"


def row_with(page, title):
    """The Me card row whose text contains `title`, in a retrying locator."""
    return page.locator("#me-content .card-row", has_text=title)


def wait_row(page, title, predicate, timeout=15000):
    # Explicit polling: headless Chromium throttles requestAnimationFrame, so
    # Playwright's default raf polling can take seconds between evaluations.
    page.wait_for_function(
        "([title, predicate]) => {"
        "  const row = [...document.querySelectorAll('#me-content .card-row')]"
        "    .find(r => r.textContent.includes(title));"
        "  return row ? eval(predicate) : false;"
        "}",
        arg=[title, predicate], polling=100, timeout=timeout)


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(BASE)
    page.wait_for_load_state("networkidle")

    page.fill("#auth-username", "owner2")
    page.fill("#auth-password", "triage-pass-123")
    if page.locator("#auth-name").is_visible():
        page.fill("#auth-name", "Triage Owner")
    page.click("#auth-submit")
    page.wait_for_selector("#workspace:not([hidden])")

    # Two cards, both assigned to me through the validated endpoint.
    for title in (TITLE, SECOND):
        page.click("#new-card")
        page.wait_for_selector("#create-dialog[open]")
        page.fill("#card-title", title)
        page.fill("#card-goal", "Exercise the triage controls")
        page.click("#create-dialog button[type=submit]")
        page.wait_for_selector(".board-card", timeout=10000)
        try:
            page.wait_for_selector("#card-drawer[open]", timeout=5000)
            page.locator("#card-drawer [data-close]").first.click()
        except Exception:
            pass
        page.wait_for_function("() => !document.getElementById('card-drawer').open")
    cards = page.evaluate("async () => (await (await fetch('/api/v1/cards')).json())")
    person_id = page.evaluate("async () => (await (await fetch('/api/v1/auth/me')).json()).person_id")
    for card in cards[-2:]:
        status = page.evaluate(
            "async ([id, pid]) => (await fetch(`/api/v1/cards/${id}/assignee`, "
            "{method:'PATCH', headers:{'Content-Type':'application/json'},"
            " body: JSON.stringify({person_id: pid})})).status",
            [card["id"], person_id])
        assert status in (200, 201), status

    page.locator('.nav-view[data-view="me"]').click()
    page.wait_for_selector("#me-content .card-row")

    # Priority: select High, then assert the chip and the persisted control.
    row = row_with(page, TITLE)
    row.get_by_label(f"Priority for {TITLE}").select_option("high")
    wait_row(page, TITLE, "row.querySelector('.triage-priority')?.textContent === 'High'")
    page.locator(".toast", has_text="Priority updated").wait_for(timeout=5000)
    assert row.get_by_label(f"Priority for {TITLE}").input_value() == "high"

    # Focus pin: the row gains the pill and the button becomes a toggle.
    row.get_by_role("button", name=f"Pin {TITLE} as today's focus").click()
    wait_row(page, TITLE, "row.querySelector('.triage-focus-pill') !== null")
    page.locator(".toast", has_text="Pinned for today").wait_for(timeout=5000)
    row.get_by_role("button", name=f"Unpin {TITLE}").wait_for()

    # One focus per board: pinning the second card moves the star off the first.
    row_with(page, SECOND).get_by_role("button", name=f"Pin {SECOND} as today's focus").click()
    wait_row(page, TITLE, "row.querySelector('.triage-focus-pill') === null")
    wait_row(page, SECOND, "row.querySelector('.triage-focus-pill') !== null")

    # Reload: the private state is on the server, so both marks survive.
    page.reload()
    page.wait_for_selector("#workspace:not([hidden])")
    page.locator('.nav-view[data-view="me"]').click()
    page.wait_for_selector("#me-content .card-row")
    row = row_with(page, TITLE)
    row.locator(".triage-priority").wait_for()
    assert row.locator(".triage-priority").text_content() == "High"
    assert row.get_by_label(f"Priority for {TITLE}").input_value() == "high"
    row_with(page, SECOND).locator(".triage-focus-pill").wait_for()

    # The board shows the read-only marks (chip + star), not the controls.
    page.locator('.nav-view[data-view="board"]').click()
    card = page.locator(".board-card", has_text=TITLE)
    card.locator(".triage-priority").wait_for()
    assert card.locator(".triage-priority").text_content() == "High"
    assert card.locator(".triage-focus-mark").count() == 0
    page.locator(".board-card", has_text=SECOND).locator(".triage-focus-mark").wait_for()
    assert page.locator("#board .triage-select").count() == 0

    assert not errors, errors
    print("TRIAGE BROWSER CHECK PASSED")
    browser.close()
