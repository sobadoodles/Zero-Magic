"""Browser check: the card drawer's "Agent runs" panel and the "Run agent" button.

Covers the UI wiring only, so it spends NO model quota and opens NO real PR:
the run row is seeded through the same API the worker uses
(POST /api/v1/runner/runs), and the button is asserted for presence and
enabled/disabled state, never clicked. The live click-through (button -> real
PR) was verified separately on 7 Dec 2026 against a throwaway card.

Fresh DB on port 8137:
    $env:ZERO_MAGIC_DB="<temp>\agent-runs.sqlite3"; python -m uvicorn app.main:app --port 8137
    python tests/browser/check_card_agent_runs.py
"""
import time
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8137"
PR = "https://github.com/sobadoodles/Zero-Magic/pull/999"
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
    page.fill("#auth-username", "runsowner")
    page.fill("#auth-password", "agent-runs-pass-1")
    page.fill("#auth-name", "Runs Owner")
    page.click("#auth-submit")
    page.wait_for_selector("#workspace:not([hidden])")

    cid = page.evaluate("""async () => {
      const r = await fetch('/api/v1/cards', {method:'POST',
        headers:{'Content-Type':'application/json'},
        body: JSON.stringify({title:'Panel card', goal:'See the run panel'})});
      return (await r.json()).id;
    }""")
    seeded = page.evaluate("""async ([cardId, pr]) => {
      const r = await fetch('/api/v1/runner/runs', {method:'POST',
        headers:{'Content-Type':'application/json'},
        body: JSON.stringify({run_id:'ui-seeded-run', card_id:cardId, status:'passed',
          pr_url:pr, pr_number:999, session_id:'ses_ui', cost:0.0123,
          created_at: Date.now()/1000, finished_at: Date.now()/1000, log:'seeded'})});
      return r.status;
    }""", [cid, PR])
    assert seeded == 201, seeded

    page.evaluate("(id) => openCard(id)", cid)
    page.wait_for_selector("#card-drawer[open]")
    page.wait_for_selector("#card-runs-section:not([hidden])")
    row = page.locator("#card-runs-list .run-row").first
    assert "passed" in row.inner_text().lower()
    assert "$0.0123" in row.inner_text()
    link = page.locator("#card-runs-list a").first
    assert link.get_attribute("href") == PR
    assert "PR #999" in link.inner_text()
    print("panel renders status, cost and the PR link")

    # Spec card: the button is shown to the owner but disabled until Ready.
    btn = page.locator("#run-agent-btn")
    assert btn.is_visible() and not btn.is_enabled()
    page.keyboard.press("Escape")
    page.evaluate("""async (id) => {
      await fetch(`/api/v1/cards/${id}/stage`, {method:'PATCH',
        headers:{'Content-Type':'application/json'}, body: JSON.stringify({stage:'Ready'})});
    }""", cid)
    page.evaluate("(id) => openCard(id)", cid)
    page.wait_for_selector("#card-drawer[open]")
    page.wait_for_timeout(1200)
    assert page.locator("#run-agent-btn").is_enabled(), "a Ready card with no active run must be runnable"
    print("button is disabled off-Ready and enabled on a Ready card")

    assert not errors, errors
    print("AGENT RUNS PANEL CHECK PASSED")
    browser.close()
