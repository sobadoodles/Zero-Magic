"""Derived notifications: counts and pointers, computed from live data.

Nothing here stores content — only read-state (comment_reads) and explicit
alerts written by other modules (e.g. board member removal). The bell shows:
- unread alerts (removal notices, future admin messages),
- pending join requests on boards this account owns,
- comments from others on cards assigned to this account, since last read,
- how many AI previews are still awaiting this account.
"""
import time
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app import storage
from app.auth import require_user

router = APIRouter(prefix="/api/v1/notifications", tags=["Notifications"],
                   dependencies=[Depends(require_user)])


class ReadMark(BaseModel):
    model_config = ConfigDict(extra="forbid")
    card_id: int | None = None
    alert_id: int | None = None


def _to_epoch(iso):
    try:
        return datetime.fromisoformat(iso).timestamp()
    except (ValueError, TypeError):
        return 0.0


@router.get("")
def notifications(user=Depends(require_user)):
    items = []
    unread_comment_cards = {}
    with storage.lock, storage.connection() as db:
        for row in db.execute(
                "SELECT id, kind, text, created_at FROM alerts WHERE user_id=? AND read_at IS NULL "
                "ORDER BY created_at DESC LIMIT 20", (user["id"],)).fetchall():
            items.append({"kind": row["kind"], "alert_id": row["id"], "text": row["text"],
                          "created_at": row["created_at"]})
        for row in db.execute(
                "SELECT b.id, b.name, count(*) AS n FROM team_boards b "
                "JOIN board_members m ON m.board_id=b.id "
                "WHERE b.owner_user_id=? AND m.status='pending' GROUP BY b.id", (user["id"],)).fetchall():
            items.append({"kind": "join_requests", "board_id": row["id"],
                          "board_name": row["name"], "count": row["n"]})
        # Personal board invitations wait here until the invited account accepts
        # or declines; accepting adds an active membership immediately.
        for row in db.execute(
                "SELECT i.id, i.board_id, i.created_at, b.name AS board_name, "
                "u.username AS inviter_username, u.person_id AS inviter_person_id, "
                "t.name AS team_name FROM board_invites i "
                "JOIN team_boards b ON b.id=i.board_id JOIN users u ON u.id=i.invited_by "
                "LEFT JOIN teams t ON t.id=i.team_id "
                "WHERE i.invited_user_id=? AND i.status='pending' ORDER BY i.created_at DESC",
                (user["id"],)).fetchall():
            inviter = storage.people.get(row["inviter_person_id"], {})
            items.append({
                "kind": "board_invite", "invite_id": row["id"], "board_id": row["board_id"],
                "board_name": row["board_name"],
                "inviter_name": inviter.get("name", row["inviter_username"]),
                "team_name": row["team_name"] or "", "created_at": row["created_at"],
            })
        reads = {r["card_id"]: r["read_at"] for r in db.execute(
            "SELECT card_id, read_at FROM comment_reads WHERE user_id=?", (user["id"],))}
        mine = [card for card in storage.cards.values() if card.get("assignee")
                and str(card["assignee"].get("identifier")) == str(user["person_id"])]
        for comment in storage.comments.values():
            author = comment.get("author_id")
            if author == user["person_id"]:
                continue  # my own comments never notify me
            created = _to_epoch(comment.get("created_at"))
            card = next((c for c in mine if c["id"] == comment["card_id"]), None)
            if card and created > reads.get(comment["card_id"], 0):
                entry = unread_comment_cards.setdefault(comment["card_id"], {"count": 0})
                entry["count"] += 1
        for card_id, info in unread_comment_cards.items():
            info.update({"kind": "card_comments", "card_id": card_id,
                         "card_title": next(c["title"] for c in mine if c["id"] == card_id)})
    items.extend(sorted(unread_comment_cards.values(), key=lambda i: -i["count"]))
    now = time.time()
    previews = sum(1 for record in storage.proposals.values()
                   if record.get("user_id") == user["id"] and record["status"] == "pending"
                   and record["expires"] >= now)
    if previews:
        items.append({"kind": "previews", "count": previews})
    total = sum(i.get("count", 1) for i in items)
    return {"items": items, "total": total,
            "cards_with_unread": list(unread_comment_cards)}


@router.post("/read", status_code=204)
def mark_read(payload: ReadMark, user=Depends(require_user)):
    if payload.card_id is None and payload.alert_id is None:
        raise HTTPException(422, "Send a card_id or an alert_id.")
    with storage.lock, storage.connection() as db:
        if payload.card_id is not None:
            db.execute("INSERT INTO comment_reads(user_id, card_id, read_at) VALUES (?,?,?) "
                       "ON CONFLICT(user_id, card_id) DO UPDATE SET read_at=excluded.read_at",
                       (user["id"], payload.card_id, time.time()))
        else:
            done = db.execute("UPDATE alerts SET read_at=? WHERE id=? AND user_id=? AND read_at IS NULL",
                              (time.time(), payload.alert_id, user["id"]))
            if not done.rowcount:
                raise HTTPException(404, "Alert not found.")
