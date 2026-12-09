from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from app.auth import require_user

from app import storage, team
from datetime import datetime, timezone
import time

from app.schemas import (
    CardCreate,
    CardStageUpdate,
    CardUpdate,
    CommentCreate,
    CommentRead,
)
from app.observability import security_event

router = APIRouter(prefix="/api/v1/cards", tags=["Cards"], dependencies=[Depends(require_user)])


class DependenciesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    depends_on: list[int] = Field(default_factory=list, max_length=30)


class CardUserStateInput(BaseModel):
    """Personal triage. `priority: null` clears the priority; omitting a field
    leaves it unchanged. A body with neither field is a client bug, not a no-op."""
    model_config = ConfigDict(extra="forbid")
    priority: str | None = Field(default=None, pattern="^(high|normal|low)$")
    focus: bool | None = None


# Week 5 three-tier: the rules moved to app/domain/card_state.py; these names
# are re-exported so existing consumers (assistant staging, tests) are unchanged.
from app.domain.card_state import ALLOWED_TRANSITIONS, legal_next, transition_error  # noqa: E402


def _stage_of(card_id):
    card = storage.cards.get(card_id)
    return card["stage"] if card else None


def _scoped_card(card_id: int, user) -> dict:
    """Board-scoped fetch: another board's card is 404 (never 403, no id probing)."""
    from app.team_boards import ensure_record_access
    card = storage.cards.get(card_id)
    if card is None:
        raise HTTPException(status_code=404, detail="Card not found")
    with storage.transaction() as db:
        ensure_record_access(db, card, user, "Card")
    return card


def can_destroy_card(card: dict, user: dict) -> bool:
    """Who may delete or reassign a card: its creator, a board leader, or a
    workspace owner. Everyone on the board keeps edit/move/comment (the
    10 Dec decision on BUG-1/8) - only the destructive actions are gated.

    Legacy cards have no ``created_by``; they are owner/leader-managed only.
    """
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
    raise HTTPException(
        status_code=403,
        detail=f"Only the card's creator, a board leader or a workspace owner can {verb} this card.")

@router.post("", status_code=status.HTTP_201_CREATED)
@storage.synchronized
def create_card(payload: CardCreate, user=Depends(require_user)):
    from app.projects import validate_project
    from app.team_boards import board_for_write
    validate_project(payload.project_id, user)
    card_id = next(storage.card_ids)

    card = {
        **payload.model_dump(),
        "id": card_id,
        "stage": "Spec",
        "assignee": None,
        "depends_on": [],
        # P2 scoping: every record belongs to the writer's board.
        "board_id": board_for_write(user),
        # Ownership (10 Dec 2026): destructive actions are gated on the creator.
        # Legacy cards predate this field and are owner/leader-managed only.
        "created_by": user["id"],
    }

    storage.cards[card_id] = card
    from app.activities import record, actor_of
    who_id, who = actor_of(user)
    record(card, "created", who_id, who, "created this card")
    return card


@router.get("")
@storage.synchronized
def list_cards(user=Depends(require_user)):
    """Only the caller's current board. Membership decides access (see _scoped_card);
    the persisted selection decides which board's cards are listed."""
    from app.team_boards import content_board_id, record_board_id
    with storage.transaction() as db:
        board_id = content_board_id(db, user)
        return [
            {**card, "comment_count": sum(
                comment["card_id"] == card["id"]
                for comment in storage.comments.values()
            )}
            for card in storage.cards.values()
            if record_board_id(db, card) == board_id
        ]


class SimilarCardsInput(BaseModel):
    """Free text to compare against this board's cards (the create dialog sends
    the title, optionally the goal and criteria)."""
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    goal: str = Field(default="", max_length=2000)
    acceptance_criteria: list[str] = Field(default_factory=list, max_length=12)
    exclude_card_id: int | None = None
    limit: int = Field(default=5, ge=1, le=10)


@router.post("/similar")
def find_similar_cards(payload: SimilarCardsInput, user=Depends(require_user)):
    """Near-duplicate cards on the caller's board, ranked by embedding similarity.

    Advisory: it never blocks a create. Board-scoped like every card read - the
    candidates are only the caller's board's cards.
    """
    from app import card_similarity
    from app.team_boards import content_board_id, record_board_id
    with storage.transaction() as db:
        board_id = content_board_id(db, user)
        cards = [c for c in storage.cards.values() if record_board_id(db, c) == board_id]
    text = "\n".join([payload.title, payload.goal, *payload.acceptance_criteria]).strip()
    model = card_similarity.get_model()  # 503 with a plain message when unavailable
    results = card_similarity.similar_cards(
        text, cards, model=model, exclude_id=payload.exclude_card_id, limit=payload.limit)
    return {"threshold": card_similarity.DEFAULT_THRESHOLD, "results": results}


