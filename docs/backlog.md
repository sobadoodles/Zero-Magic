# Zero Magic — living backlog

**Rules:** Updated at every commit/milestone — never let it drift from reality.
"Done" entries keep their commit hash. "Understand" entries are phrased as
questions you must be able to answer cold at the end of the day (defense prep,
rubric: Explainability 20 pts). If something moves, it moves here first.

Last update: 10 Dec 2026, owner-gated destructive actions + similar-card search (threshold from real examples).

---

## ✅ Done

| Item | Where |
|---|---|
| A01 knowledge-doc overwrite gate | `f93fe3e` → merged `a8e9db6` |
| pypdf 6.21.4 (18 CVEs) | `d89e590` → merged `a21fa6f` |
| CSRF Bearer-only rule | `65199e5` → merged `fc15989` |
| Model-call budget 20/min per account + per-user previews cap (BUG-7) | `0b6bf68` → merged `315e85d` |
| design.md token contract | `87558b6` → merged `00be70c` |
| Profiles: account dialog, generated avatars + colour picker, `seed_demo.py` | `01f0ece` → merged `10c965d` |
| Six-branch integration + drift reconciliation | `398a46c` on `integrate/recheck-fixes` |
| Dashboard feeds: GET /assistant/proposals, GET /people/{id}/comments | `ed985ba` |
| Phase 0 — Boards, reusable Teams, automatic directory, board invites, "most handled", `work_type` | `c768baa` (`feat/boards-p2-scoping`) |
| Phase 1 — design-system + shell pass: `--backdrop` token, 44px primary chrome, mobile rail fix, sanctioned compact exceptions | `feat/boards-p2-scoping` |
| Runner P1 — failed run parks in `Building`, no retry storm | `641e5cc` |
| Runner P2 — resume-on-reply (live-verified: same PR, 2nd commit) + card "Agent runs" panel (browser-verified) | `071729f`, `2748249` |
| Runner P3 — scoped-token push + dedicated bot account helper (branch protection on `master` still a GitHub setting) | `2d06e48`, `5deb52c` |
| Runner P4 — wrapper-enforced turn cap + inline network/push deny-list | `8e8cfba` |
| Runner P5 — isolation ADR + 14-row threat list + live planted-instruction experiments (incl. the `--standalone` fix and the `python urllib` residual) | this commit: `docs/specs/runner-isolation.md`, `docs/security/agent-threats.md` |
| Personal triage UI — pin + priority on Me rows, read-only chips/star on board cards, triage ranking | `44efb5b` |
| Leader roster can_manage + private triage preload | `a9ebba7` |
| Advisory reviewer agent + review queue (Checks → Validation → Done) + Day-43 eval | this commit: `app/reviewer.py`, `docs/specs/reviewer-agent.md`, `eval/day43/report.md` |

## Reviewer round 2 (9 Dec 2026)

| Finding | Status | Where |
|---|---|---|
| N-1 runner rewrote the repository's git author | Fixed | identity now passed per commit/agent env (`app/runner.py::_git_identity_env`); `tests/test_runner.py` checks the repo's local config stays empty. The 32 mis-attributed commits are history and stay as-is; the repo's local `user.name` override was removed. |
| N-2 agent token could move a card to Done | Fixed | `users.is_agent` + 403 in `change_card_stage` for Validation/Done; `tests/test_agent_identity.py` covers cookie and Bearer. |
| N-5 runner account was an admin | Fixed | `scripts/provision_runner_agent.py` creates/converts a **non-admin agent**, seeds its token, and grants board membership. The live `runner-bot` was converted on 9 Dec (id 5, boards 1–2); new boards need `--board-id`. |
| N-3 runner built against `master` (one commit) | Partly | `_default_base()` now follows `origin/HEAD` (or `RUNNER_BASE`); **still needs a real main branch**: merge the feature branches and set the GitHub default. |
| N-4 cards cannot be assigned to an agent | Fixed | assignment stored as `kind: "agent"` (`app/team.py`); the poll worker claims only its own assigned cards and fails closed without an identity (`app/runner.py::assigned_agent_id`); `tests/test_agent_assignment.py` |
| A09 security/application logging | Fixed (prototype scope) | structured JSON events in `app/observability.py`; login failure/rate-limit, token revoke, agent-stage refusal; `tests/test_logging.py` |
| browser checks not in CI | Fixed (2 of 7) | CI matrix runs login-JS and boot-resilience checks against their own fresh DB/port |
| defense/validation docs stale | Fixed | `docs/defense.md` refreshed (507 tests, 7 checks/2 in CI, 5 jobs, P0–P2 story, cold questions, honest gaps); `docs/validation-policy.md` counts and agent-identity/logging rows updated |
| N-6 garbled PR text | Fixed (unproven in a live PR) | agent env now forces `PYTHONIOENCODING=utf-8` / `PYTHONUTF8=1` (`app/runner.py::agent_env`), locked by `tests/test_runner.py`. Root cause is the Windows legacy code page; verify on the next live run. |
| plan-coverage overclaims (three-tier ✅) | Fixed | row 23 is 🟡 "decided, not built" |

