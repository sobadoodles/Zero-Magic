# Spec — Board switching and board-scoped visibility (7 Dec 2026)

## Problem

Boards can be created and people added, but there was no way to *work in* a chosen board:
`board_for_write` silently stamped the caller's first membership, and — the bigger issue —
**reads were not scoped at all**: `GET /api/v1/cards` returned every card on every board to
any signed-in account. The new access helpers (`accessible_board_ids`, `ensure_board_access`,
`ensure_record_access`, written earlier as WIP) existed but no route called them.

## Decision

**One "current board" per account, persisted server-side.** A new `board_selections`
(`user_id` PK, `board_id`, `at`) table records it. `board_for_write` now returns the caller's
selection when it is still accessible, so every existing write path stamps the board the human
actually picked without touching its own code. Selection survives reloads and is validated on
every use: losing membership invalidates it immediately and the old fallback applies.

**Scope by membership, display by selection.** Membership decides what *may* be seen (404, never
403, for records outside it — no id probing); the selection decides what the board views *show*.
An owner is a member of every board implicitly; a member of several boards switches between
them; an account with no accessible board sees no board content at all.

**Routes scoped in this change:**
- `GET /api/v1/cards` — only the selected board's cards (legacy `board_id = NULL` = default board).
- Every card-scoped read/write (`get_card`, update, delete, stage, assignee, dependencies,
  comments) — `ensure_record_access`, so another board's card id is 404 even when guessed.
- `GET /api/v1/projects` and project reads — same treatment.
- `GET/POST /api/v1/team-boards/selection`, `POST /api/v1/team-boards/{id}/select` — new.
- `GET /api/v1/runner/runs` already derives from `board_for_write`, so it follows the selection
  for free.

**Deliberately not board-scoped here:** the people directory and saved Teams (adding people to a
board requires a workspace-wide directory), documents/PRDs and the assistant (workspace tools
today — they get the same treatment when they gain `board_id`). Recorded so the privacy claim is
precise: **cards, comments, projects and agent runs are board-private; directory and documents
are workspace-wide.**

## Frontend

A board `<select>` in the sidebar's WORKSPACE section lists the boards the account belongs to
and shows the current one. Changing it POSTs the selection and reloads the page — a deliberate
full reload, because every view (board, Me, Team, projects, stats, runs) derives from the current
board and a partial refresh is exactly how cross-board leaks would sneak back in. The Team view
keeps its existing board management UI; the switcher is for *working* in a board.

## Done when

- A member of board A only: `GET /cards` shows only A's cards; `GET /cards/{id-in-B}` is 404;
  selecting board B is 404; the board switcher lists only A.
- A member of A and B: selecting B changes `GET /cards` to B's cards, new cards are stamped B,
  and the selection is still B after a fresh read of `/selection`.
- An owner sees and can switch to every board.
- Browser-verified: switch boards in the sidebar and the visible cards change; a member with no
  membership in the other board never sees its cards.
