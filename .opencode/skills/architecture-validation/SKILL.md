---
name: architecture-validation
description: Validate a Zero Magic change against the six ADRs and the three-tier dependency direction in architecture.md — catch a planted architecture problem and show the code line that follows (or violates) the decision.
---

# Architecture validation (Zero Magic)

The deck's architecture skill: an ADR the code does not follow is a wish.
This skill checks the decision against the repo, not against memory.

## Read first

1. `architecture.md` → the six ADRs. ADR-001 is the three-tier dependency
   direction; it also names the top three -ilities (maintainability,
   testability, security). The ADR-002/003 Postgres branch matters for any
   deployment or data-layer change.
2. `app/domain/card_state.py` → the pure, injectable stage machine — the
   reference example of a rule kept in one place.
3. `docs/specs/agent-tools.md` → the only legal write path for AI output.
4. `docs/specs/boards.md` → the tenancy phases; know which are implemented.
5. `AGENTS.md` → the design laws in compact form.

## The checks

1. **Dependency direction (ADR-001).** Domain rules must not import from
   routers, storage or the LLM. Routers call domain functions, never the
   reverse. A planted problem: a stage transition computed inline in a
   router with a duplicated `MOVES` table. Fix: move it to `card_state.py`.
2. **One fact, one place.** A stage's legal moves, a role's permissions, a
   token's lifetime exist once. Find duplicated constants or copy-pasted
   checks; name the single owner.
3. **Three tiers.** Entry `main.py` mounts routers; `app/` modules are
   routers/services; `storage.py` is the only persistence layer. A router
   must not open its own SQLite schema or bypass `storage.transaction()`.
4. **Explainability.** For every ADR, find the line of code that follows it
   and the line in `AGENTS.md`/rules that points an agent to it. If neither
   exists, the ADR is unverified — say so.
5. **Write law.** Nothing writes to the board without account-bound,
   expiring preview → approval → idempotent receipt. Discussion and model
   output can never write directly. A new AI-writable operation that skips
   `docs/specs/agent-tools.md` is a Problem, regardless of tests.
6. **Single worker.** In-process locks and snapshots break with >1 Uvicorn
   worker. Any deployment config with multiple workers is a finding.
7. **Coupling of contract change.** An API field rename must land in backend
   and frontend together; a stale cached frontend is the known failure
   mode (bump the `?v=` in `index.html`).

## Procedure

State the decision being checked in one sentence, then show the concrete
file:line that implements it and the test that proves it. If a planted
problem exists, report: decision → violated rule → file:line → smallest
fix → test that would fail before it. Do not rewrite the ADR to match bad
code; fix the code, then update the ADR in the same PR if its scope changed.

For a two-minute defense (the deck's exercise), speak in this order:
**what you decided → what you gave up → why not the other option → show me
the line in code.** Keep it honest about costs; a decision that costs
nothing is not a decision.