@router.get("/user-state")
@storage.synchronized
def list_card_user_state(user=Depends(require_user)):
    """The caller's private triage for the board they are working in.

    Only the account's own rows are ever returned; there is no user or card
    parameter to guess, so this cannot leak a teammate's ranking. Used by the
    board and Me views to render the pin and priority after a reload.
    """
    from app.team_boards import content_board_id
    with storage.transaction() as db:
        board_id = content_board_id(db, user)
    with storage.connection() as db:
        rows = db.execute(
            "SELECT card_id, priority, focus, updated_at FROM card_user_state "
            "WHERE user_id=? AND board_id=?", (user["id"], board_id)).fetchall()
    return {"board_id": board_id,
            "items": [{"card_id": row["card_id"], "priority": row["priority"],
                       "focus": bool(row["focus"]), "updated_at": row["updated_at"]}
                      for row in rows]}


@router.get("/{card_id}")
@storage.synchronized
def get_card(card_id: int, user=Depends(require_user)):
    return _scoped_card(card_id, user)


@router.patch("/{card_id}")
@storage.synchronized
def update_card(card_id: int, payload: CardUpdate, user=Depends(require_user)):
    card = _scoped_card(card_id, user)

    updates = payload.model_dump(exclude_unset=True)
    if "project_id" in updates:
        from app.projects import validate_project
        validate_project(updates["project_id"], user)
    # work_type is optional and clearable; store a plain string, never null.
    if "work_type" in updates:
        updates["work_type"] = (updates["work_type"] or "").strip()
    card.update(updates)

    return card


@router.delete("/{card_id}", status_code=status.HTTP_204_NO_CONTENT)
@storage.synchronized
def delete_card(card_id: int, user=Depends(require_user)):
    card = _scoped_card(card_id, user)
    require_card_privilege(card, user, "delete")

    # Remove this card from other cards' prerequisite lists.
    # Keep the other cards and their remaining prerequisites.
    for other_card in storage.cards.values():
        dependencies = other_card.get("depends_on", [])
        if card_id in dependencies:
            other_card["depends_on"] = [
                dependency_id
                for dependency_id in dependencies
                if dependency_id != card_id
            ]

    del storage.cards[card_id]

    # Delete this card's discussion too.
    comment_ids = [
        comment_id
        for comment_id, comment in storage.comments.items()
        if comment["card_id"] == card_id
    ]
    for comment_id in comment_ids:
        del storage.comments[comment_id]

    # Clear cached operations referring to the deleted card.
    from app.projects import purge_proposals
    purge_proposals({card_id}, set(), None)


@router.patch("/{card_id}/dependencies")
@storage.synchronized
def update_dependencies(card_id: int, payload: DependenciesUpdate, user=Depends(require_user)):
    """Set the prerequisite list for one card.

    Dependencies are normally created by a PRD breakdown, but the board's
    dependency map lets a teammate add or remove one directly. Every write is
    validated as a whole: unknown cards, self-links, repeats and cycles are
    refused before the record changes, so the funnel can never be deadlocked by
    a bad edge.
    """
    card = _scoped_card(card_id, user)
    from app.team_boards import record_board_id
    with storage.transaction() as db:
        card_board = record_board_id(db, card)

    ids = list(dict.fromkeys(payload.depends_on))
    if len(ids) != len(payload.depends_on):
        raise HTTPException(status_code=422, detail="A prerequisite cannot be listed twice.")
    if card_id in ids:
        raise HTTPException(status_code=422, detail="A card cannot depend on itself.")
    for dependency_id in ids:
        dependency = storage.cards.get(dependency_id)
        # Cross-board prerequisites are refused as 404: a guessed id on another
        # team's board must not confirm that it exists or let the boards link.
        if dependency is None:
            raise HTTPException(status_code=404, detail=f"Prerequisite #{dependency_id} does not exist.")
        with storage.transaction() as db:
            dependency_board = record_board_id(db, dependency)
        if dependency_board != card_board:
            raise HTTPException(status_code=404, detail=f"Prerequisite #{dependency_id} does not exist.")

    def reaches(start: int, target: int, seen: set[int]) -> bool:
        if start == target:
            return True
        if start in seen:
            return False
        seen.add(start)
        return any(
            reaches(nxt, target, seen)
            for nxt in storage.cards.get(start, {}).get("depends_on", [])
        )

    for dependency_id in ids:
        if reaches(dependency_id, card_id, set()):
            raise HTTPException(
                status_code=409,
                detail=f"Adding #{dependency_id} would create a dependency cycle.",
            )

    card["depends_on"] = ids
    return card


