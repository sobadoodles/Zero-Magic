"""Scoped skills, account lookup, direct add and role switching.

The global profile lives on `people`. A `member_profiles` row *replaces* skills
and responsibility for exactly one board or one project and is never copied back,
so resetting is a DELETE. These tests lock that contract, the access rules that
make it safe (self, project creator, board owner or workspace owner), the
account-lookup surface the People dialog uses, and the AI precedence rule
(scoped override first, global profile as fallback).
"""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import assistant, member_profiles, storage
from app.main import app

PASSWORD = "test-passphrase-12345"


@pytest.fixture(autouse=True)
def reset_workspace():
    with storage.lock, storage.connection() as db:
        for table in ("member_profiles", "card_events", "alerts", "comment_reads",
                      "board_members", "team_boards", "audit_log", "api_tokens",
                      "sessions", "invitations", "users", "login_attempts",
                      "prd_generation_requests", "prd_revisions", "prds", "model_calls",
                      "proposals", "comments", "cards", "people", "projects", "counters"):
            db.execute(f"DELETE FROM {table}")
    for records in (storage.cards, storage.people, storage.comments,
                    storage.proposals, storage.prds, storage.projects):
        records.clear()
    storage.card_ids = storage.Counter(1)
    storage.person_ids = storage.Counter(1)
    storage.comment_ids = storage.Counter(1)
    yield
    with storage.lock, storage.connection() as db:
        for table in ("member_profiles", "card_events", "alerts", "comment_reads",
                      "board_members", "team_boards", "audit_log", "api_tokens",
                      "sessions", "invitations", "users", "login_attempts",
                      "prd_generation_requests", "prd_revisions", "prds", "model_calls",
                      "proposals", "comments", "cards", "people", "projects", "counters"):
            db.execute(f"DELETE FROM {table}")


def workspace():
    client = TestClient(app)
    response = client.post("/api/v1/auth/setup",
                           json={"username": "owner", "password": PASSWORD, "name": "Saba"})
    assert response.status_code == 201, response.text
    return client, response.json()


def account(username, name, skills=("Python",), responsibility="Generalist"):
    client = TestClient(app)
    response = client.post("/api/v1/auth/register", json={
        "name": name, "username": username, "password": PASSWORD,
        "skills": list(skills), "responsibility": responsibility,
    })
    assert response.status_code == 201, response.text
    return client, response.json()


