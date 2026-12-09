import json
import re
import time

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field

from app import storage
from app.auth import require_user, require_admin
from app.schemas import PersonName, SafeText, ShortText


router = APIRouter(prefix="/api/v1", tags=["People"], dependencies=[Depends(require_user)])
people = storage.people


class PersonInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: PersonName
    skills: list[ShortText] = Field(default_factory=list, max_length=30)
    responsibility: SafeText = Field(default="", max_length=2000)
    # Profile fields (decided 1 Dec 2026): short title, one contact string
    # teammates may see, a free-text status and an away switch. All optional.
    job_title: SafeText = Field(default="", max_length=60)
    contact: SafeText = Field(default="", max_length=120)
    status: SafeText = Field(default="", max_length=140)
    away: bool = False
    # Generated-avatar policy: the person picks one of the eight palette
    # colors from design.md (empty = default accent ground). No image uploads.
    avatar_color: str = Field(default="", pattern="^(indigo|blue|teal|green|amber|orange|pink|purple)?$")


class ScopedSkills(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skills: list[str] = Field(default_factory=list)
    responsibility: str = ""


class PersonRead(PersonInput):
    # Read model: stored rows are returned as-is. Input caps (per-skill length,
    # name folding) must never make an old record unserialisable.
    name: str
    skills: list[str] = Field(default_factory=list)
    responsibility: str = ""
    id: int
    has_login: bool = False
    username: str = ""
    workspace_role: str = "member"
    account_status: str = "profile"
    user_id: int | None = None
    # Scoped overrides keyed "project:<id>" / "board:<id>". The global profile
    # stays on this record; these maps let the UI show which scope carries a
    # custom skill list without a second request per person.
    scoped_skills: dict[str, ScopedSkills] = Field(default_factory=dict)
    # Top completed work types/projects (labels + counts only). No timestamps,
    # cycle times or late rates ever leave the server in this payload.
    most_handled: list[dict] = Field(default_factory=list)


STOPWORDS = {
    "the", "and", "for", "with", "from", "this", "that", "into", "onto", "over",
    "add", "fix", "make", "build", "update", "create", "remove", "card", "cards",
    "page", "view", "flow", "work", "task", "feature", "support",
}


def most_handled(person_id, cards=None, limit=3):
    """Completed-work track record. Explicit work_type tags win; untagged Done
    cards fall back to the project name, then to the longest meaningful title
    word. Returns labels + counts only, never dates or duration."""
    source = list(storage.cards.values()) if cards is None else cards
    counts = {}
    for card in source:
        if card.get("stage") != "Done":
            continue
        assignee = card.get("assignee") or {}
        if str(assignee.get("identifier")) != str(person_id):
            continue
        label = (card.get("work_type") or "").strip()
        if not label:
            project = storage.projects.get(card.get("project_id"))
            label = (project or {}).get("name", "")
        if not label:
            words = [w for w in re.findall(r"[A-Za-z\u0600-\u06FF][\w\u0600-\u06FF-]{2,}",
                                           card.get("title", ""))
                     if w.casefold() not in STOPWORDS]
            label = max(words, key=len) if words else ""
        if not label:
            continue
        key = label.casefold()
        entry = counts.setdefault(key, {"label": label, "count": 0})
        entry["count"] += 1
    ordered = sorted(counts.values(), key=lambda item: (-item["count"], item["label"].casefold()))
    return ordered[:limit]


def person_view(db, person, scoped=None):
    """A person plus the account facts the directory needs. Handles are
    workspace-visible (they are already printed on comments); account status
    distinguishes an active login from a pending invitation and a profile-only
    legacy record."""
    row = db.execute("SELECT id, username, is_admin FROM users WHERE person_id=?",
                     (person["id"],)).fetchone()
    invited = db.execute(
        "SELECT 1 FROM invitations WHERE person_id=? AND used=0 AND expires>?",
        (person["id"], time.time())).fetchone() is not None
    return {**person, "has_login": row is not None,
            "user_id": row["id"] if row else None,
            "username": row["username"] if row else "",
            "workspace_role": "owner" if row and row["is_admin"] else "member",
            "account_status": "active" if row else ("invited" if invited else "profile"),
            "scoped_skills": scoped or {},
            "most_handled": most_handled(person["id"])}


class AssignmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Required key; explicit null means unassign.
    person_id: int | None = Field(ge=1, strict=True)


@router.get("/people", response_model=list[PersonRead])
@storage.synchronized
def list_people():
    with storage.connection() as db:
        scoped = {}
        for row in db.execute("SELECT user_id, scope, scope_id, skills, responsibility FROM member_profiles"):
            scoped.setdefault(row["user_id"], {})[f'{row["scope"]}:{row["scope_id"]}'] = {
                "skills": json.loads(row["skills"]), "responsibility": row["responsibility"]}
        result = []
        for person in people.values():
            row = db.execute("SELECT id FROM users WHERE person_id=?", (person["id"],)).fetchone()
            result.append(person_view(db, person, scoped.get(row["id"]) if row else None))
        return result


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
    with storage.connection() as db:
        return person_view(db, person)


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
        return person_view(db, person)


def _accessible_card_ids(db, user):
    """Cards on boards the caller may see; comments and per-person summaries are
    filtered to these so another board's content cannot leak through a profile."""
    from app.team_boards import accessible_board_ids, record_board_id
    allowed = accessible_board_ids(db, user)
    return {cid for cid, card in storage.cards.items() if record_board_id(db, card) in allowed}


@router.get("/people/{person_id}/summary")
@storage.synchronized
def person_summary(person_id: int, user=Depends(require_user)):
    """Privacy-safe work summary for one person: completed work labels plus
    open/done card counts. Deliberately excludes completion timestamps, cycle
    times and late rates so member accounts never see performance telemetry."""
    if person_id not in people:
        raise HTTPException(404, "Person not found")
    with storage.transaction() as db:
        visible = _accessible_card_ids(db, user)
    open_cards = done_cards = 0
    for card_id, card in storage.cards.items():
        if card_id not in visible:
            continue
        assignee = card.get("assignee") or {}
        if str(assignee.get("identifier")) != str(person_id):
            continue
        if card.get("stage") == "Done":
            done_cards += 1
        else:
            open_cards += 1
    return {"person_id": person_id, "most_handled": most_handled(person_id),
            "open_cards": open_cards, "done_cards": done_cards}


@router.get("/people/{person_id}/comments")
@storage.synchronized
def person_comments(person_id: int, limit: int = Query(default=20, ge=1, le=50), user=Depends(require_user)):
    """Recent comments written by this person, newest first — the activity
    feed for profile pages. Restricted to boards the caller belongs to;
    text is truncated to 200 chars because the full thread always lives on the
    card. Orphans (comment on a since-deleted card) are skipped."""
    if person_id not in people:
        raise HTTPException(404, "Person not found")
    with storage.transaction() as db:
        visible = _accessible_card_ids(db, user)
    items = []
    for comment in storage.comments.values():
        if comment.get("author_id") != person_id:
            continue
        if comment["card_id"] not in visible:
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
    from app.cards import _scoped_card
    from app.domain.errors import Forbidden
    from app.services.card_access import require_card_privilege
    card = _scoped_card(card_id, user)
    # Reassignment is destructive (it takes work from someone): creator,
    # board leader or workspace owner only. Comments and stage moves stay
    # board-wide.
    try:
        require_card_privilege(card, user, "reassign")
    except Forbidden as error:
        raise HTTPException(status_code=error.status, detail=error.message) from None

    from app.activities import record, actor_of
    if payload.person_id is None:
        card["assignee"] = None
        who_id, who = actor_of(user)
        record(card, "unassigned", who_id, who, "unassigned")
    else:
        if payload.person_id not in people:
            raise HTTPException(status_code=404, detail="Person not found")
        from app.team_boards import accessible_board_ids, record_board_id
        with storage.transaction() as db:
            card_board = record_board_id(db, card)
            target = db.execute("SELECT id, is_admin, is_agent FROM users WHERE person_id=?",
                                (payload.person_id,)).fetchone()
            if target is None:
                # A profile-only legacy record has no board of its own; only the
                # workspace owner may assign one. Account-backed people must be
                # members of the card's board (404, never 403).
                if not user["is_admin"]:
                    raise HTTPException(status_code=404, detail="Person not found")
            elif not target["is_admin"] and card_board not in accessible_board_ids(
                    db, {"id": target["id"], "is_admin": False}):
                raise HTTPException(status_code=404, detail="Person not found")
        # N-4: an agent account is assigned as an agent, so the poll worker can
        # find its own cards. Humans (and profile-only rows) keep kind "human".
        card["assignee"] = {
            "kind": "agent" if target is not None and target["is_agent"] else "human",
            "identifier": str(payload.person_id),
        }
        who_id, who = actor_of(user)
        record(card, "assigned", who_id, who,
               f"assigned to {people[payload.person_id]['name']}")

    return card
