# Spec: Team & Me system

Decided with the mentor 30 Nov 2026. Companion to `docs/specs/boards.md`
(tenancy P-phases); this file names what those phases are *for*.

## 1. Decisions

1. **Team = board, hard isolation.** Different teams work on different
   boards. Anyone not invited *and* verified (join request approved by the
   board) cannot see the board's cards, projects, people, documents or
   assistant answers. This promotes boards P2/P3 (scoping) from plumbing
   to product-defining work — without them the Team system is a lie.
2. **Role ladder (per board):**
   | Role | Scope | Powers |
   |---|---|---|
   | Owner | workspace (`is_admin`) | everything, everywhere; implicitly a leader of every board |
   | Leader | one board | approve/reject joins, appoint or remove leaders, reassign any card in the board, see the board's Team dashboard |
   | Member | one board | own cards, act on own AI previews, comment, personal triage |
   | AI agent | — | unchanged: non-human assignee kind; writes only via preview → approval → receipt |
   Leaders are appointed by the board's owner (workspace owner until
   board-transfer exists). `board_members.role` gains `leader`; the column
   already exists, CHECK-constrained to the three values.
3. **Me becomes a system with stored facts.** Chosen actions 30 Nov:
   - **Inline approvals** — Approve / Discard buttons on "Awaiting your
     approval" rows, calling the existing confirm/cancel endpoints with the
     same receipt rules. No new write path, design law untouched.
   - **Reply inline** — a comment box on each of my cards in the Me view;
     uses the existing `POST /cards/{id}/comments`; author stays
     server-controlled.
   - **Triage: priority + focus pin** — first genuinely personal state:
     `card_user_state(user_id, board_id, card_id, priority NULL|'high'|'normal'|'low', focus INTEGER 0|1, updated_at REAL)`
     with FKs; at most one `focus=1` per (user, board) — a named partial
     unique index. Priority/focus are **private to their owner**: other
     people see the card, never my ranking (the board keeps no per-card
     privacy, but personal state is not card data).
   - Deferred: "my week in numbers" — needs stage-change history
     (`card_events`), parked until after P3 (see backlog).

## 2. Consequences

- **Database:** one new table + CHECK on `board_members.role`; both must
  satisfy @database-design-validation (keys, constraints, two-claims-one-
  winner approve test already covers join decisions — leader decisions join
  the same probe list).
- **API:** `PATCH /cards/{id}/user-state` (triage, self-only, 404 for other
  boards' cards); Team dashboard route becomes board-scoped in P4.
- **docs/auth-model.md:** new Leader row in the roles × endpoint-family
  matrix; the done-when clause for every leader power names a test.
- **architecture.md / OWASP:** A01 gains the cross-board 404 rule once P2
  lands; join-approval drift fix (the 30 Nov Gaps finding) is resolved by
  deriving owner from `team_boards.owner_user_id`, not storing it twice.
- **Frontend:** Team view shows *this board's* roster + workload + updates
  once P4 lands; Me rows gain triage affordances (pin + priority menu) and
  inline approve/reply. RTL rules apply to every new row type.

## 3. Build order (updated queue)

1. **Quick wins, no P2 needed** — inline approvals + inline reply on Me
   (reuse existing, tested endpoints).
2. **P2 scoping** — cards/comments/projects/people carry `board_id`;
   cross-board 404s; isolation tests per route family.
3. **Leader role** — appointment, join-approval UI in the sidebar switcher
   slot reserved for it, auth-model row.
4. **Triage** — `card_user_state`, `PATCH .../user-state`, Me controls.
5. **P3/P4** — documents/briefs/budgets scoped; Team dashboard per board
   (name, roster, per-person stats, updates feed).
6. Later: `card_events` → my-week numbers + deep KPIs + cycle time.

## 4. Open defaults (say so if wrong)

- Workspace owner is implicitly leader of every board: **yes**.
- Only owners/leaders create boards; member-created boards: **no** (cap 10
  per owner stays).
- Priority is a 3-value enum, not free ordering: **yes** (drag-order within
  a priority can come later without schema change).
- Focus pin = "today", one per board, cleared by pinning another: **yes**.