### P1 — input correctness (same round)

| Bug | Status | Where |
|---|---|---|
| BUG-2 card text uncapped | Fixed | `app/schemas.py`: title 200, goal 2000, criterion 500 (max 12), scope 1500; `tests/test_input_validation.py` |
| BUG-3/9/10 invisible-only text | Fixed | one rule in `app/schemas.py` (`U+3164`, `U+2800`, `U+115F`, `U+034F`, zero-width/bidi …) applied to titles, passwords (`Credentials.password`) and PRD content |
| BUG-4 Arabic/Persian name duplicates | Fixed | `PersonName` folds yeh/kaf via the same table as `normalize_for_search`; `app/team.py`, `app/auth.py` |
| BUG-11 unbounded single skill | Fixed | `ShortText` (60 chars) in `app/team.py` and `app/member_profiles.py` |
| BUG-12 expired preview stuck `pending` | Fixed | `app/assistant.py::public_proposal` derives `expired` |
| A10 lone surrogate → 500 | Fixed | schema `reject_surrogates` + `UnicodeEncodeError → 422` backstop in `app/main.py` |



- [x] Me/Team frontend views — committed `9d94bd3`
- [x] Visual language from `ui ux/` references — ALL FIVE SLICES DONE 25 Nov:
      A tokens `596b711` · B sidebar `482330b` · C Me-dashboard `f3d621e` ·
      D-E roster/auth polish `c25976a`. Verified live: 15-point serve smoke +
      323 backend tests. (Mentor call: hybrid palette, sidebar nav.)

## ⬜ Next (agreed queue, in order)

- [x] **Team & Me system step 1** — inline approvals + inline reply shipped
      `ac782c9` (browser-verified via tests/browser/check_me_inline_actions.py).
      Also fixed the initials() regression the mentor screenshotted (`570f5eb`).
- [ ] **Team & Me system** — spec `docs/specs/team-system.md` (30 Nov
      decisions: team = board with hard isolation; Owner/Leader/Member;
      Me gains inline approvals, inline reply, triage pin+priority).
      Build order: 1) inline approvals + reply (no P2 needed) · 2) P2
      scoping · 3) Leader role + join-approval UI · 4) `card_user_state`
      triage · 5) P3/P4 board-scoped docs/dashboard.
      *Backend part of 2-4 shipped 9 Dec: board switching/scoping (`cfb55ee`),
      cross-board references 404, Leader join decisions + member↔leader role
      changes, and `card_user_state` with `PATCH /cards/{id}/user-state`.
      Locked by `tests/test_board_switching.py` and
      `tests/test_leader_and_triage.py`.
      Leader/triage UI: leaders manage joins + roles from the roster
      (`a9ebba7`); triage pin + priority shipped on the Me rows with
      read-only marks on board cards (`check_triage.py`, 9 Dec).*
- [x] **Project log** — shipped this batch: card_events stream (created/moved/
      commented/assigned/unassigned), GET /projects/{id}/activity, "Log"
      button per project row, dialog verified by screenshot. Decided 1 Dec.
- [ ] **Deadlines** — card due dates: a `due_date` on cards, set from the card
      drawer, shown on the board card and Me view; overdue + not-Done wears
      the attention yellow and raises a bell item ("N cards overdue");
      setting/moving a deadline becomes a `card_events` kind so project logs
      and future KPIs (on-time rate, overdue count) come free. Sketch needs
      one mentor decision: per-card only, or also per-project milestone dates.
- [ ] **Notifications bell wiring** (backend ready: /notifications, alerts,
      comment_reads; frontend markup partial, JS unwired) + unseen-comment
      dots on board cards.
      *Board invites now surface in the bell with accept/decline (`c768baa`);
      alerts, comment_reads and unseen-comment dots are still unwired.*
- [ ] **Account sheet upgrade** — edit name/skills/job title/contact/status +
      away switch, change-password form, sign-out-everywhere, my-tokens list
      (endpoints already committed on this branch).
- [ ] **Glance report on Me** — donut (% done) + ranked stage bars
      (Training-Tracker style; CSS ready, JS builder pending).
- [ ] **Global search** in the rail (cards + people).
- [ ] **Persian UI language** (string table + data-i18n; merges the dir-toggle).
- [x] **Teams dialog restyle** — "+" chooser popup ("Create a board" / "Join
      with a code"), LeaseFlow panels, roomy list rows (chosen 1 Dec; verified
      via direct screenshot review — and the screenshots caught the stacked-
      dialog and double-intro bugs fixed in the same batch).
- [ ] **Conftest shared-reset refactor** — the per-file table tuples have now
      caused two FK incidents (team_boards, then alerts/comment_reads/card_events).
      Move the list to one conftest helper; files stop hand-enumerating tables.
