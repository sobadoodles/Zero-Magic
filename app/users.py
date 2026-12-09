"""Account lookup for adding teammates by @username.

The old People form asked the owner to invent a name, skills and a
responsibility before an account existed. The workspace now starts from a real
registered account instead: search by @username, full name or a skill, then add
that account to a team board (or invite people who have not signed up yet with
the board's join code).

Search is deliberately narrow: the workspace owner can search globally; a
board owner or leader may search only in the context of their own board.
Members and strangers get 403 rather than a roster dump.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app import storage
from app.auth import require_user

router = APIRouter(prefix="/api/v1/users", tags=["Users"],
                   dependencies=[Depends(require_user)])


class SearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: int
    username: str
    person_id: int
    name: str
    avatar_color: str = ""
    skills: list[str] = Field(default_factory=list)
    responsibility: str = ""
    in_board: bool = False
    board_role: str | None = None
    board_status: str | None = None
    is_self: bool = False
    is_owner: bool = False


def _can_search(db, user, board_id):
    if user["is_admin"]:
        return True
    if board_id is None:
        return False
    row = db.execute(
        "SELECT b.owner_user_id, m.role, m.status FROM team_boards b "
        "JOIN board_members m ON m.board_id=b.id WHERE b.id=? AND m.user_id=?",
        (board_id, user["id"])).fetchone()
    if row is None:
        raise HTTPException(404, "Team board not found.")
    if row["status"] != "active":
        raise HTTPException(403, "Your request is waiting for the board owner's approval.")
    return row["owner_user_id"] == user["id"] or row["role"] in ("owner", "leader")


@router.get("/search")
def search_users(q: str = Query(default="", max_length=80),
                 board_id: int | None = Query(default=None, ge=1),
                 limit: int = Query(default=12, ge=1, le=50),
                 user=Depends(require_user)):
    needle = q.strip().lower()
    # People type handles with the "@" the UI prints; the column stores it bare.
    if needle.startswith("@"):
        needle = needle[1:]
    with storage.transaction() as db:
        if not _can_search(db, user, board_id):
            raise HTTPException(403, "Only the workspace owner or a board owner/leader can look up accounts.")
        members = {}
        if board_id is not None:
            members = {row["user_id"]: row for row in db.execute(
                "SELECT user_id, role, status FROM board_members WHERE board_id=?", (board_id,))}
        rows = db.execute("SELECT id, username, person_id, is_admin FROM users ORDER BY username").fetchall()
        results = []
        for row in rows:
            person = storage.people.get(row["person_id"], {})
            name = person.get("name", row["username"])
            skills = list(person.get("skills", []))
            haystack = " ".join([row["username"], name, *skills]).lower()
            if needle and needle not in haystack:
                continue
            membership = members.get(row["id"])
            results.append(SearchResult(
                user_id=row["id"], username=row["username"], person_id=row["person_id"],
                name=name, avatar_color=person.get("avatar_color", ""),
                skills=skills, responsibility=person.get("responsibility", ""),
                in_board=membership is not None,
                board_role=membership["role"] if membership else None,
                board_status=membership["status"] if membership else None,
                is_self=row["id"] == user["id"],
                is_owner=bool(row["is_admin"])).model_dump())
            if len(results) >= limit:
                break
        return {"query": q, "board_id": board_id, "users": results}
