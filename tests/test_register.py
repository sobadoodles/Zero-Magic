"""Self-serve sign-up: POST /auth/register, /auth/check-username, /auth/directory.

These lock the security properties that make a *public* account-creation
surface safe: it never mints an owner, it requires an owner to exist first, it
is throttled and uniqueness-checked, it can redeem a join code without writing a
half-created account, and the handle directory is admin-only.
"""
import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("ZERO_MAGIC_DB", str(Path(tempfile.mkdtemp()) / "register.sqlite3"))
from app import storage  # noqa: E402  (imported after env var, per conftest rule)
from app.main import app  # noqa: E402
from app.storage import Counter  # noqa: E402

PASSWORD = "test-passphrase-12345"


@pytest.fixture(autouse=True)
def reset():
    with storage.lock, storage.connection() as db:
        for table in ("card_events", "alerts", "comment_reads", "board_members", "team_boards",
                      "audit_log", "api_tokens", "sessions", "invitations", "users",
                      "login_attempts", "model_calls", "proposals", "comments", "cards",
                      "people", "counters"):
            db.execute(f"DELETE FROM {table}")
    for data in (storage.cards, storage.people, storage.comments, storage.proposals):
        data.clear()
    storage.card_ids = Counter(1)
    storage.comment_ids = Counter(1)
    storage.person_ids = Counter(1)
    yield


def owner():
    client = TestClient(app)
    r = client.post("/api/v1/auth/setup",
                    json={"username": "owner", "password": PASSWORD, "name": "Saba"})
    assert r.status_code == 201, r.text
    return client


def fresh():
    """A client with no cookies at all — proves the public nature of the route."""
    return TestClient(app)


def register(client, **over):
    body = {"name": "Sada Bigham", "username": "sababigham", "password": PASSWORD,
            "avatar_color": "indigo", "skills": ["Python", "FastAPI"],
            "responsibility": "Backend prototyping"}
    body.update(over)
    return client.post("/api/v1/auth/register", json=body)


# ---------------------------------------------------------------- owner-first

def test_register_blocked_until_an_owner_exists():
    r = register(fresh())
    assert r.status_code == 409, r.text
    assert "owner" in r.json()["detail"].lower()


# ---------------------------------------------------------------- happy path

def test_register_creates_member_with_profile_and_session():
    boss = owner()
    member = fresh()
    r = register(member)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["is_admin"] is False, "registration must never mint an owner"
    assert body["name"] == "Sada Bigham" and body["username"] == "sababigham"
    # the returned session cookie works on a business route
    assert member.get("/api/v1/auth/me").json()["username"] == "sababigham"
    # the person is immediately present in the global people directory
    listed = boss.get("/api/v1/people").json()
    mine = [p for p in listed if p["name"] == "Sada Bigham"]
    assert len(mine) == 1, listed
    assert mine[0]["has_login"] is True
    assert mine[0]["avatar_color"] == "indigo"
    assert mine[0]["skills"] == ["Python", "FastAPI"]
    assert mine[0]["responsibility"] == "Backend prototyping"


def test_register_never_admin_even_if_payload_injects_role():
    owner()
    # is_admin is not an accepted field; extra=forbid rejects it outright
    r = register(fresh(), is_admin=True)
    assert r.status_code == 422, r.text


# ---------------------------------------------------------------- validation

def test_register_duplicate_username_409():
    owner()
    assert register(fresh()).status_code == 201
    assert register(fresh(), name="Someone Else").status_code == 409


def test_register_is_case_insensitive_on_username():
    owner()
    assert register(fresh(), username="Sababigham").status_code == 201
    r = register(fresh(), username="SABA-BIGHAM")  # normalizes to "saba-bigham", distinct
    assert r.status_code == 201, r.text
    assert r.json()["username"] == "saba-bigham"


@pytest.mark.parametrize("bad", ["ab", "has space", "très—unicode"])
def test_register_invalid_username_pattern_422(bad):
    owner()
    assert register(fresh(), username=bad).status_code == 422


