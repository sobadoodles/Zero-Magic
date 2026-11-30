# My Zero Magic skills — how to use them

Skills live in `.opencode/skills/<id>/SKILL.md` and are **auto-discovered** by
OpenCode when the project folder is open. Two ways to invoke:

1. **Just ask** — e.g. "test the board in a browser" — and the matching skill
   loads automatically (its `description` is how OpenCode finds it).
2. **Type `@skill-id`** in your prompt to force one:
   `@owasp-audit check the knowledge routes`.

Type `/skills` in the TUI to see the list. Each row below says what to say
and what you'll get back.

| Skill | Say | You get |
|---|---|---|
| `@webapp-testing` | "test the board in a browser" | Playwright against a throwaway-DB server: clicks board/Me/Team, checks four states + RTL + avatars, screenshots, console errors. Playwright is **dev-only**, never in `requirements.txt`. |
| `@frontend-design` | "restyle the Me dashboard" | A token-grounded design pass from `design.md` + `ui ux/`: plan → check against brief → build → critique in a real browser. |
| `@owasp-audit` | "audit the knowledge routes" | Ten 2025 categories mapped to real files, recheck-report probes, severity (Problem / Gaps / Holds), and a same-PR `architecture.md` row if fixed. |
| `@architecture-validation` | "validate today's change" | Check the six ADRs, dependency direction, write law, single worker; produce the 2-minute defense: what decided → cost → why not the other → the code line. |
| `@database-design-validation` | "review the new table" | Keys, constraints, transaction/snapshot atomicity, two-claims-one-winner race test, idempotency, N+1, expand-then-contract migrations. |

## Ground rules every skill follows

- Throwaway DB only (`ZERO_MAGIC_DB` before app import; never touch
  `data/zero_magic.sqlite3` while the server runs).
- Model calls mocked; bogus Groq key in live probes — no real quota.
- Red test first, one `fix:` commit per finding, `architecture.md` updated
  in the same PR for security changes.
- Frontend edits **must bump the `?v=` cache-buster** in `index.html`.
- No secrets in reports or logs.

## Origins

- `webapp-testing`, `frontend-design` — adapted from `anthropics/skills`
  (Apache 2.0), the deck's "search existing skills first" step.
- `owasp-audit`, `architecture-validation`, `database-design-validation` —
  written locally from `architecture.md`, `PROJECT-KNOWLEDGE.md`, and the
  recheck report; no upstream equivalents existed.
- Installed and committed on branch `feat/agent-skills` (`f4bbfa7`).
- The deck's last requirement is still open: **each skill must catch a
  planted problem of its kind on the board** — that proof has not run yet.
