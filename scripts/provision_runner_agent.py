"""Provision a dedicated runner/agent account (P3 - identity & merge safety).

The worker should act as its OWN least-privilege identity, not as the human owner.
This creates a separate board person + admin account ("runner-bot") so its API token and
git/PR identity are distinct from the owner's, revocable independently.

RUN THIS WITH THE SERVER STOPPED (it writes the SQLite file directly - AGENTS.md's
single-worker rule). It prints the generated credentials ONCE to the console so you can
sign in as the bot and mint its API token; nothing is written to a file or git.

Usage:
  .venv/Scripts/python.exe scripts/provision_runner_agent.py            # default username
  .venv/Scripts/python.exe scripts/provision_runner_agent.py --name my-bot

Next step (with the server running): sign in as the bot and mint its token, e.g.
  POST /api/v1/auth/login  {username: <bot>, password: <printed>}
  POST /api/v1/auth/tokens {label: "runner"}   ->  put the token in .env as RUNNER_AGENT_TOKEN
The bot is an admin account because /auth/tokens minting is cookie-admin-only in this app;
the point is a *separate, revocable* identity, not a broader-permission one.
"""
import argparse
import json
import secrets
import string
import time
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import storage  # noqa: E402
from app.auth import hash_password, normalized_username  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="runner-bot")
    args = ap.parse_args()
    username = normalized_username(args.name)
    password = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(24))

    with storage.lock, storage.connection() as db:
        existing = db.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
        if existing:
            raise SystemExit(f"Account {username!r} already exists (id {existing['id']}). Nothing changed.")
        person_id = db.execute(
            "INSERT INTO people(id, data) VALUES ((SELECT COALESCE(MAX(id),0)+1 FROM people), ?)",
            ('{"name":"Zero Magic Runner (bot)","skills":[]}',)).lastrowid
        # The payload must carry its own id too: the app treats the JSON as the
        # record and several views read person["id"] directly.
        db.execute("UPDATE people SET data=? WHERE id=?",
                   (json.dumps({"id": person_id, "name": "Zero Magic Runner (bot)", "skills": []}), person_id))
        user_id = db.execute(
            "INSERT INTO users(username,password_hash,person_id,is_admin,created_at) VALUES (?,?,?,1,?)",
            (username, hash_password(password), person_id, time.time())).lastrowid
    print("Created dedicated runner account.")
    print(f"  username: {username}")
    print(f"  password: {password}   (shown once - save it, then sign in as the bot to mint its token)")
    print(f"  user id:  {user_id}  -> also set RUNNER_AGENT_USER_ID={user_id} if you use it")
    print("Next: with the server running, POST /api/v1/auth/login then /api/v1/auth/tokens as this account,")
    print("      and put the returned token in .env as RUNNER_AGENT_TOKEN.")


if __name__ == "__main__":
    main()
