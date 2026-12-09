"""Browser check: Team -> Boards tab — render, create, edit, members, join code.

Updated 7 Dec 2026 for the current Team workspace: the boards UI lives behind the
"Boards · N" tab (the default tab is Teams & People), cards are
`article.board-bento-card`, creation goes through the chooser (#choose-create),
and the join code is presented in #join-code-dialog after a confirm().

Owner-side only; join-by-code and approve/reject mechanics are covered by the
backend suite (tests/test_team_boards.py). Fresh DB on port 8136:
    $env:ZERO_MAGIC_DB="<temp>\team-smoke.sqlite3"; python -m uvicorn app.main:app --port 8136
    python tests/browser/check_team_boards_ui.py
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

def close_teams_dialog(page):
    """Creating a board pops the one-time join-code dialog, and editing re-renders
    behind the teams dialog. Dismiss whatever is open before clicking board actions."""
    for _ in range(4):
        if not page.evaluate("() => !!document.querySelector('dialog[open]')"):
            return
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda d: d.accept())  # join-code rotation asks confirm()
    page.goto(BASE)
    page.wait_for_load_state("networkidle")
    page.fill("#auth-username", "teamowner")
    page.fill("#auth-password", "teams-smoke-pass-1")
    if page.locator("#auth-name").is_visible():
        page.fill("#auth-name", "Team Owner")
    page.click("#auth-submit")
    page.wait_for_selector("#workspace:not([hidden])")

    # Team view -> Boards tab (the default tab is Teams & People).
    page.locator('.nav-view[data-view="team"]').click()
    page.locator('.team-tabs [role="tab"]', has_text="Boards").click()
    page.locator("#team-content .boards-panel").wait_for()
    assert page.locator("#team-content .board-bento-card", has_text="Zero Magic").count() >= 1
    print("Boards tab renders the default board")

    # Create a board through the chooser and see its info rendered.
    page.locator(".boards-panel").get_by_role("button", name="+ New board").click()
    page.wait_for_selector("#teams-dialog[open]")
    page.locator("#choose-create").click()
    page.wait_for_selector("#team-form:not([hidden])")
    page.fill("#team-name", "Orbit Squad")
    page.fill("#team-desc", "Ground and flight ops")
    page.click("#team-form-submit")
    orbit = page.locator("#team-content .board-bento-card", has_text="Orbit Squad")
    orbit.wait_for(timeout=8000)
    page.wait_for_timeout(400)  # let the create-triggered renderTeam settle
    assert "Ground and flight ops" in orbit.inner_text()
    assert "Owner" in orbit.inner_text()
    print("created board shows name + description + Owner role")
    close_teams_dialog(page)

    # Edit it (rename) through the same dialog.
    orbit.get_by_role("button", name="Edit").click()
    page.wait_for_selector("#teams-dialog[open]")
    assert page.input_value("#team-name") == "Orbit Squad"
    page.fill("#team-name", "Orbit Labs")
    page.click("#team-form-submit")
    orbit = page.locator("#team-content .board-bento-card", has_text="Orbit Labs")
    orbit.wait_for(timeout=8000)
    page.wait_for_timeout(300)
    print("edit persisted the rename")
    close_teams_dialog(page)

    # Invite / Members opens a dialog that lists the owner.
    orbit.get_by_role("button", name="Invite / Members").click()
    page.wait_for_timeout(1200)
    open_dialog = page.locator("dialog[open]").last
    assert "Team Owner" in open_dialog.inner_text(), open_dialog.inner_text()[:400]
    print("members dialog listed the owner")
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)

    # Join-code control rotates and presents the code once, in its own dialog.
    page.locator("#team-content .board-bento-card", has_text="Orbit Labs") \
        .get_by_role("button", name="Join code").click()
    page.wait_for_selector("#join-code-dialog[open]", timeout=8000)
    assert page.input_value("#join-code-value").strip(), "rotation must present a non-empty join code"
    print("rotate produced a join code:", page.input_value("#join-code-value"))

    assert not errors, errors
    print("TEAM BOARDS UI CHECK PASSED")
    browser.close()
