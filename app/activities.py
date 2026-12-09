"""Append-only activity stream — one row per meaningful card event.

Decided 1 Dec 2026: per-project logs show the FULL stream (created, stage
moves, comments, assignments). The clock starts at ship day: history before
this table exists is honestly absent, not faked.

record() opens its own storage.transaction(); nested calls reuse the
connection already held by @storage.synchronized routes, so it works both
from a route and from the assistant's confirm path (which passes a real
user dict) and from legacy internal callers that pass no user (recorded
with a null actor — visible as "the board" in the UI, never invented).
"""
import time

from app import storage


def record(card, kind, actor_user_id, actor_name, text):
    with storage.transaction() as db:
        db.execute(
            "INSERT INTO card_events(board_id, card_id, project_id, kind, actor_user_id, actor_name, text, created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (card.get("board_id"), card["id"], card.get("project_id"), kind,
             None if actor_user_id is None else int(actor_user_id), actor_name, text, time.time()))


def actor_of(user, default_name="the board"):
    """user is a dict from the routes/assistant; internal callers may have
    none — record a null actor rather than crashing or inventing a person."""
    if isinstance(user, dict):
        return user.get("id"), user.get("name", default_name)
    return None, default_name
