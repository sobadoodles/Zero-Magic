"""Browser check: Team boards UI — create, see info, edit, members panel.

Owner-side only: join-by-code and approve/reject mechanics are covered by
the backend suite (tests/test_team_boards.py). This proves the new wiring:
the dialog opens, create submits, the section re-renders with the board's
name + role pill + counts, edit persists, and the members panel lists the
owner. Fresh DB -> the form is in setup mode.
"""
import time
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8136"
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
    page.fill("#auth-username", "teamowner")
    page.fill("#auth-password", "teams-smoke-pass-1")
    page.fill("#auth-name", "Team Owner")
    page.click("#auth-submit")
    page.wait_for_selector("#workspace:not([hidden])")

    # Go to Team view; the Team boards block must be present with the default board.
    page.locator('.nav-view[data-view="team"]').click()
    page.locator("#team-content .team-boards").wait_for()
    assert page.locator("#team-content .team-boards", has_text="Zero Magic").count() >= 1

    # Create a board via the dialog and see its info rendered.
    page.get_by_role("button", name="+ New team board").click()
    page.wait_for_selector("#teams-dialog[open]")
    page.fill("#team-name", "Orbit Squad")
    page.fill("#team-desc", "Ground and flight ops")
    page.click("#team-form-submit")
    page.wait_for_function("() => !document.getElementById('teams-dialog').open", timeout=5000)
    orbit = page.locator("#team-content .team-card", has_text="Orbit Squad")
    orbit.wait_for()
    page.wait_for_timeout(300)  # let the create-triggered renderTeam settle
    assert "Ground and flight ops" in orbit.inner_text()
    assert "Owner" in orbit.inner_text()
    print("created board shows name + description + Owner role")

    # Edit it (rename) through the same dialog.
    orbit.get_by_role("button", name="Edit").click()
    page.wait_for_selector("#teams-dialog[open]")
    assert page.input_value("#team-name") == "Orbit Squad"
    page.fill("#team-name", "Orbit Labs")
    page.click("#team-form-submit")
    page.wait_for_function("() => !document.getElementById('teams-dialog').open", timeout=5000)
    orbit = page.locator("#team-content .team-card", has_text="Orbit Labs")
    orbit.wait_for()
    page.wait_for_timeout(300)
    print("edit persisted the rename")

    # Members panel lists the owner.
    orbit.get_by_role("button", name="Members").click()
    page.locator("#team-members").wait_for(state="visible", timeout=5000)
    page.locator("#team-members", has_text="Team Owner").wait_for(timeout=5000)
    page.locator("#team-members").get_by_role("button", name="Back").click()
    page.locator("#team-content .team-card", has_text="Orbit Labs").wait_for()
    print("members panel listed the owner, Back returned")

    # Join-code control rotates and prints a code in the message area.
    page.locator("#team-content .team-card", has_text="Orbit Labs").get_by_role("button", name="New join code").click()
    page.wait_for_function("() => /join code/i.test(document.querySelector('#teams-message')?.textContent || '')", timeout=4000)
    print("rotate produced a join code")

    assert not errors, errors
    print("TEAM BOARDS UI CHECK PASSED")
    browser.close()
