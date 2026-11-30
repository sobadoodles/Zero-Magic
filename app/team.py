from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field

from app import storage
from app.auth import require_user, require_admin
from app.schemas import NonBlankText


router = APIRouter(prefix="/api/v1", tags=["People"], dependencies=[Depends(require_user)])
people = storage.people


class PersonInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankText = Field(max_length=100)
    skills: list[NonBlankText] = Field(default_factory=list, max_length=30)
    responsibility: str = Field(default="", max_length=2000)
    # Profile fields (decided 1 Dec 2026): short title, one contact string
    # teammates may see, a free-text status and an away switch. All optional.
    job_title: str = Field(default="", max_length=60)
    contact: str = Field(default="", max_length=120)
    status: str = Field(default="", max_length=140)
    away: bool = False
    # Generated-avatar policy: the person picks one of the eight palette
    # colors from design.md (empty = default accent ground). No image uploads.
    avatar_color: str = Field(default="", pattern="^(indigo|blue|teal|green|amber|orange|pink|purple)?$")


class PersonRead(PersonInput):
    id: int
    has_login: bool = False


class AssignmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Required key; explicit null means unassign.
    person_id: int | None = Field(ge=1, strict=True)


@router.get("/people", response_model=list[PersonRead])
@storage.synchronized
def list_people():
    with storage.connection() as db:
        linked = {row[0] for row in db.execute("SELECT person_id FROM users")}
    return [{**person, "has_login": person["id"] in linked} for person in people.values()]


@router.post(
    "/people",
    status_code=status.HTTP_201_CREATED,
    response_model=PersonRead,
)
@storage.synchronized
def add_person(payload: PersonInput, user=Depends(require_admin)):
    person_id = next(storage.person_ids)
    person = {"id": person_id, **payload.model_dump()}
    people[person_id] = person
    return person


@router.put("/people/{person_id}", response_model=PersonRead)
@storage.synchronized
def update_person(person_id: int, payload: PersonInput, user=Depends(require_user)):
    if not user["is_admin"] and user["person_id"] != person_id:
        raise HTTPException(403, "Only the owner or this person can edit this profile.")
    if person_id not in people:
        raise HTTPException(status_code=404, detail="Person not found")
    person = {"id": person_id, **payload.model_dump()}
    people[person_id] = person
    with storage.connection() as db:
        has_login = db.execute("SELECT 1 FROM users WHERE person_id=?", (person_id,)).fetchone() is not None
    return {**person, "has_login": has_login}


@router.get("/people/{person_id}/comments")
@storage.synchronized
def person_comments(person_id: int, limit: int = Query(default=20, ge=1, le=50)):
    """Recent comments written by this person, newest first — the activity
    feed for profile pages. Workspace-visible like the cards themselves
    (this board has no per-card privacy); text is truncated to 200 chars
    because the full thread always lives on the card. Orphans (comment on a
    since-deleted card) are skipped."""
    if person_id not in people:
        raise HTTPException(404, "Person not found")
    items = []
    for comment in storage.comments.values():
        if comment.get("author_id") != person_id:
            continue
        card = storage.cards.get(comment["card_id"])
        if card is None:
            continue
        items.append({"id": comment["id"], "card_id": comment["card_id"],
                      "card_title": card["title"],
                      "text": comment["text"][:200], "created_at": comment["created_at"]})
    items.sort(key=lambda item: item["created_at"], reverse=True)
    return {"person_id": person_id, "comments": items[:limit]}


@router.patch("/cards/{card_id}/assignee")
@storage.synchronized
def assign_person(card_id: int, payload: AssignmentInput, user=Depends(require_user)):
    card = storage.cards.get(card_id)
    if card is None:
        raise HTTPException(status_code=404, detail="Card not found")

    from app.activities import record, actor_of
    if payload.person_id is None:
        card["assignee"] = None
        who_id, who = actor_of(user)
        record(card, "unassigned", who_id, who, "unassigned")
    else:
        if payload.person_id not in people:
            raise HTTPException(status_code=404, detail="Person not found")
        card["assignee"] = {
            "kind": "human",
            "identifier": str(payload.person_id),
        }
        who_id, who = actor_of(user)
        record(card, "assigned", who_id, who,
               f"assigned to {people[payload.person_id]['name']}")

    return card
