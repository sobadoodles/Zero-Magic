"""Tests for Card #45 — preferences persisted in a SQLite database."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.db import resolve_db_path
from app.main import MAX_KEY_LENGTH, create_app

BASE = "/api/v1/preferences"


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "prefs.db"


@pytest.fixture
def client(db_path):
    with TestClient(create_app(db_path)) as test_client:
        yield test_client


def test_health_endpoint_still_works(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_put_then_get_roundtrip(client):
    resp = client.put(f"{BASE}/theme", json={"value": "dark"})
    assert resp.status_code == 200

    resp = client.get(f"{BASE}/theme")
    assert resp.status_code == 200
    assert resp.json() == {"key": "theme", "value": "dark"}


@pytest.mark.parametrize(
    "value",
    ["dark", 42, 3.5, True, False, None, {"nested": [1, 2]}, [1, "two", 3.0]],
)
def test_any_json_value_is_stored(client, value):
    client.put(f"{BASE}/setting", json={"value": value})
    assert client.put(f"{BASE}/setting", json={"value": value}).json() == {
        "key": "setting",
        "value": value,
    }
    assert client.get(f"{BASE}/setting").json()["value"] == value


def test_put_overwrites_existing_value(client):
    client.put(f"{BASE}/lang", json={"value": "en"})
    client.put(f"{BASE}/lang", json={"value": "fr"})
    assert client.get(f"{BASE}/lang").json()["value"] == "fr"
    assert client.get(BASE).json() == {"lang": "fr"}


def test_list_returns_all_preferences(client):
    client.put(f"{BASE}/a", json={"value": 1})
    client.put(f"{BASE}/b", json={"value": "two"})
    resp = client.get(BASE)
    assert resp.status_code == 200
    assert resp.json() == {"a": 1, "b": "two"}


def test_list_is_empty_for_new_database(db_path):
    with TestClient(create_app(db_path)) as fresh_client:
        assert fresh_client.get(BASE).json() == {}


def test_get_missing_key_returns_404(client):
    assert client.get(f"{BASE}/nope").status_code == 404


def test_delete_removes_preference(client):
    client.put(f"{BASE}/tmp", json={"value": True})
    assert client.delete(f"{BASE}/tmp").status_code == 204
    assert client.get(f"{BASE}/tmp").status_code == 404
    assert client.get(BASE).json() == {}


def test_delete_missing_key_returns_404(client):
    assert client.delete(f"{BASE}/ghost").status_code == 404


def test_body_without_value_is_rejected(client):
    assert client.put(f"{BASE}/k", json={}).status_code == 422
    assert client.put(f"{BASE}/k", json={"val": 1}).status_code == 422


def test_oversized_key_is_rejected(client):
    long_key = "k" * (MAX_KEY_LENGTH + 1)
    assert client.put(f"{BASE}/{long_key}", json={"value": 1}).status_code == 422


def test_preferences_survive_server_restart(db_path):
    """A brand-new app bound to the same database sees the same data."""
    with TestClient(create_app(db_path)) as before:
        before.put(f"{BASE}/theme", json={"value": "dark"})
        before.put(f"{BASE}/volume", json={"value": 11})

    # Simulate a restart: new process would build a new app from scratch.
    with TestClient(create_app(db_path)) as after:
        assert after.get(f"{BASE}/theme").json() == {
            "key": "theme",
            "value": "dark",
        }
        assert after.get(BASE).json() == {"theme": "dark", "volume": 11}

        # And writes made before the restart remain editable afterwards.
        assert after.put(f"{BASE}/volume", json={"value": 5}).status_code == 200
        assert after.get(f"{BASE}/volume").json()["value"] == 5


def test_preferences_are_stored_in_database_table(db_path):
    """Acceptance check: data lives in a real SQLite table, not memory."""
    with TestClient(create_app(db_path)) as test_client:
        test_client.put(f"{BASE}/lang", json={"value": "en"})

    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT key, value_json FROM preferences"
        ).fetchall()
    finally:
        conn.close()
    assert rows == [("lang", '"en"')]


def test_database_file_is_only_created_on_first_use(db_path):
    create_app(db_path)  # building the app must not touch the filesystem
    assert not db_path.exists()

    with TestClient(create_app(db_path)) as test_client:
        test_client.put(f"{BASE}/k", json={"value": 1})
    assert db_path.exists()


def test_resolve_db_path_precedence(monkeypatch, tmp_path):
    explicit = tmp_path / "explicit.db"
    env = tmp_path / "env.db"

    monkeypatch.setenv("PREFS_DB_PATH", str(env))
    assert resolve_db_path(explicit) == str(explicit)
    assert resolve_db_path() == str(env)

    monkeypatch.delenv("PREFS_DB_PATH")
    assert resolve_db_path() == "preferences.db"
