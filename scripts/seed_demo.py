"""Seed demo people into a RUNNING workspace — over HTTP, so it is safe to run
while the server is up (unlike the direct-DB scripts AGENTS.md warns about).

Usage:
    python scripts/seed_demo.py [username password] [--url http://127.0.0.1:8000]

Signs in with the given credentials (or prompts), then creates any demo person
that does not exist yet. Requires the workspace owner (POST /people is
admin-only). Idempotent: existing names are skipped, nothing is ever updated
or deleted.
"""
import getpass
import sys

import httpx

DEMO_PEOPLE = [
    {"name": "Sara Musavi", "avatar_color": "indigo", "responsibility": "Board UI and design tokens",
     "skills": ["Vue 3", "CSS", "Accessibility", "دسترس‌پذیری"]},
    {"name": "Ali Rezaei", "avatar_color": "blue", "responsibility": "Backend and storage",
     "skills": ["FastAPI", "SQLite", "HTTP", "بک‌اند"]},
    {"name": "Mina Kargar", "avatar_color": "teal", "responsibility": "QA and CI",
     "skills": ["pytest", "Playwright", "Evals"]},
    {"name": "Omid Salehi", "avatar_color": "amber", "responsibility": "Deployment",
     "skills": ["Docker", "Gitea", "Compose"]},
    {"name": "Niloofar Ahmadi", "avatar_color": "purple", "responsibility": "AI features",
     "skills": ["Groq", "Prompt design", "ارزیابی مدل"]},
    {"name": "Kian Rahimi", "avatar_color": "pink", "responsibility": "Security review",
     "skills": ["OWASP", "Threat modelling"]},
    {"name": "Raha Dastgir", "avatar_color": "orange", "responsibility": "Documentation",
     "skills": ["Technical writing", "مستندسازی", "ADRs"]},
    {"name": "Ben Torres", "avatar_color": "green", "responsibility": "Agent runner",
     "skills": ["opencode", "Headless runs", "Git"]},
]


def main() -> int:
    url = "http://127.0.0.1:8000"
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    for arg in sys.argv[1:]:
        if arg.startswith("--url="):
            url = arg.split("=", 1)[1]
    username = args[0] if args else input("Username: ")
    password = args[1] if len(args) > 1 else getpass.getpass("Password: ")

    with httpx.Client(base_url=url + "/api/v1", timeout=15) as client:
        login = client.post("/auth/login", json={"username": username, "password": password})
        if login.status_code != 200:
            print(f"Login failed ({login.status_code}): {login.json().get('detail', '')}")
            return 1
        people = client.get("/people")
        if people.status_code != 200:
            print(f"Cannot read the team ({people.status_code}).")
            return 1
        existing = {p["name"] for p in people.json()}

        created = 0
        for person in DEMO_PEOPLE:
            if person["name"] in existing:
                print(f"  · {person['name']} — already on the team, skipped")
                continue
            result = client.post("/people", json=person)
            if result.status_code == 403:
                print("Sign in as the workspace owner: only the owner can add people.")
                return 1
            if result.status_code != 201:
                print(f"  ✗ {person['name']} — {result.status_code}: {result.text}")
                return 1
            created += 1
            print(f"  + {person['name']} ({person['avatar_color']})")
        print(f"Done. {created} created, {len(DEMO_PEOPLE) - created} skipped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
