---
name: owasp-audit
description: Audit Zero Magic against OWASP Top 10:2025 using architecture.md's checklist and the recheck report's planted-probe examples; find a real problem in a route, file or setting and add the checklist row in the same PR.
---

# OWASP Top 10:2025 audit (Zero Magic)

The deck's security skill. Unlike a generic OWASP skill, this one checks
**this board's** code and keeps its checklist truthful. A planted problem
of any kind must be caught.

## Read first (source of truth)

1. `architecture.md` → "Security — OWASP Top 10 applied" — each row has the
   risk, what is in the repo (file:line + test:line) and a status. The row
   must match the code; if a claim no longer holds, that is a finding.
2. `docs/auth-model.md` → roles × endpoint-family matrix and the done-when
   clauses mapped to specific tests.
3. `docs/specs/agent-tools.md` → the preview → approval → receipt law.
4. `docs/specs/boards.md` → board isolation rules (404 for non-members).
5. The 24 Nov recheck report (`Saba Recheck Report.html` in Downloads) has
   worked probes — reuse them, do not invent weaker ones.

## The ten categories and where to look here

| Category | This board's surface |
|---|---|
| A01 Broken Access | owner checks in `prds.py`, `projects.py`, `team.py`, `knowledge.py`; `POST /knowledge` replace; Bearer-only CSRF skip in `main.py`; board membership in `team_boards.py` |
| A02 Misconfig | `TrustedHostMiddleware`, `/docs`+`/openapi.json` exposure, CSP, `COOKIE_SECURE`/HSTS, error text |
| A03 Supply chain | `requirements.txt` pins vs `pip-audit`; vendored `marked`/`purify`; `pypdf` version |
| A04 Crypto | scrypt cost in `auth.py`; hashed sessions/invitations/tokens |
| A05 Injection | parameterised SQLite; DOMPurify on the one `innerHTML`; prompt-injection via staged previews |
| A06 Insecure design | rate limits (`model_limit.py`), per-account proposal cap, card size caps, preview TTL |
| A07 Auth | password visible-text rule, per-IP/per-user login throttle, invite expiry, token revocation |
| A08 Integrity | `storage.transaction()` rollback + snapshot restore, Pydantic validation, idempotent receipts |
| A09 Logging | `audit_log` table (board actions) vs the known gap for card writes |
| A10 Exceptional conditions | `except` blocks fail closed, generic errors, invalid Unicode → 422 |

## Procedure

1. Pick a category (or the one a change touches). State the risk in one
   sentence and how an attacker or careless member would use it.
2. Probe the running app with FastAPI's test client against a **throwaway DB**
   (`tests/conftest.py` sets `ZERO_MAGIC_DB` before imports — never reorder).
   Mock model calls. Try the report's exact probes and nearby cases.
3. A claim of "Fixed" must be backed by a named test. If the probe returns
   200/201 where the checklist says 403/429, report the drift with the
   file:line and the failing status.
4. Report severity: **Problem** (usable today), **Gaps** (small/recorded),
   **Holds** (nothing found). Name the smallest red-test-first fix.
5. If you fix it, add or correct the OWASP row in `architecture.md` **in the
   same PR** (AGENTS.md law), and add a test that fails before the fix.

## Planted-probe examples (reusable)

- Member `POST /knowledge` with `replace=true` over the owner's document →
  must be 403; `ingested_by` must stay the original importer.
- Cookie request from `https://evil.example` + junk `Authorization: Bearer`
  → must be 403; the header alone must not disarm the origin guard.
- 21 model calls in a minute → the 21st must be 429 **before** a provider
  call; a member's spend must not gate a different account.
- 12 spaces as a password, 100 zero-width spaces as a brief → must be 422.
- Confirm a preview after expiry → 410 **and** the record must show `expired`.
- A cross-board card id with a member of another board → 404, never data.

Never write secrets into a log line or a report.
