# Auth model — roles, endpoint families, and the tests that lock them

> Deliverable 6 of the current plan. Maps every "done when" clause in the
> Week-6 AuthN/AuthZ plan to the specific test that enforces it, and states
> the one honest boundary (no real Bearer tokens for agents — parked in
> Week-6 plan, see §6).

## 1. Roles

There are three identities in the system, only two of which are accounts, and
each of those has two credential paths.

| Identity | Where it lives | How it authenticates | What it can do |
|---|---|---|---|
| **Owner** | `users.is_admin = 1` (`app/storage.py:60`) — exactly one row, seeded by `POST /auth/setup` (`app/auth.py:116–138`) | **Cookie** `zero_magic_session` or **Bearer** `Authorization: Bearer <api_token>`; both resolve to the same `users` row | All member powers **plus** invitations, people creation, any-record override, minting / listing / revoking API tokens (mint + revoke additionally require the cookie path), and **implicit Leader of every board** |
| **Leader** | `board_members.role = 'leader'` for one `team_board` — appointed by that board's owner | Cookie or Bearer, same as any account | Member powers **plus** approve/reject join requests, appoint or demote leaders (never the owner), and reassign cards on that board |
| **Member** | `users.is_admin = 0` — any second account via `POST /auth/accept-invite` (`auth.py:358`) **or** self-serve `POST /auth/register` (`auth.py::register`, which also creates the person profile in the same transaction) | Cookie (Bearer minting is admin-only, so members never have tokens) | Board use: cards, comments, briefs, projects, knowledge — with per-record ownership gates |
| **Runner agent** | `users.is_agent = 1` (a Member, **never** an admin) — created/converted by `scripts/provision_runner_agent.py`; `RUNNER_AGENT_USER_ID` tells the worker which account to write back as | Bearer API token (seeded by the provisioning script) or cookie | Member powers on its boards **except** it can never move a card into **Validation** or **Done** (`app/cards.py::change_card_stage` returns 403 on both paths). Build only; a human validates |
| **Agent (assistant)** | No account. Model calls run *under the signed-in user's session* inside `app/assistant.py` | Cannot present credentials of any kind | Only **stages** writes as proposals; the human's own confirm finalises them |

The design law (AGENTS.md / CLAUDE.md / ADR-001) is that the agent is a
*preview producer*, never a writer: `POST /assistant/proposals/{id}/confirm`
has no tool binding, requires `Depends(require_user)`, and re-checks the
account-bound `user_id` on the proposal — so a planted instruction in a card
title or a brief body cannot become a write.

## 2. Endpoint families × permission

Legend: **✓** allowed · **403** forbidden · **404** hidden · **—** no such route
· **own** allowed only for records the caller owns or created.

### Accounts (`/api/v1/auth/*`)

Legend: `Cookie` means the session-cookie path; `Bearer` means `Authorization: Bearer <token>`.

| Route | Owner | Member | Unauth | Notes |
|---|---|---|---|---|
| `GET /status` | ✓ | ✓ | ✓ | Public, reveals whether setup is needed |
| `POST /setup` | — | — | ✓ | One-shot: 409 forever after the first account |
| `POST /login` | ✓ | ✓ | ✓ | Rate-limited per IP and per username |
| `POST /logout` | ✓ | ✓ | 401 | Deletes the session row (cookie-only action) |
| `GET /me` | Cookie ✓ · Bearer ✓ | Cookie ✓ · Bearer ✓ | 401 | |
| `POST /invitations` | ✓ | **403** | 401 | `Depends(require_admin)` (`app/auth.py:171`) |
| `POST /invitation` (validate) | ✓ | ✓ | ✓ | Token-only; returns name |
| `POST /accept-invite` | ✓ | ✓ | ✓ | Once per token, 48 h TTL |
| `POST /register` | — | — | ✓ | Self-serve: creates a person + a **member** account (never admin). 409 until an owner exists; per-IP throttled; 409 on duplicate username or invalid `join_code` |
| `GET /check-username` | ✓ | ✓ | ✓ | Public availability probe; intentionally discloses whether a handle is taken (see OWASP A07) |
| `GET /directory` | ✓ | **403** | 401 | `Depends(require_admin)`; @handle lookup so owners can add teammates by handle; member accounts only |
| `GET /tokens` | Cookie ✓ · Bearer ✓ | 403 | 401 | `Depends(require_admin)`; metadata list, never returns raw token |
| `POST /tokens` | **Cookie only** | 403 | 401 | `require_cookie_admin` — Bearer caller gets 403 "browser session" |
| `DELETE /tokens/{id}` | **Cookie only** | 403 | 401 | Same guard; own tokens (404 otherwise, 409 if already revoked) |

