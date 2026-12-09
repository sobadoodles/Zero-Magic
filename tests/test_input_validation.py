"""P1 input correctness (reviewer round 2).

One place decides what text is acceptable, and malformed input is a 422 — never
a 500 and never an unreadable record:

  BUG-2   card fields are length-capped (title, goal, each criterion, scope)
  BUG-3   invisible-only text is refused everywhere it was accepted
  BUG-4   Arabic yeh/kaf in a person name folds to the Persian forms
  BUG-9   a password cannot be all zero-width fillers
  BUG-10  a PRD brief cannot be 80 invisible characters
  BUG-11  a single skill is length-capped, not just the list
  BUG-12  an expired preview reports `expired`, not `pending`
  A10     a lone surrogate is a 422, not a storage-layer 500
"""
import time

import pytest
from fastapi.testclient import TestClient

from app.assistant import public_proposal
from app.main import app

PASSWORD = "test-passphrase-12345"
INVISIBLE = ["\u3164", "\u2800", "\u115f", "\u034f", "\u200b", "\u2060"]


@pytest.fixture()
def client():
    c = TestClient(app)
    assert c.post("/api/v1/auth/setup",
                  json={"username": "owner", "password": PASSWORD, "name": "Saba"}).status_code == 201
    return c


def raw_post(client, path, body: bytes):
    return client.post(path, content=body, headers={"content-type": "application/json"})


# --- BUG-2: card field caps -----------------------------------------------------

@pytest.mark.parametrize("field,value", [
    ("title", "x" * 201),
    ("goal", "g" * 2001),
    ("out_of_scope", "o" * 1501),
    ("acceptance_criteria", ["c" * 501]),
])
def test_card_fields_are_length_capped(client, field, value):
    body = {"title": "ok", "goal": "g"}
    body[field] = value
    assert client.post("/api/v1/cards", json=body).status_code == 422


def test_card_criteria_list_is_capped_and_the_limit_itself_is_accepted(client):
    ok = {"title": "ok", "goal": "g", "acceptance_criteria": ["c" * 500] * 12}
    assert client.post("/api/v1/cards", json=ok).status_code == 201
    too_many = {"title": "ok2", "goal": "g", "acceptance_criteria": ["c"] * 13}
    assert client.post("/api/v1/cards", json=too_many).status_code == 422
    assert client.post("/api/v1/cards",
                       json={"title": "t" * 200, "goal": "g" * 2000}).status_code == 201


# --- BUG-3 / BUG-9 / BUG-10: invisible-only text --------------------------------

@pytest.mark.parametrize("filler", INVISIBLE)
def test_invisible_only_titles_are_refused(client, filler):
    assert client.post("/api/v1/cards",
                       json={"title": filler * 4, "goal": "g"}).status_code == 422
    # Invisible padding around real text is fine: it is not blank.
    made = client.post("/api/v1/cards",
                       json={"title": f"{filler}Build it{filler}", "goal": "g"})
    assert made.status_code == 201


def test_invisible_only_password_is_refused(client):
    body = {"username": "ghost", "password": "\u3164" * 14, "name": "Ghost"}
    assert client.post("/api/v1/auth/setup", json=body).status_code == 422


def test_invisible_only_brief_is_refused(client):
    body = {"title": "Brief", "content": "\u2800" * 100}
    assert client.post("/api/v1/prds", json=body).status_code == 422


# --- BUG-11: per-skill cap ------------------------------------------------------

def test_a_single_skill_is_length_capped(client):
    assert client.post("/api/v1/people",
                       json={"name": "P", "skills": ["s" * 61]}).status_code == 422
    assert client.post("/api/v1/people",
                       json={"name": "Q", "skills": ["s" * 60]}).status_code == 201


# --- BUG-4: Persian name folding ------------------------------------------------

def test_arabic_yeh_and_kaf_fold_to_persian_on_person_create(client):
    arabic = "\u064a\u0627\u0633\u0645\u0646"   # ياسمين with Arabic yeh
    kaf = "\u0643\u0627\u0631"                  # كار with Arabic kaf
    made = client.post("/api/v1/people", json={"name": arabic, "skills": []})
    assert made.status_code == 201
    assert made.json()["name"] == "\u06cc\u0627\u0633\u0645\u0646"
    made = client.post("/api/v1/people", json={"name": kaf, "skills": []})
    assert made.json()["name"] == "\u06a9\u0627\u0631"


# --- A10: lone surrogate is input, not an internal error ------------------------

@pytest.mark.parametrize("method,path,body", [
    ("post", "/api/v1/cards", b'{"title":"x\\ud800y","goal":"g"}'),
    ("post", "/api/v1/auth/setup",
     b'{"username":"o2","password":"' + b'\\ud800' * 14 + b'","name":"N"}'),
    ("post", "/api/v1/prds", b'{"title":"T","content":"' + b'\\ud800' * 100 + b'"}'),
    # work_type is not a validated text field: this exercises the 500 backstop.
    ("post", "/api/v1/cards", b'{"title":"ok","goal":"g","work_type":"\\ud800"}'),
])
def test_lone_surrogate_is_a_422_not_a_500(client, method, path, body):
    response = raw_post(client, path, body)
    assert response.status_code == 422, response.text


# --- BUG-12: expired preview status ---------------------------------------------

def test_expired_preview_reports_expired_not_pending():
    base = {"id": "p1", "kind": "cards", "data": [], "status": "pending"}
    assert public_proposal({**base, "expires": time.time() - 1})["status"] == "expired"
    assert public_proposal({**base, "expires": time.time() + 60})["status"] == "pending"
    # A finished preview keeps its outcome even after its TTL elapses.
    assert public_proposal({**base, "status": "confirmed",
                            "expires": time.time() - 1})["status"] == "confirmed"
