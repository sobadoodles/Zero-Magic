"""Board switching + board-scoped visibility (docs/specs/board-switching.md).

Real app via TestClient against the throwaway DB; no git/opencode involved.
"""
from fastapi.testclient import TestClient

from app.main import app

PASS = "test-passphrase-12345"


def owner():
    c = TestClient(app)
    assert c.post("/api/v1/auth/setup",
                  json={"username": "owner", "password": PASS, "name": "Saba"}).status_code == 201
    # Materialise the default board (id 1) BEFORE any second board is created;
    # otherwise the first created board becomes the default and every id shifts.
    assert c.get("/api/v1/team-boards").status_code == 200
    return c


def member(c, username="mina"):
    person = c.post("/api/v1/people", json={"name": username.title(), "skills": ["Testing"]}).json()
    invite = c.post("/api/v1/auth/invitations", json={"person_id": person["id"]}).json()
    m = TestClient(app)
    assert m.post("/api/v1/auth/accept-invite",
                  json={"username": username, "password": PASS, "token": invite["token"]}).status_code == 201
    return m


def new_board(c, name="Orbit"):
    r = c.post("/api/v1/team-boards", json={"name": name, "description": "Second board"})
    assert r.status_code == 201, r.text
    return r.json()["board"]["id"]


def new_card(c, title):
    r = c.post("/api/v1/cards", json={"title": title, "goal": "G"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def titles(c):
    return {card["title"] for card in c.get("/api/v1/cards").json()}


def home_id(c):
    """The default board's id (NOT necessarily 1: ids accumulate across tests)."""
    return min(board["id"] for board in c.get("/api/v1/team-boards").json()["boards"])


def select(c, board_id):
    return c.post(f"/api/v1/team-boards/{board_id}/select", json={})


def test_owner_switches_and_new_cards_are_stamped_with_the_selection():
    c = owner()
    first = new_card(c, "Default card")
    b = new_board(c)
    assert select(c, b).status_code == 200
    assert c.get("/api/v1/team-boards/selection").json()["board_id"] == b
    second = new_card(c, "Orbit card")
    assert c.get(f"/api/v1/cards/{second}").json()["board_id"] == b
    assert titles(c) == {"Orbit card"}
    assert select(c, home_id(c)).status_code == 200
    assert titles(c) == {"Default card"}
    assert first != second


def test_selection_is_persistent_and_board_list_shows_membership():
    c = owner()
    b = new_board(c)
    select(c, b)
    # A fresh client with the same cookie would re-read the same selection; the
    # endpoint is the source of truth, not any local state.
    assert c.get("/api/v1/team-boards/selection").json()["board_id"] == b
    boards = c.get("/api/v1/team-boards").json()["boards"]
    assert b in {board["id"] for board in boards}


def test_member_cannot_see_or_touch_another_boards_cards():
    c = owner()
    b = new_board(c)
    select(c, b)
    secret = new_card(c, "Orbit secret")
    m = member(c)  # default board only

    assert "Orbit secret" not in titles(m)
    assert m.get(f"/api/v1/cards/{secret}").status_code == 404
    assert m.get(f"/api/v1/cards/{secret}/comments").status_code == 404
    assert m.post(f"/api/v1/cards/{secret}/comments", json={"text": "let me in"}).status_code == 404
    assert m.patch(f"/api/v1/cards/{secret}/stage", json={"stage": "Ready"}).status_code == 404
    assert m.patch(f"/api/v1/cards/{secret}", json={"title": "renamed"}).status_code == 404
    assert m.patch(f"/api/v1/cards/{secret}/assignee", json={"person_id": 1}).status_code == 404
    assert m.delete(f"/api/v1/cards/{secret}").status_code == 404
    assert select(m, b).status_code == 404


def test_member_of_two_boards_switches_between_them():
    c = owner()
    new_card(c, "Default card")
    b = new_board(c)
    select(c, b)
    new_card(c, "Orbit card")
    m = member(c)
    uid = m.get("/api/v1/auth/me").json()["id"]
    assert c.post(f"/api/v1/team-boards/{b}/members", json={"user_id": uid}).status_code == 201

    assert select(m, b).status_code == 200
    listed = {board["id"] for board in m.get("/api/v1/team-boards").json()["boards"]}
    assert {home_id(c), b} <= listed, "the switcher must offer the home board AND the invited board"
    assert titles(m) == {"Orbit card"}
    own = new_card(m, "Mina orbit card")
    assert m.get(f"/api/v1/cards/{own}").json()["board_id"] == b
    assert titles(m) == {"Orbit card", "Mina orbit card"}

    assert select(m, home_id(c)).status_code == 200
    assert "Orbit card" not in titles(m)
    assert m.get(f"/api/v1/cards/{own}").status_code == 200  # still a member: direct read is fine


def test_projects_follow_the_current_board():
    c = owner()
    b = new_board(c)
    select(c, b)
    r = c.post("/api/v1/projects", json={"name": "Orbit project"})
    assert r.status_code == 201, r.text
    project_id = r.json()["id"]
    m = member(c)
    assert m.get("/api/v1/projects").json() == []
    assert m.put(f"/api/v1/projects/{project_id}", json={"name": "hijacked"}).status_code == 404
    assert {p["name"] for p in c.get("/api/v1/projects").json()} == {"Orbit project"}


def test_stats_follow_the_current_board():
    c = owner()
    new_card(c, "Home one")
    b = new_board(c)
    select(c, b)
    new_card(c, "Orbit one")
    new_card(c, "Orbit two")
    stats = c.get("/api/v1/stats").json()
    assert stats["total_cards"] == 2
    assert stats["by_stage"]["Spec"] == 2

    assert select(c, home_id(c)).status_code == 200
    assert c.get("/api/v1/stats").json()["total_cards"] == 1

    m = member(c)
    assert m.get("/api/v1/stats").json()["total_cards"] == 1


def test_legacy_person_payload_without_id_is_healed():
    """The provisioned runner bot was written without an id in its JSON payload,
    which made /people and /stats raise KeyError('id') and bounced the whole app
    back to the login screen. Loading must heal it from the row id."""
    from app import storage
    with storage.connection() as db:
        db.execute("INSERT INTO people(id, data) VALUES (900, ?)",
                   ('{"name":"Zero Magic Runner (bot)","skills":[]}',))
    loaded = storage.load_table("people")
    assert loaded[900]["id"] == 900


def test_comments_do_not_leak_through_a_persons_profile():
    c = owner()
    b = new_board(c)
    select(c, b)
    secret = new_card(c, "Orbit secret")
    c.post(f"/api/v1/cards/{secret}/comments", json={"text": "board-private discussion"})
    person_id = c.get("/api/v1/auth/me").json()["person_id"]
    m = member(c)
    feed = m.get(f"/api/v1/people/{person_id}/comments").json()["comments"]
    assert feed == []