### Cards & comments (`/api/v1/cards/*`)

Router-level `Depends(require_user)` (`app/cards.py:17`). Every signed-in
member may create, list, read, edit, move and comment cards **on boards they
belong to**; **deleting or reassigning** a card needs its creator, a board
leader or the workspace owner (`cards.can_destroy_card`, 403 otherwise).
Board membership decides access: another board's card id is
404 on every route (read, patch, delete, dependencies, comments, stage,
assignee) so ids cannot be probed; the persisted per-user selection decides
which board `GET /cards` lists and which board a new card is stamped with (see
"Team boards" below). There is still **no per-card privacy inside a board**
(PROJECT-KNOWLEDGE.md §5 non-goal). Comment author is server-controlled;
sending `author`/`author_id` in the payload is a 422. `PATCH /cards/{id}/stage`
refuses `Validation` and `Done` for `is_agent` accounts (403) on both credential
paths; humans still make those moves.

### People (`/api/v1/people`)

| Route | Owner | Member | Notes |
|---|---|---|---|
| `POST /people` | ✓ | **403** | `Depends(require_admin)` (`app/team.py:47`) |
| `PATCH /people/{id}` | ✓ | own (else 403) | `team.py:56–58`: `"Only the owner or this person can edit this profile."` |
| `PATCH /cards/{id}/assignee` | ✓ | ✓ | Human-kind only; unknown `person_id` → 404; assignee must belong to (or have home-board access to) the card's board |
| `PATCH /cards/{id}/user-state` | ✓ | ✓ | Personal triage, **self-only** (user id from the session); another board's card → 404. Priority and the one focus pin per (user, board) are private and never merged into the card payload |
| `DELETE /cards/{id}`, `PATCH /cards/{id}/assignee` | ✅ | creator, leader or owner (else 403) | Destructive actions only; editing, moving and commenting stay board-wide. Legacy cards without `created_by` are owner/leader-managed |

### Team boards (`/api/v1/team-boards/*`)

| Route | Owner | Member | Notes |
|---|---|---|---|
| `GET /team-boards` | ✓ (all) | own + invited | Home (default) board is listed implicitly for invited/self-serve accounts |
| `POST /team-boards` | ✓ | ✓ | Creator becomes board owner |
| `POST /team-boards/{id}/select` | ✓ | member only (else 404) | Persists `board_selections`; drives card/project listing and stamping |
| `GET /team-boards/selection` | ✓ | own | The stored selection, or the default board |
| `POST /team-boards/{id}/members` etc. | ✓ | board owner/leader | Membership admin is board-scoped; a leader's direct add becomes a pending request |
| `POST /team-boards/{id}/requests/{uid}/approve\|reject` | ✓ | board owner/leader | Leader decisions join the same two-claims-one-winner probe (`tests/test_team_boards.py`) |
| `PATCH /team-boards/{id}/members/{uid}` | ✓ | board owner/leader | Member ↔ Leader only; the owner's role is 422. Owners appoint the first leader |
| `DELETE /team-boards/{id}/members/{uid}`, `POST /join-code/rotate`, `PATCH /team-boards/{id}` | ✓ | **403** | Owner-only: leaders appoint/demote, they do not remove people or rotate codes |