- [ ] **Visual follow-ups** (found during the smoke, small): dead `.app-bar`/
      `.header-actions` CSS cleanup; RTL pass should extend to the new nav rows;
      chart colours from the pastel folder set when KPI stats land.
- [x] **KPI stats for the team-lead dashboard** — `8bbfdbd` (GET /api/v1/stats +
      workload strip; chart colours deferred to the pastel-set follow-up).
- [x] **Frontend beauty pass** — `74acf1a` (empty-state motif, reduced-motion).
- [x] **Inline card editing from the Me view** — `f4e66bb` (move-next rows).
- [x] **Project documents and briefs open from the Me view** — `f4e66bb`.

- [ ] **KPI deep metrics** — cycle time (Spec→Done), WIP age, validation-queue
      dwell. Needs a small `card_events` table (stage-change history); today
      only current stage is stored.
- [x] **Four coding-agent skills** — `f4bbfa7`: webapp-testing + frontend-design
      adapted from `anthropics/skills` (Apache 2.0); owasp-audit,
      architecture-validation and database-design-validation written locally
      from this repo's docs. Installed in `.opencode/skills/`, auto-discovered.
      Still to prove: each catches a planted problem of its kind on the board.
- [ ] **Cards gated by owner** (BUG-1/8 — your decision, still no code) +
      `docs/auth-model.md` flip from "by design" to gated.
- [x] Quick validation bugs: BUG-2 (card field caps), BUG-3/9/10 (invisible-only
      text in titles, passwords & briefs), BUG-11 (per-skill cap), BUG-12
      (expired preview now reports `expired`) — `tests/test_input_validation.py`.
- [x] Persian BUG-4 (name normalisation: Arabic yeh/kaf → ی/ک, shared with
      `normalize_for_search`). BUG-5 (RTL Vazirmatn + full sweep) still open.
- [x] Lone-surrogate **422** (schema rejection + a `UnicodeEncodeError` backstop):
      `tests/test_input_validation.py`; A10 updated.
- [ ] Hygiene remainder: generic import-failure reason (server-path leak), `/docs`
      off outside dev, scrypt cost raise.
- [ ] architecture.md OWASP checklist → 2025 list + A10 row + fix remaining claims.
- [ ] Root guides → one `README.md`; spec-before-code habit going forward.
- [ ] **Environments spec** `docs/specs/environments.md` (join link + owner-approved
      membership + launcher; capstone-first, tenancy-next split agreed 25 Nov).
- [ ] Mentor `qa-scripts` rerun against `integrate/recheck-fixes`.

## 🧭 Beyond the report (curriculum rubric gaps)

- Agent runner: card→PR headless, isolation, scoped tokens, caps (25 pts)
- CI gate + reviewer agent (20 pts QA incl. evals) → CI gate is green on PR #13; the reviewer agent exists as **advisory** with a structural eval (`eval/day43`), a live-model eval is still open
- Gitea PR flow / protected main, generated TypeScript client (20 pts arch)
- Compose deployment over HTTPS (15 pts Git/security/deploy)
- Live funnel demo + line-by-line defense prep (20 pts explainability)

## 🧠 Understand by end of day (today's work)

1. Why does a *junk* Bearer header used to disarm the CSRF guard, and why is the fix
   "Bearer-only means **no cookie present**" rather than "validate the token twice"?
   (credential path vs header existence; require_user resolves cookie first)
2. Why is the model budget charged **before** the provider call, why is it shared
   across the five paid routes, and why do 422/401 requests stay free?
3. Why can one member no longer lock everyone out of previews? (per-user cap vs the
   old shared MAX_PROPOSALS=200)
4. What makes `GET /assistant/proposals` safe *by construction* — i.e., why is there
   no person-id parameter to guess? (account-bound law: no id → nothing to enumerate)
5. Why does the app refuse photo uploads for avatars and what attack surface does
   the generated-avatar policy remove? (uploads = the app's first binary surface:
   content sniffing, memory bombs, stored XSS via SVG — all avoided)
6. Where do the six stage colors live and what is the design.md extension law?
7. How does the merged `integrate/recheck-fixes` history read — why one merge commit
   per branch and what drifted between branches that needed reconciliation?
8. Why does changing `styles.css` do nothing in the browser until `?v=` in
   `index.html` is bumped — which half of the page is `no-store` and which half is
   cached, and what did the "it got worse" screenshot-state actually mix?
   (New HTML + old cached CSS.)

## Done (also new)

| Item | Where |
|---|---|
| Me dashboard + Team roster views (tabs v1) | `9d94bd3` |

## Parking lot (ideas not committed)

- Environments launcher UI mock (tenancy v2)
- KPI export (CSV) — after the stats exist
- Audit log — becomes *mandatory* only if card gating is rejected; currently gated by
  the "cards by owner" decision above
