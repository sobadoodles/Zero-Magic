# Deployment (Days 31–34) — topology, what is verified, and the HTTPS runbook

## The deployed system on one diagram

```
                       HTTPS 443
  browser  <──────────────────────────────►  Caddy (automatic TLS via Let's Encrypt)
                                              │  reverse_proxy 127.0.0.1:8000
                                              ▼
                                   ┌───────────────────────┐
                                   │  web (FastAPI/Uvicorn) │   ONE worker, always:
                                   │  app/main.py           │   in-process locks + snapshots
                                   │  serves frontend/ too  │   break with more than one
                                   └──────────┬────────────┘
                                              │ owns the SQLite file (WAL)
                        volume ./data ────────┤
                                              ▼
                                   data/zero_magic.sqlite3
                                              ▲
                                   ┌──────────┴────────────┐
                                   │  worker (same image)   │  python -m app.worker
                                   │  HTTP + agent Bearer   │  never opens the DB file
                                   └──────────┬────────────┘
                        git worktrees (wt/)    │            GitHub API + model provider
                                   ┌──────────▼────────────┐
                                   │  opencode run per card │  own branch card/<id>, inline
                                   │  --standalone, caps    │  deny-list, no secrets in env
                                   └───────────────────────┘
                                              │ wrapper pushes + opens the PR
                                              ▼
                                    github.com/<org>/<repo>  (a human merges)
```

- **Ports:** only 443 is public. 8000 is loopback inside the host/network; SQLite and `wt/` are
  named volumes; `.env` supplies `GROQ_API_KEY`, `MODELS`, `GITHUB_TOKEN`, `GITHUB_REPO`,
  `RUNNER_AGENT_TOKEN`, `RUNNER_AGENT_USER_ID` — never baked into an image.
- **Identities:** the web process owns the DB; the worker talks to it over HTTP as `runner-bot`;
  the agent subprocess gets a sanitized env and no board credential at all.

## What is verified vs not (honest, 7 Dec 2026)

- ✅ CI builds the Docker image on every PR (`docker-build` job in `.github/workflows/ci.yml`),
  so the Dockerfile cannot silently rot, and `compose.yaml` is config-validated.
- ✅ CI runs the test suite, bandit, pip-audit, gitleaks and the frontend contract guard.
- ⬜ **Not done:** an actual `docker compose up -d` on a server, and HTTPS. No Docker daemon
  exists on the development machine and no public server has been provisioned. The runbook
  below is the remaining work, not a claim about a running system.
- ⬜ Day-31's SSH/service hardening belongs to that server once it exists.

## HTTPS runbook (the remaining 30 minutes on a Docker host)

1. Point a DNS A record at the host; open 80/443 only.
2. `git clone <repo> && cd Zero-Magic && cp .env.example .env` and fill in the secrets.
3. Add a `caddy` service to `compose.yaml` (or run Caddy on the host):
   ```caddyfile
   board.example.com {
       reverse_proxy 127.0.0.1:8000
   }
   ```
   Caddy obtains and renews the certificate automatically — no Certbot cron needed.
4. `docker compose up -d --build` and confirm `https://board.example.com/health`.
5. Set `ALLOWED_HOSTS=board.example.com` and `COOKIE_SECURE=1`, and keep the app bound to
   127.0.0.1 so the proxy is the only way in.
6. Backups: `scripts/backup_database.py` is safe while the server runs (SQLite backup API).
   Never run `import_workspace.py` / `reset_password.py` against a live database.
7. Before real users: branch protection on `master`, and revisit the recorded CSP exception in
   `architecture.md` A05 — the localhost threat model changes once the board is public.
