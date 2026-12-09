"""Browser check: the review queue (validation screen), end to end.

Covers what backend tests cannot: the Validation column's shortcut, the
grouped queue, the advisory empty-review state, and the human decision
(Pass to Done / Send back to Building) with its note posted as a comment.
Starting a real review would spend model quota, so the review *findings*
rendering is covered by tests/test_reviewer.py (assembly) and the eval.
"""
import time
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8140"
for _ in range(40):
    try:
        import httpx
        if httpx.get(BASE + "/health", timeout=2).status_code == 200:
            break
    except Exception:
        time.sleep(0.5)

TO_DONE = "Ready for the final call"
TO_BACK = "Needs another pass"
IN_CHECKS = "Still in checks"


def row_with(page, title):
    return page.locator("#validation-body .review-row", has_text=title)


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(BASE)
    page.wait_for_load_state("networkidle")

    page.fill("#auth-username", "owner2")
    page.fill("#auth-password", "validation-pass-123")
    if page.locator("#auth-name").is_visible():
        page.fill("#auth-name", "Validation Owner")
    page.click("#auth-submit")
    page.wait_for_selector("#workspace:not([hidden])")

    # Three cards straight to their stages through the validated endpoint.
    def make(title, stages):
        cid = page.evaluate(
            "async title => (await (await fetch('/api/v1/cards', {method:'POST',"
            " headers:{'Content-Type':'application/json'}, body: JSON.stringify({title, goal:'G'})})).json()).id",
            title)
        for stage in stages:
            status = page.evaluate(
                "async ([id, stage]) => (await fetch(`/api/v1/cards/${id}/stage`, {method:'PATCH',"
                " headers:{'Content-Type':'application/json'}, body: JSON.stringify({stage})})).status",
                [cid, stage])
            assert status == 200, (title, stage, status)
        return cid

    done_id = make(TO_DONE, ["Ready", "Building", "Checks", "Validation"])
    back_id = make(TO_BACK, ["Ready", "Building", "Checks", "Validation"])
    checks_id = make(IN_CHECKS, ["Ready", "Building", "Checks"])

    # The cards were made through the API, so reload once: the board must show
    # them (and the Validation column must be expanded, not a 48px strip).
    page.reload()
    page.wait_for_selector("#workspace:not([hidden])")
    page.wait_for_selector(".board-card", timeout=10000)

    # The Validation column header owns the shortcut.
    page.locator('.board-column[data-stage="Validation"]').locator(
        "button[aria-label='Open the review queue']").click()
    page.wait_for_selector("#validation-dialog[open]")
    page.wait_for_selector("#validation-body .review-row")

    body = page.locator("#validation-body").text_content()
    assert "In checks (1)" in body and "Awaiting your decision (2)" in body
    assert "No review yet" in body  # advisory empty state, not a fake verdict
    row_with(page, IN_CHECKS).get_by_role("button", name="Run review").wait_for()
    # Only the human-decision group carries the note + stage actions.
    assert row_with(page, IN_CHECKS).locator(".review-note").count() == 0
    assert row_with(page, TO_DONE).locator(".review-note").count() == 1

    # Send one back: Validation -> Building, note becomes a comment.
    row = row_with(page, TO_BACK)
    row.locator(".review-note").fill("Please tighten the error handling.")
    row.get_by_role("button", name=f"Send {TO_BACK} back to Building").click()
    page.wait_for_function(
        "title => !document.querySelector('#validation-body').textContent.includes(title)",
        arg=TO_BACK, polling=100, timeout=15000)
    stage = page.evaluate(
        "async id => (await (await fetch(`/api/v1/cards/${id}`)).json()).stage", back_id)
    assert stage == "Building", stage

    # Pass the other: Validation -> Done.
    row = row_with(page, TO_DONE)
    row.locator(".review-note").fill("Reviewed together - good to ship.")
    row.get_by_role("button", name=f"Pass {TO_DONE} to Done").click()
    page.wait_for_function(
        "title => !document.querySelector('#validation-body').textContent.includes(title)",
        arg=TO_DONE, polling=100, timeout=15000)
    stage = page.evaluate(
        "async id => (await (await fetch(`/api/v1/cards/${id}`)).json()).stage", done_id)
    assert stage == "Done", stage

    # Both notes landed as ordinary comments on the right cards.
    for cid, note in ((back_id, "Please tighten the error handling."),
                      (done_id, "Reviewed together - good to ship.")):
        comments = page.evaluate(
            "async id => (await (await fetch(`/api/v1/cards/${id}/comments`)).json())", cid)
        assert any(note in (item.get("text") or "") for item in comments), comments

    # Empty state once the queue drains (the Checks card stays, so close it first).
    assert row_with(page, IN_CHECKS).count() == 1
    page.locator("#validation-dialog [data-close]").first.click()
    page.wait_for_function("() => !document.getElementById('validation-dialog').open")
    page.evaluate("async id => await fetch(`/api/v1/cards/${id}/stage`, {method:'PATCH',"
                  " headers:{'Content-Type':'application/json'}, body: JSON.stringify({stage:'Validation'})})", checks_id)
    page.reload()  # an empty Validation column collapses to a strip without the header shortcut
    page.wait_for_selector("#workspace:not([hidden])")
    page.wait_for_selector(".board-card", timeout=10000)
    page.locator('.board-column[data-stage="Validation"]').locator(
        "button[aria-label='Open the review queue']").click()
    page.wait_for_selector("#validation-body .review-row")
    assert "Awaiting your decision (1)" in page.locator("#validation-body").text_content()

    assert not errors, errors
    print("VALIDATION SCREEN BROWSER CHECK PASSED")
    browser.close()

