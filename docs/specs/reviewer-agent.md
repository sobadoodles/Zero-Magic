# Spec: advisory reviewer agent + validation screen (Days 42-44)

Companion to `docs/specs/agent-runner.md` (the builder) and
`docs/validation-policy.md` (which layer decides). Reverses the 7 Dec
"reviewer agent deferred" owner decision; the rules that made it safe to
defer are unchanged and are repeated here as constraints.

## 1. Problem

After a builder run opens a PR and moves the card to **Checks**, the only
signal on the card is the PR link. A human must read the diff cold, and the
Checks → Validation → Done moves are generic stage buttons. The capstone
asks for: CI status on the card, a per-acceptance-criterion review by a
*different* agent than the builder, and a validation screen where a human
passes or sends the work back.

## 2. Decisions

1. **The reviewer is advisory, never a gate.** Its verdict is stored and
   shown; only a human moves a card into Done. This keeps rule 1 of the
   validation policy ("the agent that builds a card never validates it") and
   the core design law: no AI output writes to the board.
2. **A different agent, a different session.** The reviewer never reuses the
   builder's opencode session: it is a separate bounded model call
   (`app/llm.py::ask_structured`) with its own prompt and its own identity.
   The builder's run log and self-summary are inputs, never a review.
3. **Per-criterion, with file/line evidence.** The output schema forces one
   finding per acceptance criterion of the card (invented criteria are
   dropped, missing ones are filled as `unclear`). Every finding carries
   `evidence: [{path, line?, note}]` references into the PR diff.
4. **CI status is fetched, not trusted.** For the PR head commit the reviewer
   reads GitHub's check-runs; `success|failure|pending|unknown`. Offline, no
   token, or a non-GitHub remote is `unknown` - the review still runs.
5. **No new board write surface.** Reviews live in their own
   `card_reviews` table. When a reviewer agent account is configured
   (`REVIEWER_AGENT_USER_ID`), a one-line pointer comment is posted through
   the existing `cards.add_comment` with *that* account - never the builder's
   and never a human's. Without it, the review is UI-only.
6. **The validation screen adds no endpoint either.** Pass = the existing
   `PATCH /cards/{id}/stage {"stage":"Done"}`; send back =
   `{"stage":"Building"}` - both already governed by the state machine and
   the agent refusal (N-2). An optional note is posted as a normal comment.
7. **Spending model quota is an owner action.** Triggering a review is
   admin-only, exactly like the in-app agent launch; reading reviews is
   board-scoped for every member.

## 3. API

| Method | Path | Who | Notes |
|---|---|---|---|
| `POST` | `/api/v1/runner/review` | admin | `{card_id}`; card must be on the caller's board and in `Checks` (or `Validation`) with a finished builder run. 202 + review row; 409 otherwise; 503 when no model is configured. |
| `GET` | `/api/v1/runner/reviews?card_id=` | any board member | Latest reviews, board-scoped (404 for another board's card). |

Review row: `{id, card_id, run_id, commit_sha, verdict, summary,
criteria:[...], ci_status, reviewer_user_id, created_at}`.

## 4. Frontend

The **Validation column header** gains a "Review queue" button (the same
shortcut pattern as the column's `+`). It opens a dialog listing this
board's `Validation` cards, each row:

- title, `#id`, project pill, stage ring;
- **CI** badge (`success/failure/pending/unknown`);
- **review verdict** + one line per acceptance criterion (pass/fail/unclear
  with file references), or an honest empty state when no review exists;
- a note input and two actions: **Pass to Done** / **Send back to Building**.

RTL, keyboard focus, the four states (`stateView`) and `design.md` tokens
apply; the cache-buster is bumped in the same commit.

## 5. Tests

- Backend (`tests/test_reviewer.py`): builder ≠ reviewer; card must be in
  Checks/Validation with a run; cross-board 404; member cannot trigger
  (403); model output with invented criteria is sanitized; missing criteria
  become `unclear`; CI fetch failure → `unknown` but the review is stored;
  the diff is framed as untrusted data in the prompt; agent accounts still
  cannot move a card to Validation/Done.
- Browser (`tests/browser/check_validation_screen.py`): open the screen from
  the Validation column, see the empty-review state, send a card back
  (Validation → Building), then pass it (Validation → Done), note posted.

## 6. Eval (Day 43)

`eval/day43/` holds small fixtures (card + PR files + a scripted model
answer) and `scripts/run_reviewer_evals.py`, which runs the *pure* review
assembly offline and scores: every criterion addressed, invented criteria
rejected, verdict aggregation (any `fail` ⇒ `changes`), evidence paths kept
inside the diff. The report is structural - it measures the reviewer's
contract, not model quality - and says so.

## 7. Out of scope

Auto-blocking on the review verdict, auto-merge, running the reviewer inside
the builder's session, per-line GitHub review comments (the screen renders
them instead), and a second model provider for the reviewer.
