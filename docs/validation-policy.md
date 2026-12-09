# Validation policy (Day 43) — which layer blocks, which advises, what needs a human

**Owner decision, 7 Dec 2026:** the automated *reviewer agent* is deferred. This page records
the validation policy as it actually is today, so no layer is mistaken for another.

## The layers

| Layer | Blocks or advises | What it catches | What it cannot catch |
|---|---|---|---|
| Pydantic schemas + domain state machine | **Blocks** (422/409) | Bad payloads, illegal stage moves, unfinished prerequisites | A wrong-but-well-formed change |
| Backend test suite (507 tests, zero network) | **Blocks in CI** | Regressions in behaviour, auth, the preview/approval law, runner orchestration, input validation, agent assignment | Anything no test describes |
| CI security scans (bandit, pip-audit, gitleaks) | **Blocks** (pip-audit advisory until triaged) | Dangerous patterns, known CVEs, committed secrets | Novel vulnerabilities, logic bugs |
| Frontend contract guard + 8 browser checks (2 in CI) | **Blocks** (cache-buster + the 2 CI checks) / manual evidence | Stale-asset mixing, login/boot regressions, broken UI wiring | Visual regressions nobody asserted |
| Runner guardrails (caps, deny-list, isolation, non-admin agent identity, own-assignment claim) | **Blocks the run** | Runaway spend, network shells, agent pushes, `.env` reads, agent self-validation, claiming someone else's card | Interpreter-based egress, host shell authority — see `docs/specs/runner-isolation.md` |
| Structured security log (`app/observability.py`) | **Advises** (no alerting) | Login failures/rate limits, token revokes, agent stage refusals | Collection, alerting, retention — deployment follow-on |
| Agent self-report (run log, PR body) | **Advises only** | What the agent thinks it did, including refused injections | Anything the agent got wrong or omitted |
| **Human review on the PR and in Validation** | **Decides** | Scope, correctness, design fit, "can I explain this line?" | — |

## Rules that do not change when automation improves

1. **The agent that builds a card never validates it.** Today there is no automated reviewer, so
   the builder's own summary is explicitly *advisory* and is never treated as a check.
2. **Nothing merges without a human.** The wrapper opens PRs; only a person merges. Branch
   protection on `master` is what makes this a platform rule rather than a habit.
3. **A green CI run is necessary, not sufficient.** It proves the tests pass, not that the diff
   is the change the card asked for.
4. **Validation is a human stage.** `Checks → Validation → Done` is a manual decision to read the
   diff and explain it; sending back goes `Validation → Building`, and a failed agent attempt can
   go `Building → Ready` for another run.
5. **If a reviewer agent is added later**, it must post *per-acceptance-criterion* findings with
   file/line references, it must not share the builder's session, and it must be measured with an
   eval set before its verdict is allowed to block anything. Until then its place in this table
   is "advises", and the human remains the only approver.
