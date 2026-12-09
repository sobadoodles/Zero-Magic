"""Step-1 browser check: inline reply on a Me-view card row, end to end.

Covers what backend tests cannot: the row wiring, the reply form, and the
comment landing in Recent comments — all through the UI, no mocked model.
Inline approvals exercise the same actOnProposal wiring as the chat dialog
confirm, which 32 backend tests already cover; here we assert the page
renders the approval block cleanly instead.
"""
import time
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8131"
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

    page.fill("#auth-username", "owner2")
    page.fill("#auth-password", "step-one-pass-123")
    if page.locator("#auth-name").is_visible():
        page.fill("#auth-name", "Saba Two")
    page.click("#auth-submit")
    page.wait_for_selector("#workspace:not([hidden])")

    # Create a card, then assign it to me straight through the validated
    # PATCH endpoint (cookies ride automatically) — the point of this check
    # is the reply widget, not dialog juggling.
    page.click("#new-card")
    page.wait_for_selector("#create-dialog[open]")
    page.fill("#card-title", "Ship inline reply")
    page.fill("#card-goal", "Reply from the Me dashboard")
    page.click("#create-dialog button[type=submit]")
    page.wait_for_selector(".board-card", timeout=10000)
    # The app opens the fresh card's drawer itself (async); close it via its own
    # close button once it appears, rather than racing it with Escape.
    try:
        page.wait_for_selector("#card-drawer[open]", timeout=5000)
        page.locator("#card-drawer [data-close]").first.click()
    except Exception:
        pass
    page.wait_for_function("() => !document.getElementById('card-drawer').open")
    cards_r = page.evaluate("async () => (await (await fetch('/api/v1/cards')).json())")
    cid = cards_r[-1]["id"]
    person_id = page.evaluate("async () => (await (await fetch('/api/v1/auth/me')).json()).person_id")
    assigned = page.evaluate(
        "async ([id, pid]) => (await fetch(`/api/v1/cards/${id}/assignee`, "
        "{method:'PATCH', headers:{'Content-Type':'application/json'},"
        " body: JSON.stringify({person_id: pid})})).status",
        [cid, person_id])
    assert assigned in (200, 201), assigned

    # Me view: reply affordance on the card row.
    page.locator('.nav-view[data-view="me"]').click()
    page.wait_for_selector("#me-content .card-row")
    row = page.locator("#me-content .card-row", has_text="Ship inline reply")
    row.get_by_role("button", name="Reply on Ship inline reply").click()
    page.wait_for_selector("#me-content .inline-reply textarea")
    page.fill("#me-content .inline-reply textarea", "Replied straight from the dashboard.")
    page.click("#me-content .inline-reply .button-primary")

    page.wait_for_selector("#message:not(:empty)")
    print("notice:", page.locator("#message").text_content().strip())
    assert "Comment added" in page.locator("#message").text_content()
    # renderMe() re-renders the whole view async after the POST; wait for the
    # new comment to actually appear in Recent comments rather than sleeping.
    page.locator("#me-content", has_text="Replied straight from the dashboard").wait_for(timeout=5000)
    body = page.locator("#me-content").text_content()
    assert "Replied straight from the dashboard" in body, body[:400]

    # Approval block renders its honest empty state (no dead buttons).
    assert "Nothing waiting" in body

    # Toggle: after the reply, renderMe() rebuilt the row with no open form.
    # Opening Reply shows the form; opening it again collapses it.
    assert page.locator("#me-content .inline-reply").count() == 0, "form should be gone after re-render"
    row.get_by_role("button", name="Reply on Ship inline reply").click()
    page.wait_for_selector("#me-content .inline-reply textarea")
    row.get_by_role("button", name="Reply on Ship inline reply").click()
    page.wait_for_timeout(100)
    assert page.locator("#me-content .inline-reply").count() == 0

    assert not errors, errors
    print("STEP-1 BROWSER CHECK PASSED")
    browser.close()