Access rule: `accessible_board_ids` = every board for the workspace owner;
for everyone else active `board_members` rows **plus the home board** (invited
and self-serve accounts never get a membership row for it), minus an explicit
removal tombstone. A removal from the home board is the only way to lose it.
Locked by `tests/test_board_switching.py`.

### Briefs (`/api/v1/prds/*`)

| Route | Owner | Member | Notes |
|---|---|---|---|
| `GET /prds`, `GET /prds/{id}` | ✓ | ✓ | Shared library, no privacy |
| `POST /prds` | ✓ | ✓ | Sets `owner_id = user.id` (`prds.py:61`) |
| `PUT /prds/{id}` | ✓ | own (else 403) | `prds.py:88–89`: `"Only the brief's creator or owner can edit it."` |
| `POST /prds/{id}/breakdown` | ✓ | ✓ | Rate-limited: 3/min + 1 in-flight |

### Projects (`/api/v1/projects/*`)

| Route | Owner | Member | Notes |
|---|---|---|---|
| `GET /projects` | ✓ | ✓ | Only the current board's projects; includes live `card_count`/`brief_count` |
| `POST /projects` | ✓ | ✓ | Sets `owner_id = user.id` |
| `PUT /projects/{id}` | ✓ | creator (else 403) | `projects.py:39–40`: `"Only the project creator or workspace owner can edit or delete it."` |
| `POST /projects/{id}/deletion-preview` | ✓ | creator (else 403) | Same rule |
| `POST /projects/deletions/{token}/confirm` | ✓ | account-bound (else 404) | Token belongs to a specific `user_id`; a foreign account reaches 404, not 403 |

### Knowledge library (`/api/v1/knowledge/*`)

| Route | Owner | Member | Notes |
|---|---|---|---|
| `GET /knowledge`, `POST /knowledge/search`, `POST /knowledge/ask` | ✓ | ✓ | Shared, board-scoped retrieval |
| `POST /knowledge` (save) | ✓ | ✓ | Records `ingested_by = user.id` |
| `DELETE /knowledge/{source}` | ✓ | importer (else 403) | `knowledge.py:211–212`: `"Only the document's importer or the workspace owner can remove it."` |
| `PUT /knowledge/{source}` (re-attach) | ✓ | importer (else 403) | `knowledge.py:357–358`: same wording |

### Assistant & agent (`/api/v1/assistant/*`)

| Route | Owner | Member | Notes |
|---|---|---|---|
| `POST /assistant/chat` | ✓ | ✓ | Discussion never writes |
| `POST /assistant/agent` | ✓ | ✓ | Read tools run; write tools stage |
| `POST /assistant/proposals/{id}/confirm` | ✓ | own (else 404) | `assistant.py::confirm` checks account binding |
| `POST /assistant/proposals/{id}/cancel` | ✓ | own (else 404) | |

### Documents (`/api/v1/documents/*`)

| Route | Owner | Member | Notes |
|---|---|---|---|
| `POST /extract`, `POST /structure` | ✓ | ✓ | 3/min per account, 2 workers total, no writes |

## 3. The "done when" clauses mapped to their tests

The Week-6 AuthN/AuthZ deliverable's acceptance text is
`hash ✓ · 401 ✓ · 403 ✓ · tests prove each`, plus *"Real API tokens — Bearer
for agents — is the one genuine gap"*. Each clause is locked by a named test:

