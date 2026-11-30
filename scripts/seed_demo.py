"""Seed demo people AND sign-in-able teammate accounts into a RUNNING workspace.

Usage (the server must be up, default http://127.0.0.1:8300):
    python scripts/seed_demo.py <owner_username> <owner_password> [--url URL]
    python scripts/seed_demo.py --help

Accounts are created the SAME way a real teammate joins — through the
invitation flow, never a password bypass: the owner creates the person,
generates a one-use invite, then accepts it on the person's behalf to set
their username and password. The demo password is passed to you and printed
once; it is not hard-coded in this file.
"""
import getpass
import sys

import httpx

DEMO_PEOPLE = [
    {"name": "Sara Musavi", "username": "sara", "avatar_color": "indigo", "responsibility": "Board UI and design tokens",
     "skills": ["Vue 3", "CSS", "Accessibility", "دسترس‌پذیری"]},
    {"name": "Ali Rezaei", "username": "ali", "avatar_color": "blue", "responsibility": "Backend and storage",
     "skills": ["FastAPI", "SQLite", "HTTP", "بک‌اند"]},
    {"name": "Mina Kargar", "username": "mina", "avatar_color": "teal", "responsibility": "QA and CI",
     "skills": ["pytest", "Playwright", "Evals"]},
    {"name": "Omid Salehi", "username": "omid", "avatar_color": "amber", "responsibility": "Deployment",
     "skills": ["Docker", "Gitea", "Compose"]},
    {"name": "Niloofar Ahmadi", "username": "niloofar", "avatar_color": "purple", "responsibility": "AI features",
     "skills": ["Groq", "Prompt design", "ارزیابی مدل"]},
    {"name": "Kian Rahimi", "username": "kian", "avatar_color": "pink", "responsibility": "Security review",
     "skills": ["OWASP", "Threat modelling"]},
    {"name": "Raha Dastgir", "username": "raha", "avatar_color": "orange", "responsibility": "Documentation",
     "skills": ["Technical writing", "مستندسازی", "ADRs"]},
    {"name": "Ben Torres", "username": "ben", "avatar_color": "green", "responsibility": "Agent runner",
     "skills": ["opencode", "Headless runs", "Git"]},
]


def seed_account(client, person, demo_password):
    """Create the person (if new) and open a sign-in account through the
    normal invite → accept flow. Returns (status, note)."""
    existing = {p["name"]: p for p in client.get("/people").json()}
    record = existing.get(person["name"])
    if record is None:
        made = client.post("/people", json={k: v for k, v in person.items() if k != "username"})
        if made.status_code == 403:
            return "skipped", "not the workspace owner (POST /people is admin-only)"
        if made.status_code != 201:
            return "failed", f"{made.status_code}: {made.text}"
        record = made.json()
    if record.get("has_login"):
        return "exists", "already has a login"
    invite = client.post("/auth/invitations", json={"person_id": record["id"]})
    if invite.status_code != 201:
        return "failed", f"invite {invite.status_code}: {invite.text}"
    # A separate client so the demo user gets their OWN session cookie, and
    # accept-invite sets it — exactly what a real teammate's browser does.
    with httpx.Client(base_url=client.base_url, timeout=15) as member:
        accepted = member.post("/auth/accept-invite",
                               json={"username": person["username"], "password": demo_password,
                                     "token": invite.json()["token"]})
    if accepted.status_code == 409:
        return "exists", "username already taken"
    if accepted.status_code != 201:
        return "failed", f"accept {accepted.status_code}: {accepted.text}"
    return "created", f"@{person['username']}"


def main() -> int:
    url = "http://127.0.0.1:8300"
    demo_password = None
    args = []
    for a in sys.argv[1:]:
        if a.startswith("--url="):
            url = a.split("=", 1)[1]
        elif a.startswith("--demo-password="):
            demo_password = a.split("=", 1)[1]
        elif a.startswith("--"):
            continue
        else:
            args.append(a)
    username = args[0] if args else input("Owner username: ")
    password = args[1] if len(args) > 1 else getpass.getpass("Owner password: ")
    if demo_password is None:
        demo_password = input("Password for the demo teammate accounts (min 12 chars): ")
    if len(demo_password) < 12:
        print("Demo password must be at least 12 characters - the app enforces that for real too.")
        return 1

    with httpx.Client(base_url=url + "/api/v1", timeout=15) as client:
        login = client.post("/auth/login", json={"username": username, "password": password})
        if login.status_code != 200:
            print(f"Login failed ({login.status_code}): {login.json().get('detail', '')}")
            return 1
        counts = {"created": 0, "exists": 0, "failed": 0, "skipped": 0}
        notes = []
        for person in DEMO_PEOPLE:
            status, note = seed_account(client, person, demo_password)
            counts[status] += 1
            print(f"  {status:7} {person['name']:18} -> {note}")
            if status == "failed":
                notes.append(person["name"])
        print(f"\nDone: {counts['created']} new accounts, {counts['exists']} already existed"
              + (f", {counts['failed']} failed ({', '.join(notes)})" if notes else "")
              + (f", {counts['skipped']} skipped" if counts["skipped"] else "") + ".")
        if counts["created"]:
            print("Teammate usernames: " + ", ".join(p["username"] for p in DEMO_PEOPLE)
                  + " - password: the demo one you chose above. Use these to build teams:"
                    " create a team board, share its join code, have a teammate request in, approve them.")
    return 1 if counts["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
