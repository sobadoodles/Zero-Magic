---
name: database-design-validation
description: Validate a Zero Magic schema or query against one-fact-one-place, keys, constraints and transaction rules in storage.py — catch a planted schema problem and prove concurrency with a two-claims-one-winner test.
---

# Database design validation (Zero Magic)

The deck's database skill. This repo's twist: SQLite holds JSON record
payloads plus credential tables, with in-process snapshots and exactly one
Uvicorn worker. Validate against the code that exists, not a textbook
schema.

## Read first

1. `app/storage.py` — schema (`CREATE TABLE`), `load_table`, `flush`,
   `transaction`, `synchronized`, `snapshot`/`restore`.
2. `PROJECT-KNOWLEDGE.md` §3–4 — module map, storage design, limits.
3. `architecture.md` ADR-002/003 — the Postgres branch and what it costs.
4. The deck's "our board, as tables" slide is a reference, not our schema;
   compare honestly, don't pretend parity.

## The checks

1. **One fact, one place.** A value is stored once. A planted problem:
   `card.stage` and a redundant `stage_name` column that can disagree;
   a person's name duplicated in comments and people. Fix with a key or a
   join, and a constraint.
2. **Right keys.** Every table has a primary key; foreign keys are declared
   and `PRAGMA foreign_keys=ON`; indexes exist for join/filter columns
   (`model_calls_user`, `prd_requests_user`, `api_tokens_owner`).
3. **Constraints for rules.** A rule enforced only in Python can be skipped
   by a script or migration. Name the CHECK/UNIQUE/FK that should carry it
   (stage values, unique project names, ≤200 cap, token uniqueness). Read
   SQLite's error messages — constraints are named so errors are legible.
4. **Transactions.** Every write is one `with storage.transaction()`: the
   SQLite commit and the in-memory snapshot restore happen together. A
   crash mid-save rolls back both. A planted problem: a direct
   `db.execute("INSERT ...")` outside the transaction, or a mutation before
   `BEGIN IMMEDIATE`.
5. **Concurrency — two claims, one winner.** Reproduce the deck's race:
   two callers read the same row then both write; assert exactly one wins
   and the other gets 409 (or a retry at a higher isolation level). Use a
   `ThreadPoolExecutor` in a test against a throwaway DB. Snapshotting
   makes this harder than raw SQL — test the real route, not just SQL.
6. **Idempotency.** Sending a confirm twice returns the same receipt, not
   two writes. Check the proposal/cancel flow and `public_proposal`.
7. **N+1.** A handler looping over cards and querying per card is a finding
   (e.g. listing documents before the index existed). Fix with one query +
   a set/dict; measure the query count in a test if practical.
8. **Migrations.** Additive-expand-then-contract; autogenerate cannot see a
   rename (`goal` → `spec` silently loses data). A migration on copied real
   data must prove no goal text is lost. `flush()` deletes rows no longer
   in the snapshot — a partially loaded table is data loss, not cleanup.

## Procedure

For each finding: rule → file:line → probe/test that fails → smallest fix.
Run `python -m pytest -q` after any schema change (333+ tests, no network).
Never edit `data/zero_magic.sqlite3` while the server runs; use
`ZERO_MAGIC_DB` pointing at a temp file, and respect the conftest import
order rule ("Application imported before test database selection" → restart
pytest, do not reorder imports in the app).
