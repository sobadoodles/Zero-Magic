"""Tests for card #45: preferences persist in the database across restarts."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.preferences import PreferenceStore, DEFAULT_DB_PATH


@pytest.fixture(autouse=True)
def temp_store(tmp_path, monkeypatch):
    """Point every test at its own database file; restore the default after."""
    monkeypatch.setattr(app.state, "preferences", PreferenceStore(tmp_path / "test.sqlite3"))
    yield
    monkeypatch.setattr(app.state, "preferences", PreferenceStore(DEFAULT_DB_PATH))


def client():
    return TestClient(app)


def test_get_returns_empty_document_before_first_save():
    response = client().get("/api/v1/preferences")
    assert response.status_code == 200
    assert response.json() == {}


def test_put_then_get_round_trip():
    api = client()
    saved = api.put("/api/v1/preferences", json={"theme": "dark", "digest": True})
    assert saved.status_code == 200
    assert saved.json() == {"theme": "dark", "digest": True}
    assert api.get("/api/v1/preferences").json() == {"theme": "dark", "digest": True}


def test_put_replaces_instead_of_merging():
    api = client()
    api.put("/api/v1/preferences", json={"a": 1, "b": 2})
    api.put("/api/v1/preferences", json={"b": 3})
    assert api.get("/api/v1/preferences").json() == {"b": 3}


def test_nested_values_survive_round_trip():
    payload = {"filters": {"stages": ["Spec", "Ready"], "assignee": {"kind": "agent", "id": "c45"}}}
    api = client()
    api.put("/api/v1/preferences", json=payload)
    assert api.get("/api/v1/preferences").json() == payload


@pytest.mark.parametrize("body", [[1, 2], "dark", 42, None])
def test_non_object_bodies_are_rejected(body):
    response = client().put("/api/v1/preferences", json=body)
    assert response.status_code == 422


def test_preferences_survive_server_restart(tmp_path):
    """A brand-new store (simulating a restarted process) reads back saved data."""
    db_path = tmp_path / "restart.sqlite3"

    api_before_restart = client()
    app.state.preferences = PreferenceStore(db_path)
    api_before_restart.put("/api/v1/preferences", json={"theme": "dark", "language": "en"})

    # Restart: fresh process state, same database file on disk.
    app.state.preferences = PreferenceStore(db_path)
    api_after_restart = client()
    assert api_after_restart.get("/api/v1/preferences").json() == {"theme": "dark", "language": "en"}


def test_preferences_are_actually_written_to_the_database_file(tmp_path):
    db_path = tmp_path / "rows.sqlite3"
    app.state.preferences = PreferenceStore(db_path)
    client().put("/api/v1/preferences", json={"theme": "dark"})

    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute("SELECT data FROM preferences WHERE id = 1").fetchone()
    finally:
        conn.close()
    assert row is not None
    assert '"theme"' in row[0]
