"""Provision a dedicated runner/agent account (P3 identity, N-2/N-5).

The worker acts as its OWN least-privilege identity, not as the human owner. The
account is an **agent, not an admin**: it can create/move cards and comment on the
boards it belongs to, but it cannot enter Validation/Done (enforced in
`app/cards.py::change_card_stage`) and it has no workspace-owner powers.

Because `/auth/tokens` minting is cookie-admin-only by design, this script seeds
the API token directly (it already writes the SQLite file, so it must run with the
server STOPPED — AGENTS.md's single-writer rule) and prints it once.

Usage:
  # brand-new account + token (writes .env values for you to paste)
  .venv/Scripts/python.exe scripts/provision_runner_agent.py
  # convert the account that already exists (e.g. the old admin runner-bot):
  .venv/Scripts/python.exe scripts/provision_runner_agent.py --existing-user runner-bot
  # grant the agent membership on a board created later:
  .venv/Scripts/python.exe scripts/provision_runner_agent.py --existing-user runner-bot --board-id 7

Options:
  --name           username for a NEW account (default runner-bot)
  --label          token label (default runner)
  --existing-user  convert this existing account instead of creating one
  --board-id       only grant membership on these boards (repeatable); default all
"""
import argparse
import json
import secrets
import string
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import storage  # noqa: E402
from app.auth import digest, hash_password, normalized_username  # noqa: E402

TOKEN_DAYS = 365


def grant_boards(db, user_id, board_ids):
    now = time.time()
    if board_ids is None:
        board_ids = [row["id"] for row in db.execute("SELECT id FROM team_boards ORDER BY id")]
    for board_id in board_ids:
        db.execute(
            "INSERT OR IGNORE INTO board_members(board_id,user_id,role,status,requested_at,decided_at) "
            "VALUES (?,?,'member','active',?,?)", (board_id, user_id, now, now))
    return list(board_ids)


def seed_token(db, user_id, label):
    raw = secrets.token_urlsafe(32)
    now = time.time()
    db.execute("INSERT INTO api_tokens(token_hash,owner_id,label,created_at,expires_at) VALUES (?,?,?,?,?)",
               (digest(raw), user_id, label, now, now + TOKEN_DAYS * 86400))
    return raw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="runner-bot")
    ap.add_argument("--label", default="runner")
    ap.add_argument("--existing-user")
    ap.add_argument("--board-id", type=int, action="append", dest="board_ids")
    args = ap.parse_args()

    with storage.lock, storage.connection() as db:
        if args.existing_user:
            row = db.execute("SELECT id, username, is_admin FROM users WHERE username=?",
                             (normalized_username(args.existing_user),)).fetchone()
            if row is None:
                raise SystemExit(f"No account named {args.existing_user!r}.")
            user_id = row["id"]
            db.execute("UPDATE users SET is_agent=1, is_admin=0 WHERE id=?", (user_id,))
            boards = grant_boards(db, user_id, args.board_ids)
            print(f"Converted {row['username']!r} (user id {user_id}) to a non-admin agent account.")
            print(f"  board memberships: {boards or 'none (create a board first)'}")
            print(f"  existing tokens keep working; set RUNNER_AGENT_USER_ID={user_id} in .env")
            return

        username = normalized_username(args.name)
        if db.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            raise SystemExit(f"Account {username!r} already exists. Use --existing-user {username} to convert it.")
        password = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(24))
        person_id = db.execute(
            "INSERT INTO people(id, data) VALUES ((SELECT COALESCE(MAX(id),0)+1 FROM people), ?)",
            ('{"name":"Zero Magic Runner (bot)","skills":[]}',)).lastrowid
        db.execute("UPDATE people SET data=? WHERE id=?",
                   (json.dumps({"id": person_id, "name": "Zero Magic Runner (bot)", "skills": []}), person_id))
        user_id = db.execute(
            "INSERT INTO users(username,password_hash,person_id,is_admin,is_agent,created_at) "
            "VALUES (?,?,?,0,1,?)",
            (username, hash_password(password), person_id, time.time())).lastrowid
        boards = grant_boards(db, user_id, args.board_ids)
        token = seed_token(db, user_id, args.label.strip() or "runner")

    print("Created dedicated runner/agent account (non-admin).")
    print(f"  username: {username}")
    print(f"  password: {password}   (shown once; agents normally use the token below)")
    print(f"  user id:  {user_id}")
    print(f"  boards:   {boards or 'none (create a board first)'}")
    print("")
    print("Paste into .env (never commit):")
    print(f"  RUNNER_AGENT_USER_ID={user_id}")
    print(f"  RUNNER_AGENT_TOKEN={token}")
    print("")
    print("The token is shown ONCE. It cannot validate work: the card API refuses")
    print("Validation/Done moves from agent accounts.")


if __name__ == "__main__":
    main()
