"""Who may do destructive things with a card (BUG-1/8 decision, 10 Dec 2026).

Framework-free: the routers map ``Forbidden`` to a 403. A board member keeps
editing, moving and commenting; delete/reassign need the card's creator, a
board leader or a workspace owner.
"""
from app import storage
from app.domain.errors import Forbidden


def can_destroy_card(card: dict, user: dict) -> bool:
    if user.get("is_admin"):
        return True
    if card.get("created_by") is not None and str(card["created_by"]) == str(user["id"]):
        return True
    from app.team_boards import record_board_id
    with storage.transaction() as db:
        row = db.execute(
            "SELECT role FROM board_members WHERE board_id=? AND user_id=? AND status='active'",
            (record_board_id(db, card), user["id"])).fetchone()
    return bool(row and row["role"] == "leader")


def require_card_privilege(card: dict, user: dict, verb: str) -> None:
    if can_destroy_card(card, user):
        return
    raise Forbidden(
        f"Only the card's creator, a board leader or a workspace owner can {verb} this card.")