def new_board(owner, name="Atlas"):
    response = owner.post("/api/v1/team-boards", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["board"]


def add(owner, board_id, user_id, role="member"):
    return owner.post(f"/api/v1/team-boards/{board_id}/members",
                      json={"user_id": user_id, "role": role})


def search(client, q, board_id=None):
    params = {"q": q}
    if board_id is not None:
        params["board_id"] = board_id
    return client.get("/api/v1/users/search", params=params)


# --------------------------------------------------------------- account lookup

def test_search_needs_an_account_and_a_role():
    boss, _ = workspace()
    mina, _ = account("mina", "Mina Kargar")
    assert search(TestClient(app), "mina").status_code == 401
    # A plain member with no board scope cannot enumerate the workspace.
    assert search(mina, "mina").status_code == 403
    assert search(boss, "mina").status_code == 200


def test_search_matches_handle_name_and_skill_and_flags_membership():
    boss, owner_user = workspace()
    board = new_board(boss)
    mina, mina_user = account("mina", "Mina Kargar", skills=["QA", "Playwright"])

    by_handle = search(boss, "min").json()["users"]
    assert [u["username"] for u in by_handle] == ["mina"]
    assert by_handle[0]["in_board"] is False and by_handle[0]["is_owner"] is False

    assert [u["username"] for u in search(boss, "kargar").json()["users"]] == ["mina"]
    assert [u["username"] for u in search(boss, "playwright").json()["users"]] == ["mina"]
    # The handle is stored without the "@"; the query may still carry it.
    assert [u["username"] for u in search(boss, "@mina").json()["users"]] == ["mina"]
    # The owner is labelled, so the UI can pin an Owner badge.
    owner_row = [u for u in search(boss, "owner").json()["users"] if u["user_id"] == owner_user["id"]][0]
    assert owner_row["is_owner"] is True and owner_row["is_self"] is True

    assert add(boss, board["id"], mina_user["id"]).status_code == 201
    row = search(boss, "mina", board["id"]).json()["users"][0]
    assert row["in_board"] is True and row["board_status"] == "active" and row["board_role"] == "member"
    # An empty query is a bounded roster, not an error.
    assert len(search(boss, "", board["id"]).json()["users"]) == 2


def test_a_leader_searches_only_inside_their_board():
    boss, _ = workspace()
    board = new_board(boss)
    lead, lead_user = account("leila", "Leila Nouri")
    add(boss, board["id"], lead_user["id"])
    boss.patch(f"/api/v1/team-boards/{board['id']}/members/{lead_user['id']}", json={"role": "leader"})

    assert search(lead, "min", board["id"]).status_code == 200
    # No global roster for a non-admin, even a leader.
    assert search(lead, "min").status_code == 403

    plain, plain_user = account("sara", "Sara Musavi")
    add(boss, board["id"], plain_user["id"])
    assert search(plain, "min", board["id"]).status_code == 403

    stranger, _ = account("ali", "Ali Rezaei")
    # A board the caller cannot see answers 404, so ids cannot be probed.
    assert search(stranger, "min", board["id"]).status_code == 404


# --------------------------------------------------------------- direct add

def test_owner_add_is_direct_and_a_leader_add_waits_for_approval():
    boss, _ = workspace()
    board = new_board(boss)
    lead, lead_user = account("leila", "Leila Nouri")
    add(boss, board["id"], lead_user["id"])
    boss.patch(f"/api/v1/team-boards/{board['id']}/members/{lead_user['id']}", json={"role": "leader"})
    mina, mina_user = account("mina", "Mina Kargar")

    direct = add(boss, board["id"], mina_user["id"])
    assert direct.status_code == 201 and direct.json()["status"] == "active"
    # Re-adding is idempotent and never duplicates the row.
    assert add(boss, board["id"], mina_user["id"]).json()["message"] == "Already a member."

    sara, sara_user = account("sara", "Sara Musavi")
    pending = add(lead, board["id"], sara_user["id"])
    assert pending.status_code == 201 and pending.json()["status"] == "pending"
    roster = boss.get(f"/api/v1/team-boards/{board['id']}/members").json()
    sara_row = [m for m in roster["members"] if m["username"] == "sara"][0]
    assert sara_row["status"] == "pending"
    # A leader may approve a pending join (Phase 2 Leader power); the owner is
    # no longer the only decision-maker.
    approved = lead.post(f"/api/v1/team-boards/{board['id']}/requests/{sara_user['id']}/approve",
                         json={})
    assert approved.status_code == 200 and approved.json()["status"] == "active"


def test_plain_members_cannot_add_and_missing_accounts_are_404():
    boss, _ = workspace()
    board = new_board(boss)
    mina, mina_user = account("mina", "Mina Kargar")
    add(boss, board["id"], mina_user["id"])
    sara, sara_user = account("sara", "Sara Musavi")
    assert add(mina, board["id"], sara_user["id"]).status_code == 403
    assert add(boss, board["id"], 9999).status_code == 404


# --------------------------------------------------------------- role switch

def test_role_switch_allows_leaders_but_never_touches_the_owner_row():
    boss, owner_user = workspace()
    created = boss.post("/api/v1/team-boards", json={"name": "Atlas"}).json()
    board_id = created["board"]["id"]
    mina, mina_user = account("mina", "Mina Kargar")
    add(boss, board_id, mina_user["id"])

    promoted = boss.patch(f"/api/v1/team-boards/{board_id}/members/{mina_user['id']}",
                          json={"role": "leader"})
    assert promoted.status_code == 200 and promoted.json()["role"] == "leader"
    assert boss.get(f"/api/v1/team-boards/{board_id}/members").json()["caller_role"] == "owner"

    # The owner role is immutable through this route.
    assert boss.patch(f"/api/v1/team-boards/{board_id}/members/{owner_user['id']}",
                      json={"role": "leader"}).status_code == 422
    # A leader may demote or promote members, themselves included; demoting
    # themselves immediately drops the powers.
    assert mina.patch(f"/api/v1/team-boards/{board_id}/members/{mina_user['id']}",
                      json={"role": "member"}).status_code == 200
    assert mina.patch(f"/api/v1/team-boards/{board_id}/members/{mina_user['id']}",
                      json={"role": "leader"}).status_code == 403
    # The owner can restore the leader role.
    assert boss.patch(f"/api/v1/team-boards/{board_id}/members/{mina_user['id']}",
                      json={"role": "leader"}).status_code == 200
    # Invalid roles are rejected by the schema.
    assert boss.patch(f"/api/v1/team-boards/{board_id}/members/{mina_user['id']}",
                      json={"role": "owner"}).status_code == 422
    # Unknown members are 404, and a pending request must be approved first.
    assert boss.patch(f"/api/v1/team-boards/{board_id}/members/9999",
                      json={"role": "leader"}).status_code == 404
    sara, sara_user = account("sara", "Sara Musavi")
    # A leader's addition stays pending until the owner or a leader decides.
    assert add(mina, board_id, sara_user["id"]).json()["status"] == "pending"
    assert boss.patch(f"/api/v1/team-boards/{board_id}/members/{sara_user['id']}",
                      json={"role": "leader"}).status_code == 409


# --------------------------------------------------------------- board overrides

def test_board_override_replaces_skills_inside_the_board_only():
    boss, owner_user = workspace()
    board = new_board(boss)
    mina, mina_user = account("mina", "Mina Kargar", skills=["Python"], responsibility="Generalist")
    add(boss, board["id"], mina_user["id"])
    base = f"/api/v1/team-boards/{board['id']}/members/{mina_user['id']}/skills"

    saved = boss.put(base, json={"skills": ["Django", "Postgres"], "responsibility": "API owner"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["overridden"] is True
    assert saved.json()["skills"] == ["Django", "Postgres"]
    assert saved.json()["updated_by"] == owner_user["id"]
    assert saved.json()["updated_at"]

    roster = mina.get(f"/api/v1/team-boards/{board['id']}/members").json()
    mine = [m for m in roster["members"] if m["username"] == "mina"][0]
    assert mine["skills"] == ["Django", "Postgres"] and mine["overridden"] is True
    assert mine["global_skills"] == ["Python"]  # the fallback is still visible

    # The global profile is untouched; the override is reported as a scoped fact.
    person = [p for p in boss.get("/api/v1/people").json() if p["username"] == "mina"][0]
    assert person["skills"] == ["Python"] and person["responsibility"] == "Generalist"
    assert person["scoped_skills"][f"board:{board['id']}"] == {
        "skills": ["Django", "Postgres"], "responsibility": "API owner"}

    reset = boss.delete(base)
    assert reset.status_code == 200 and reset.json()["overridden"] is False
    assert reset.json()["skills"] == ["Python"]
    mine = [m for m in mina.get(f"/api/v1/team-boards/{board['id']}/members").json()["members"]
            if m["username"] == "mina"][0]
    assert mine["overridden"] is False and mine["skills"] == ["Python"]
    assert f"board:{board['id']}" not in [
        p for p in boss.get("/api/v1/people").json() if p["username"] == "mina"][0]["scoped_skills"]

    with storage.connection() as db:
        actions = [row["action"] for row in db.execute(
            "SELECT action FROM audit_log WHERE board_id=? ORDER BY id", (board["id"],))]
    assert "board.member_skills" in actions and "board.member_skills_reset" in actions


def test_board_override_permissions_are_self_or_owner():
    boss, _ = workspace()
    board = new_board(boss)
    mina, mina_user = account("mina", "Mina Kargar")
    add(boss, board["id"], mina_user["id"])
    owner_id = boss.get("/api/v1/auth/me").json()["id"]
    base = f"/api/v1/team-boards/{board['id']}/members"

    # A member may describe their own work in that team.
    own = mina.put(f"{base}/{mina_user['id']}/skills",
                   json={"skills": ["QA"], "responsibility": "Tests"})
    assert own.status_code == 200 and own.json()["updated_by"] == mina_user["id"]
    # ...but not rewrite someone else's.
    assert mina.put(f"{base}/{owner_id}/skills",
                    json={"skills": ["Hijack"], "responsibility": ""}).status_code == 403
    assert mina.delete(f"{base}/{owner_id}/skills").status_code == 403

    # A stranger to the board gets 404 for the board itself.
    ali, ali_user = account("ali", "Ali Rezaei")
    assert ali.put(f"{base}/{ali_user['id']}/skills",
                   json={"skills": ["X"], "responsibility": ""}).status_code == 404


def test_board_override_requires_an_active_member():
    boss, _ = workspace()
    created = boss.post("/api/v1/team-boards", json={"name": "Orbit"}).json()
    board_id = created["board"]["id"]
    sara, sara_user = account("sara", "Sara Musavi")
    # Simulate a pending membership row (e.g. a legacy join request or a
    # leader's addition awaiting the owner's decision).
    with storage.lock, storage.transaction() as db:
        db.execute("INSERT INTO board_members VALUES (?,?,?,?,?,?)",
                   (board_id, sara_user["id"], "member", "pending", 0, None))
    pending = boss.put(f"/api/v1/team-boards/{board_id}/members/{sara_user['id']}/skills",
                       json={"skills": ["X"], "responsibility": ""})
    assert pending.status_code == 404
    assert "active member" in pending.json()["detail"]

    # A non-member is 404 as well.
    ali, ali_user = account("ali", "Ali Rezaei")
    assert boss.put(f"/api/v1/team-boards/{board_id}/members/{ali_user['id']}/skills",
                    json={"skills": ["X"], "responsibility": ""}).status_code == 404


def test_removing_a_member_drops_their_board_override():
    boss, _ = workspace()
    board = new_board(boss)
    mina, mina_user = account("mina", "Mina Kargar")
    add(boss, board["id"], mina_user["id"])
    assert boss.put(f"/api/v1/team-boards/{board['id']}/members/{mina_user['id']}/skills",
                    json={"skills": ["Django"], "responsibility": "API"}).status_code == 200
    assert boss.delete(f"/api/v1/team-boards/{board['id']}/members/{mina_user['id']}").status_code == 200
    with storage.connection() as db:
        left = db.execute("SELECT count(*) FROM member_profiles WHERE scope='board' AND scope_id=?",
                          (str(board["id"]),)).fetchone()[0]
    assert left == 0
    # Re-adding starts from the global profile, not a stale override.
    add(boss, board["id"], mina_user["id"])
    mine = [m for m in boss.get(f"/api/v1/team-boards/{board['id']}/members").json()["members"]
            if m["username"] == "mina"][0]
    assert mine["overridden"] is False and mine["skills"] == ["Python"]


# --------------------------------------------------------------- project overrides

def test_project_override_is_scoped_and_never_copied_back():
    boss, owner_user = workspace()
    mina, mina_user = account("mina", "Mina Kargar", skills=["Python"], responsibility="Generalist")
    project = boss.post("/api/v1/projects", json={"name": "Atlas", "color": "teal"}).json()
    pid = project["id"]
    base = f"/api/v1/projects/{pid}/members/{mina_user['id']}/skills"

    saved = boss.put(base, json={"skills": ["FastAPI", "SQLite"], "responsibility": "Backend"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["scope"] == "project" and saved.json()["overridden"] is True
    assert saved.json()["updated_by"] == owner_user["id"]

    person = [p for p in boss.get("/api/v1/people").json() if p["username"] == "mina"][0]
    assert person["skills"] == ["Python"]  # global unchanged
    assert person["scoped_skills"][f"project:{pid}"]["skills"] == ["FastAPI", "SQLite"]

    # The person can override their own project description.
    mine = mina.put(base, json={"skills": ["Django"], "responsibility": "API"})
    assert mine.status_code == 200 and mine.json()["updated_by"] == mina_user["id"]

    reset = mina.delete(base)
    assert reset.status_code == 200 and reset.json()["overridden"] is False
    assert reset.json()["skills"] == ["Python"]
    person = [p for p in boss.get("/api/v1/people").json() if p["username"] == "mina"][0]
    assert f"project:{pid}" not in person["scoped_skills"]


def test_project_override_permissions_and_unknown_project():
    boss, _ = workspace()
    mina, mina_user = account("mina", "Mina Kargar")
    sara, sara_user = account("sara", "Sara Musavi")
    project = boss.post("/api/v1/projects", json={"name": "Atlas", "color": "teal"}).json()
    pid = project["id"]
    base = f"/api/v1/projects/{pid}/members/{sara_user['id']}/skills"

    # A teammate cannot rewrite another teammate's project skills.
    assert mina.put(base, json={"skills": ["X"], "responsibility": ""}).status_code == 403
    # The project creator (here the owner) can.
    assert boss.put(base, json={"skills": ["X"], "responsibility": ""}).status_code == 200
    # Unknown project -> 404, never a silent global write.
    assert boss.put(f"/api/v1/projects/{uuid4()}/members/{mina_user['id']}/skills",
                    json={"skills": ["X"], "responsibility": ""}).status_code == 404


def test_deleting_a_project_removes_its_overrides():
    boss, _ = workspace()
    mina, mina_user = account("mina", "Mina Kargar")
    project = boss.post("/api/v1/projects", json={"name": "Atlas", "color": "teal"}).json()
    pid = project["id"]
    boss.put(f"/api/v1/projects/{pid}/members/{mina_user['id']}/skills",
             json={"skills": ["Django"], "responsibility": "API"})
    preview = boss.post(f"/api/v1/projects/{pid}/deletion-preview", json={}).json()
    confirmed = boss.post(f"/api/v1/projects/deletions/{preview['id']}/confirm",
                          json={"approve": True, "confirm_name": "Atlas"})
    assert confirmed.status_code == 200, confirmed.text
    with storage.connection() as db:
        left = db.execute("SELECT count(*) FROM member_profiles WHERE scope='project' AND scope_id=?",
                          (pid,)).fetchone()[0]
    assert left == 0


# --------------------------------------------------------------- precedence helpers

def test_scope_for_cards_prefers_the_narrower_description():
    assert member_profiles.scope_for_cards("p1", []) == ("project", "p1")
    # A single board is a scope; two boards are not.
    assert member_profiles.scope_for_cards(None, [{"board_id": 7}, {"board_id": 7}]) == ("board", "7")
    assert member_profiles.scope_for_cards(None, [{"board_id": 7}, {"board_id": 8}]) == (None, None)
    # Cards with no board do not disqualify the one board that does scope them.
    assert member_profiles.scope_for_cards(None, [{"board_id": 7}, {"board_id": None}]) == ("board", "7")
    assert member_profiles.scope_for_cards(None, []) == (None, None)


def test_scoped_people_falls_back_to_the_global_profile():
    boss, _ = workspace()
    mina, mina_user = account("mina", "Mina Kargar", skills=["Python"], responsibility="Generalist")
    board = new_board(boss)
    add(boss, board["id"], mina_user["id"])
    boss.put(f"/api/v1/team-boards/{board['id']}/members/{mina_user['id']}/skills",
             json={"skills": ["Django"], "responsibility": "API"})

    people = list(storage.people.values())
    scoped = {p["name"]: p for p in member_profiles.scoped_people(people, "board", board["id"])}
    assert scoped["Mina Kargar"]["skills"] == ["Django"]
    assert scoped["Mina Kargar"]["skills_source"] == "team override"
    # The owner has no override in this board and keeps the global profile.
    assert scoped["Saba"]["skills_source"] == "global"
    # A different board or no scope reads the global profile only.
    unscoped = member_profiles.scoped_people(people, None, None)
    assert all(p["skills_source"] == "global" for p in unscoped)
    # A project scope does not borrow the board override.
    project_scope = member_profiles.scoped_people(people, "project", "some-project")
    assert all(p["skills_source"] == "global" for p in project_scope)


# --------------------------------------------------------------- AI precedence

def capture_model(monkeypatch, calls):
    def fake(messages, **kwargs):
        calls.append(messages)
        return {"message": '{"cards": [{"title": "Scoped plan card", "goal": "G", '
                           '"acceptance_criteria": ["C"], "out_of_scope": ""}]}',
                "model": "mock-model"}
    monkeypatch.setattr(assistant, "ask_model", fake)


def test_plan_context_serializes_the_scoped_override_first(monkeypatch):
    boss, _ = workspace()
    mina, mina_user = account("mina", "Mina Kargar", skills=["Python"], responsibility="Generalist")
    project = boss.post("/api/v1/projects", json={"name": "Atlas", "color": "teal"}).json()
    pid = project["id"]
    boss.put(f"/api/v1/projects/{pid}/members/{mina_user['id']}/skills",
             json={"skills": ["Django"], "responsibility": "API owner"})

    calls = []
    capture_model(monkeypatch, calls)
    response = boss.post("/api/v1/assistant/chat", json={
        "conversation_id": str(uuid4()), "project_id": pid,
        "messages": [{"role": "user", "content": "Plan the API work"}], "mode": "plan"})
    assert response.status_code == 200, response.text

    context = " ".join(message["content"] for message in calls[0])
    assert '"skills_source": "project override"' in context
    assert "Django" in context and "API owner" in context
    # The overridden person's global skill is replaced, not duplicated.
    assert '"Python"' not in context
    assert '"skill_scope": {"scope": "project", "scope_id": "' + pid + '"}' in context


def test_changing_an_override_invalidates_a_pending_preview(monkeypatch):
    boss, _ = workspace()
    mina, mina_user = account("mina", "Mina Kargar", skills=["Python"])
    project = boss.post("/api/v1/projects", json={"name": "Atlas", "color": "teal"}).json()
    pid = project["id"]
    calls = []
    capture_model(monkeypatch, calls)
    conversation = str(uuid4())
    chat = boss.post("/api/v1/assistant/chat", json={
        "conversation_id": conversation, "project_id": pid,
        "messages": [{"role": "user", "content": "Plan it"}], "mode": "plan"})
    assert chat.status_code == 200, chat.text
    proposal_id = chat.json()["proposal"]["id"]

    boss.put(f"/api/v1/projects/{pid}/members/{mina_user['id']}/skills",
             json={"skills": ["Django"], "responsibility": "API"})

    confirm = boss.post(f"/api/v1/assistant/proposals/{proposal_id}/confirm",
                        json={"conversation_id": conversation, "approve": True})
    assert confirm.status_code == 409
    assert "changed" in confirm.json()["detail"]
