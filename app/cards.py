from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from app.auth import require_user

from app import storage, team
from datetime import datetime, timezone

from app.schemas import (
    CardCreate,
    CardStageUpdate,
    CardUpdate,
    CommentCreate,
    CommentRead,
)

router = APIRouter(prefix="/api/v1/cards", tags=["Cards"], dependencies=[Depends(require_user)])


class DependenciesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    depends_on: list[int] = Field(default_factory=list, max_length=30)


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

@router.post("", status_code=status.HTTP_201_CREATED)
@storage.synchronized
def create_card(payload: CardCreate, user=Depends(require_user)):
    from app.projects import validate_project
    from app.team_boards import board_for_write
    validate_project(payload.project_id)
    card_id = next(storage.card_ids)

    card = {
        **payload.model_dump(),
        "id": card_id,
        "stage": "Spec",
        "assignee": None,
        "depends_on": [],
        # P2 scoping: every record belongs to the writer's board.
        "board_id": board_for_write(user),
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
        validate_project(updates["project_id"])
    # work_type is optional and clearable; store a plain string, never null.
    if "work_type" in updates:
        updates["work_type"] = (updates["work_type"] or "").strip()
    card.update(updates)

    return card


@router.delete("/{card_id}", status_code=status.HTTP_204_NO_CONTENT)
@storage.synchronized
def delete_card(card_id: int, user=Depends(require_user)):
    _scoped_card(card_id, user)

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

    ids = list(dict.fromkeys(payload.depends_on))
    if len(ids) != len(payload.depends_on):
        raise HTTPException(status_code=422, detail="A prerequisite cannot be listed twice.")
    if card_id in ids:
        raise HTTPException(status_code=422, detail="A card cannot depend on itself.")
    for dependency_id in ids:
        if dependency_id not in storage.cards:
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
    refusal = transition_error(card, requested_stage, stage_of=_stage_of)
    if refusal is not None:
        raise HTTPException(status_code=refusal[0], detail=refusal[1])

    from app.activities import record, actor_of
    previous_stage = card["stage"]
    card["stage"] = requested_stage
    who_id, who = actor_of(user)
    record(card, "moved", who_id, who, f"{previous_stage} → {requested_stage}")
    return card