@router.post(
    "/{card_id}/comments",
    status_code=status.HTTP_201_CREATED,
    response_model=CommentRead,
)
@storage.synchronized
def add_comment(card_id: int, payload: CommentCreate, user=Depends(require_user)):
    _scoped_card(card_id, user)

    comment_id = next(storage.comment_ids)

    comment = {
        **payload.model_dump(),
        "id": comment_id,
        "card_id": card_id,
        "author": team.people[user["person_id"]]["name"],
        "author_id": user["person_id"],
        "user_id": user["id"],
        # P2: comments inherit their card's board - one fact, one place.
        "board_id": storage.cards[card_id].get("board_id"),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    storage.comments[comment_id] = comment
    from app.activities import record
    record(storage.cards[card_id], "commented", user["id"], user["name"],
                           "commented: " + payload.text.strip()[:90])
    return comment


@router.get(
    "/{card_id}/comments",
    response_model=list[CommentRead],
)
@storage.synchronized
def list_comments(card_id: int, user=Depends(require_user)):
    _scoped_card(card_id, user)

    return [
        comment
        for comment in storage.comments.values()
        if comment["card_id"] == card_id
    ]

@router.patch("/{card_id}/stage")
@storage.synchronized
def change_card_stage(card_id: int, payload: CardStageUpdate, user=Depends(require_user)):
    card = _scoped_card(card_id, user)

    requested_stage = payload.stage.value
    # N-2: a human moves work into Validation and Done after review. An agent
    # account (the runner's token) may build and hand off, but never pass its own
    # work — no matter which stage it starts from.
    if user.get("is_agent") and requested_stage in ("Validation", "Done"):
        security_event("card.stage_refused", "agent tried to validate its own work",
                       user_id=user.get("id"), card_id=card_id, stage=requested_stage)
        raise HTTPException(status_code=403,
                            detail="Agent accounts cannot move a card into Validation or Done. A human must review it.")
    refusal = transition_error(card, requested_stage, stage_of=_stage_of)
    if refusal is not None:
        raise HTTPException(status_code=refusal[0], detail=refusal[1])

    from app.activities import record, actor_of
    previous_stage = card["stage"]
    card["stage"] = requested_stage
    who_id, who = actor_of(user)
    record(card, "moved", who_id, who, f"{previous_stage} → {requested_stage}")
    return card


@router.patch("/{card_id}/user-state")
@storage.synchronized
def set_card_user_state(card_id: int, payload: CardUserStateInput,
                        user=Depends(require_user)):
    """Personal triage for one card: priority and the single focus pin per
    (user, board). Self-only by construction (the user id comes from the
    session) and 404 for a card on a board the caller cannot see. This state is
    private: it is never merged into the card payload other people read."""
    fields = payload.model_fields_set
    if not fields:
        raise HTTPException(status_code=422, detail="Send a priority, a focus value, or both.")
    if "focus" in fields and payload.focus is None:
        raise HTTPException(status_code=422, detail="Focus must be true or false.")

    card = _scoped_card(card_id, user)
    from app.team_boards import record_board_id
    now = time.time()
    with storage.transaction() as db:
        board_id = record_board_id(db, card)
        row = db.execute(
            "SELECT priority, focus FROM card_user_state WHERE user_id=? AND card_id=?",
            (user["id"], card_id)).fetchone()
        priority = row["priority"] if row else None
        focus = bool(row["focus"]) if row else False
        if "priority" in fields:
            priority = payload.priority
        if "focus" in fields:
            focus = bool(payload.focus)
            if focus:
                # One focus pin per (user, board): pinning another card moves it.
                db.execute(
                    "UPDATE card_user_state SET focus=0, updated_at=? "
                    "WHERE user_id=? AND board_id=? AND focus=1 AND card_id<>?",
                    (now, user["id"], board_id, card_id))
        if row:
            db.execute(
                "UPDATE card_user_state SET board_id=?, priority=?, focus=?, updated_at=? "
                "WHERE user_id=? AND card_id=?",
                (board_id, priority, int(focus), now, user["id"], card_id))
        else:
            db.execute(
                "INSERT INTO card_user_state(board_id, priority, focus, updated_at, user_id, card_id) "
                "VALUES (?,?,?,?,?,?)",
                (board_id, priority, int(focus), now, user["id"], card_id))
        return {"card_id": card_id, "board_id": board_id, "priority": priority,
                "focus": focus, "updated_at": now}