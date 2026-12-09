"""Provisioning (N-5): the runner account is a NON-admin agent.

Runs the real script against the throwaway test database (same file the app is
using), then inspects the rows it created.
"""
import os
import subprocess
import sys

from fastapi.testclient import TestClient

from app import storage
from app.main import app

PASSWORD = "test-passphrase-12345"


def test_provisioned_runner_is_a_non_admin_agent_with_a_token_and_board_access():
    c = TestClient(app)
    assert c.post("/api/v1/auth/setup",
                  json={"username": "owner", "password": PASSWORD, "name": "Saba"}).status_code == 201
    assert c.post("/api/v1/team-boards",
                  json={"name": "Primary", "description": ""}).status_code in (200, 201)

    env = dict(os.environ, ZERO_MAGIC_DB=str(storage.DB_PATH))
    result = subprocess.run([sys.executable, "scripts/provision_runner_agent.py", "--name", "ci-bot"],
                            capture_output=True, text=True, env=env, timeout=60)
    assert result.returncode == 0, result.stderr
    assert "RUNNER_AGENT_TOKEN=" in result.stdout
    assert "Administration" not in result.stdout

    with storage.connection() as db:
        user = db.execute("SELECT id, is_admin, is_agent FROM users WHERE username='ci-bot'").fetchone()
        assert user is not None
        assert user["is_admin"] == 0 and user["is_agent"] == 1
        assert db.execute("SELECT count(*) FROM api_tokens WHERE owner_id=?", (user["id"],)).fetchone()[0] == 1
        memberships = db.execute("SELECT board_id, role, status FROM board_members WHERE user_id=?",
                                 (user["id"],)).fetchall()
        assert memberships and all(m["role"] == "member" and m["status"] == "active" for m in memberships)
        person = db.execute("SELECT p.id, p.data FROM people p JOIN users u ON u.person_id=p.id WHERE u.id=?",
                            (user["id"],)).fetchone()
        import json
        assert json.loads(person["data"])["id"] == person["id"]


def test_existing_account_can_be_converted_to_a_non_admin_agent():
    c = TestClient(app)
    assert c.post("/api/v1/auth/setup",
                  json={"username": "owner", "password": PASSWORD, "name": "Saba"}).status_code == 201
    person = c.post("/api/v1/people", json={"name": "Old Bot", "skills": []}).json()
    invite = c.post("/api/v1/auth/invitations", json={"person_id": person["id"]}).json()
    TestClient(app).post("/api/v1/auth/accept-invite",
                         json={"username": "old-bot", "password": PASSWORD, "token": invite["token"]})
    with storage.connection() as db:
        db.execute("UPDATE users SET is_admin=1 WHERE username='old-bot'")

    env = dict(os.environ, ZERO_MAGIC_DB=str(storage.DB_PATH))
    result = subprocess.run([sys.executable, "scripts/provision_runner_agent.py",
                             "--existing-user", "old-bot"],
                            capture_output=True, text=True, env=env, timeout=60)
    assert result.returncode == 0, result.stderr

    with storage.connection() as db:
        row = db.execute("SELECT is_admin, is_agent FROM users WHERE username='old-bot'").fetchone()
        assert row["is_admin"] == 0 and row["is_agent"] == 1