| Clause | Where it lives in code | Test that proves it |
|---|---|---|
| Passwords are **scrypt-hashed**, not plaintext | `hash_password` (`app/auth.py:52–55`) writes `scrypt$<salt-hex>$<key-hex>` | `tests/test_persistent_workspace.py::test_setup_once_and_password_hash` |
| Anonymous callers reach **401**, not 200/403 | `require_user` (`auth.py:78–87`); routers set `dependencies=[Depends(require_user)]` | `tests/test_persistent_workspace.py::test_private_reads`, `::test_private_write`; `tests/test_documents.py::test_auth_required`; `tests/test_boards.py::test_boards_require_signin` |
| Wrong-role callers reach **403** | `require_admin` (`auth.py:90–93`); per-record owner checks in `team.py`, `prds.py`, `projects.py`, `knowledge.py` | `tests/test_persistent_workspace.py::test_invite_once_and_owner_permissions`; `tests/test_prds.py` (member-on-others'-brief); `tests/test_projects.py` (member 403s); `tests/test_knowledge.py` (re-attach 403 non-importer) |
| Login attempts are **rate limited** and survive restarts | `login_attempts` table, 20 fails / 15 min per IP **and** per username (`auth.py:147–156`) | `tests/test_persistent_workspace.py::test_rate_limit` |
| Sessions are **revocable** (logout, expiry, regeneration) | `logout` deletes the row (`auth.py:163–167`); `invitation` regeneration deletes prior rows (`auth.py:177`); expired rows pruned at login (`auth.py:98`) | `tests/test_persistent_workspace.py::test_cookie_and_logout_revocation`, `::test_expired_session`, `::test_regenerating_invite_revokes_old`, `::test_expired_invite` |
| CSRF / cross-site mutations are **blocked** | `security_headers` middleware (`app/main.py:39–46`); Bearer skip applies **only** with no session cookie (cookie + junk Bearer still guarded) | `tests/test_persistent_workspace.py::test_csrf_guards` (parameterised); `tests/test_api_tokens.py::test_bearer_header_alone_does_not_disable_csrf_checks` |
| Comment author is **server-controlled** (spoofed `author_id` → 422) | `cards.add_comment` derives from session | `tests/test_persistent_workspace.py::test_server_controls_comment_identity`; `tests/test_assistant_actions.py::test_comment_rejects_unknown_author_id` |
| Proposals are **account-bound** (foreign `user_id` → 404) | `assistant.confirm` + `projects.confirm_deletion` | `tests/test_persistent_workspace.py::test_proposal_account_bound`; `tests/test_assistant_actions.py::test_other_conversation_cannot_confirm` |
| AI-written operations **cannot skip confirmation** | Model has no confirm tool; every write goes `preview → approve → receipt` | `tests/test_assistant_actions.py::test_injected_card_text_cannot_trigger_writes`; `tests/test_agent_actions.py::test_injected_card_text_cannot_self_apply` (unauth self-confirm → 401) |
| **Real Bearer API tokens** for external callers (last gap the plan named) | `require_user` Bearer fallback (`auth.py:78–110`); `api_tokens` table (`storage.py`); `require_cookie_admin` for mint/revoke (`auth.py`) | `tests/test_api_tokens.py` — 22 tests covering positive Bearer read/write/assistant, bad / expired / revoked tokens all 401, escalation guards, admin-only for members, cap at 20, plaintext never in DB, `last_used_at` updates only on success, password reset revokes tokens |
| Self-serve **sign-up never mints an owner**, needs an owner first, is throttled, uniqueness-checked, and rolls back on a bad join code; the handle directory is admin-only | `app/auth.py::register` / `check_username` / `directory` | `tests/test_register.py` — 20 tests: `::test_register_blocked_until_an_owner_exists`, `::test_register_never_admin_even_if_payload_injects_role`, `::test_register_ip_throttle_forty_two_nine`, `::test_register_invalid_join_code_409_and_creates_no_account`, `::test_directory_member_forbidden_anonymous_unauthorized` |
| **Leaders decide joins** and **appoint/demote leaders but never the owner**; plain members cannot; board settings stay owner-only | `manages_board` (`app/team_boards.py`), used by `decide` and `set_member_role`; `add_member`/`invite_to_board` already accept leaders (pending) | `tests/test_leader_and_triage.py::test_leader_decides_join_requests_and_appoints_leaders_but_not_the_owner` |
| **Personal triage is self-only and private**: priority + one focus pin per (user, board), 404 off-board, never in the shared card payload | `card_user_state` (`app/storage.py`) + `cards.set_card_user_state` (`app/cards.py`) | `tests/test_leader_and_triage.py::test_triage_is_private_and_one_focus_pin_per_board`, `::test_user_state_is_404_for_a_card_on_another_board` |
| **Destructive card actions are owner-gated** (BUG-1/8 decision): delete and reassign need the creator, a board leader or the workspace owner; edit/move/comment stay board-wide; project deletion refuses to take another member's cards | `cards.can_destroy_card` / `require_card_privilege`, `team.assign_person`, `projects._refuse_foreign_cards` | `tests/test_card_ownership.py` (6 tests) |
| **Cross-board references are refused**: a card cannot link another board's project or prerequisite, and a person without access cannot be assigned | `validate_project(..., user)`, dependency board check, `team.assign_person` | `tests/test_leader_and_triage.py::test_a_card_cannot_link_a_project_from_another_board`, `::test_dependencies_and_assignees_cannot_cross_boards`; isolation itself: `tests/test_board_switching.py` |

## 4. What "done" looks like

- ✅ **Hash** — `hash_password` writes scrypt with per-account salt; verify is
  constant-time; DB dump never contains a password.
- ✅ **401** — every business router declares `require_user`; anonymous hits
  return 401 with a generic message.
- ✅ **403** — `require_admin` for owner-only, per-record `owner_id`/`ingested_by`
  checks for ownership-gated writes; unknown-account foreign proposals return
  404 (not 403) so enumeration cannot probe proposal IDs.
- ✅ **Tests prove each** — the table in §3 maps every clause to a specific
  named test.

## 5. Honest boundaries (recorded, not silent)

1. **API tokens carry the human owner's authority.** `Authorization: Bearer
   <token>` resolves to the same `users` row and role as a session cookie,
   so anything the browser owner can do the token can do — *except* manage
   more tokens. The mint/list/revoke surface requires the browser cookie
   path (`require_cookie_admin`) so a leaked token cannot mint a
   replacement, which is what makes revocation actually revoke. Full
   contract: `docs/specs/api-tokens.md`.
2. **Tokens are unscoped.** A token is not a subset of permissions; it is the
   whole owner. Scoped tokens (`read-only`, `board-only`, etc.) would need a
   router-level allowlist — recorded as out-of-scope in the spec.
3. **No per-card privacy.** A signed-in member on the board (or a bearer
   caller acting as that member) sees every card on that board. Explicit
   non-goal (PROJECT-KNOWLEDGE.md §5). Personal triage — priority and the
   focus pin — is **not card data**: it lives in `card_user_state`, is keyed to
   the account and board, and is never returned in the shared card payload.
4. **No audit log.** `login_attempts` (rate-limit evidence) and
   `api_tokens.last_used_at` are the only durable security-relevant
   records. See A09 in `architecture.md` OWASP checklist.
5. **Single-owner workspace.** `POST /auth/setup` locks permanently after one
   account, so ownership is *effectively* "whoever set up first plus whoever
   the owner invites". Multi-owner / owner-handoff is out of scope for
   prototype.
6. **Sessions and cookies treat `localhost` and `127.0.0.1` as different
   hosts** — cross-host replay will not authenticate, which is correct, but
   switching hosts logs the user out (AGENTS.md). Bearer calls have no
   host-binding concept, so they work from either; the TrustedHost gate
   still applies to the whole HTTP layer.

## 6. Cross-references

- `architecture.md` — **Security — OWASP Top 10 applied** (§A01, §A02, §A03,
  §A04, §A05, §A07, §A08) all point back to tests named here, and to the
  Bearer path via §A01 escalation guards + §A05 cross-origin allowance.
- `docs/specs/api-tokens.md` — the full Bearer contract: schema, lifecycle,
  limits, errors, and out-of-scope notes.
- `docs/specs/agent-tools.md` — the canonical model for AI-writable
  operations; the proposal lifecycle this table relies on. Bearer tokens
  do not weaken this — the model still has no credentials and no confirm
  tool.
- `docs/specs/review-checklist.md` — the process that requires a "Known
  limitation" line for every "not-yet-fixed" item above.
