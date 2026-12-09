"""Per-account rolling budget for every route that spends a paid model call.

Closes the OWASP A06 (2025 Insecure Design) finding from the 24 Nov recheck:
before this, 30 back-to-back `/knowledge/ask` calls produced 30 provider calls
and no 429 — with a real Groq key any member could spend the team's quota in
seconds. The pattern reuses `app/prds.py::reserve_generation` (durable rows,
per-user, rolling minute), with two differences:

  * the budget is **shared** across chat, the agent and the three grounded-ask
    routes, so switching routes does not reset anyone's allowance; and
  * there is no in-flight slot — these calls are request-scoped and bounded by
    their own turn caps (`AGENT_MAX_ROUNDS`) and provider timeouts.

The PRD breakdown keeps its own stricter limiter (3/min plus one in-flight);
it is intentionally not charged to this budget, so a breakdown never crowds
out ordinary chat.
"""
import time

from fastapi import HTTPException

from app import storage

MODEL_CALLS_PER_MINUTE = 20


def reserve_model_call(user_id, route):
    """Charge one model call to the account's rolling minute. Raises 429 when
    the budget is spent; call it *before* the provider call so a denied
    request costs nothing. A counted call includes provider failures — the
    attempt, not the success, is what spends quota."""
    now = time.time()
    with storage.lock, storage.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM model_calls WHERE started_at<?", (now - 3600,))
        if db.execute("SELECT count(*) FROM model_calls WHERE user_id=? AND started_at>?",
                      (user_id, now - 60)).fetchone()[0] >= MODEL_CALLS_PER_MINUTE:
            raise HTTPException(
                429, f"Limit: {MODEL_CALLS_PER_MINUTE} model calls per minute per account "
                     "across chat, the agent and grounded asks. Please wait.")
        db.execute("INSERT INTO model_calls VALUES (?,?,?)", (user_id, route, now))