def test_register_short_password_422():
    owner()
    assert register(fresh(), password="short").status_code == 422


@pytest.mark.parametrize("bad_avatar", ["red", "neon"])
def test_register_bad_avatar_palette_422(bad_avatar):
    owner()
    assert register(fresh(), avatar_color=bad_avatar).status_code == 422


def test_register_blank_name_422():
    owner()
    assert register(fresh(), name="   ").status_code == 422


# ---------------------------------------------------------------- join code

def test_register_with_valid_join_code_joins_immediately():
    boss = owner()
    board = boss.post("/api/v1/team-boards", json={"name": "Atlas squad"})
    assert board.status_code == 201, board.text
    code = board.json()["join_code"]
    r = register(fresh(), join_code=code)
    assert r.status_code == 201, r.text
    assert r.json()["joined_board"] == {"name": "Atlas squad", "status": "active"}
    # the new account is an active member, not a pending request
    listed = boss.get("/api/v1/team-boards").json()["boards"]
    target = [b for b in listed if b["name"] == "Atlas squad"][0]
    assert target["pending_count"] == 0 and target["member_count"] == 2


def test_register_with_spaces_in_code_still_matches():
    boss = owner()
    code = boss.post("/api/v1/team-boards", json={"name": "Spaced"}).json()["join_code"]
    r = register(fresh(), username="spacer", join_code=" ".join(list(code)))
    assert r.status_code == 201, r.text
    assert r.json()["joined_board"]["status"] == "active"


def test_register_invalid_join_code_409_and_creates_no_account():
    boss = owner()
    r = register(fresh(), username="ghost", join_code="ZZZZ-ZZZZ-ZZZZ-ZZZZ")
    assert r.status_code == 409, r.text
    # nothing was persisted: the handle is still free and no person was added
    assert boss.get("/api/v1/auth/check-username", params={"username": "ghost"}).json()["available"] is True
    names = [p["name"] for p in boss.get("/api/v1/people").json()]
    assert "Sada Bigham" not in names


# ---------------------------------------------------------------- check-username

def test_check_username_available_then_taken():
    owner()
    probe = fresh()
    assert probe.get("/api/v1/auth/check-username", params={"username": "brandnew"}).json() == \
        {"available": True, "normalized": "brandnew", "reason": None}
    assert register(fresh(), username="brandnew", name="New Person").status_code == 201
    after = probe.get("/api/v1/auth/check-username", params={"username": "BRANDNEW"}).json()
    assert after["available"] is False and after["normalized"] == "brandnew"
    assert "taken" in after["reason"].lower()


def test_check_username_invalid_pattern():
    r = fresh().get("/api/v1/auth/check-username", params={"username": "a b"}).json()
    assert r["available"] is False and r["normalized"] is None and r["reason"]


# ---------------------------------------------------------------- directory

def test_directory_is_owner_only_and_lists_registered_handles():
    boss = owner()
    register(fresh(), username="sara", name="Sara Musavi")
    register(fresh(), username="ali", name="Ali Rezaei")
    listed = boss.get("/api/v1/auth/directory", params={"query": "s"}).json()["handles"]
    assert {"username": "sara", "name": "Sara Musavi"} in listed
    # the owner's own admin account is not part of the member lookup
    assert all(h["username"] != "owner" for h in boss.get("/api/v1/auth/directory").json()["handles"])


def test_directory_member_forbidden_anonymous_unauthorized():
    boss = owner()
    member = fresh()
    assert register(member).status_code == 201
    assert member.get("/api/v1/auth/directory").status_code == 403
    assert fresh().get("/api/v1/auth/directory").status_code == 401


# ---------------------------------------------------------------- throttle

def test_register_ip_throttle_forty_two_nine():
    owner()
    client = fresh()
    for n in range(20):
        assert register(client, username=f"user{n}", name=f"User {n}").status_code == 201
    r = register(client, username="user20", name="User Twenty")
    assert r.status_code == 429, r.text
