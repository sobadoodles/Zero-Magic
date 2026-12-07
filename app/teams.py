"""Reusable Teams, the automatic workplace directory and board invitations.

A Team is a named squad of directory accounts (Backend, Design, QA). Inviting a
Team to a board copies the people checked at invite time — it is a snapshot,
never a live sync. The directory is derived from board membership, so anyone
who joins a board by code or accepts an invite appears automatically; there is
no separate friend-request workflow.

Acceptance is personal: an invited account sees the invitation in the
notification bell and accepts or declines it. Accepting inserts an active
board_members row immediately. Join codes are a shortcut that adds the
signed-in account directly.
"""
import time

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from app import storage
from app.auth import require_user
from app.schemas import NonBlankText
from app.team import most_handled, person_view

router = APIRouter(prefix="/api/v1", tags=["Teams"], dependencies=[Depends(require_user)])

MAX_TEAMS_PER_OWNER = 30
MAX_TEAM_MEMBERS = 100


class TeamInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: NonBlankText = Field(max_length=60)
    description: str = Field(default="", max_length=300)
    member_user_ids: list[int] = Field(default_factory=list, max_length=MAX_TEAM_MEMBERS)


class TeamEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: NonBlankText | None = Field(default=None, max_length=60)
    description: str | None = Field(default=None, max_length=300)
    member_user_ids: list[int] | None = Field(default=None, max_length=MAX_TEAM_MEMBERS)


def _directory_rows(db):
    """Accounts with at least one active board membership, in username order.
    This is the whole directory: board membership is the only admission rule."""
    return db.execute(
        "SELECT DISTINCT u.id, u.username, u.person_id, u.is_admin FROM users u "
        "JOIN board_members m ON m.user_id=u.id AND m.status='active' "
        "ORDER BY u.username").fetchall()


def _user_in_directory(db, user_id):
    return db.execute(
        "SELECT 1 FROM users u JOIN board_members m ON m.user_id=u.id AND m.status='active' "
        "WHERE u.id=? LIMIT 1", (user_id,)).fetchone() is not None


def _member_view(db, row):
    person = storage.people.get(row["person_id"], {})
    return {
        "user_id": row["id"],
        "person_id": row["person_id"],
        "username": row["username"],
        "name": person.get("name", row["username"]),
        "avatar_color": person.get("avatar_color", ""),
        "skills": list(person.get("skills", [])),
        "most_handled": most_handled(row["person_id"]),
        "is_owner": bool(row["is_admin"]),
    }


def team_view(db, team_row, members):
    return {
        "id": team_row["id"],
        "name": team_row["name"],
        "description": team_row["description"],
        "owner_user_id": team_row["owner_user_id"],
        "member_count": len(members),
        "members": members,
    }


def _members_for(db, team_id):
    rows = db.execute(
        "SELECT u.id, u.username, u.person_id, u.is_admin FROM team_members t "
        "JOIN users u ON u.id=t.user_id WHERE t.team_id=? "
        "ORDER BY CASE WHEN u.is_admin THEN 0 ELSE 1 END, u.username", (team_id,)).fetchall()
    return [_member_view(db, row) for row in rows]


def _load_team(db, team_id):
    row = db.execute("SELECT * FROM teams WHERE id=?", (team_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Team not found.")
    return row


def _validate_members(db, user_ids):
    """Reject ids that are not active directory accounts before any write."""
    unique = []
    for user_id in user_ids:
        if user_id not in unique:
            unique.append(user_id)
    for user_id in unique:
        if not _user_in_directory(db, user_id):
            raise HTTPException(422, "Every team member must be a registered teammate on a board.")
    return unique


@router.get("/directory")
def directory():
    """The workplace directory: everyone who is active on at least one board.
    Account-bound, not a public listing; skills and most-handled labels only."""
    with storage.lock, storage.connection() as db:
        people = []
        for row in _directory_rows(db):
            person = storage.people.get(row["person_id"])
            if person is None:
                continue
            view = person_view(db, person)
            view["user_id"] = row["id"]
            people.append(view)
        return {"people": people, "count": len(people)}


@router.get("/teams")
def list_teams():
    with storage.lock, storage.connection() as db:
        rows = db.execute("SELECT * FROM teams ORDER BY name COLLATE NOCASE, id").fetchall()
        return {"teams": [team_view(db, row, _members_for(db, row["id"])) for row in rows]}


@router.post("/teams", status_code=status.HTTP_201_CREATED)
def create_team(payload: TeamInput, user=Depends(require_user)):
    with storage.transaction() as db:
        owned = db.execute("SELECT count(*) FROM teams WHERE owner_user_id=?",
                           (user["id"],)).fetchone()[0]
        if owned >= MAX_TEAMS_PER_OWNER:
            raise HTTPException(409, f"Each account can own at most {MAX_TEAMS_PER_OWNER} teams.")
        member_ids = _validate_members(db, payload.member_user_ids)
        team_id = db.execute(
            "INSERT INTO teams(name, description, owner_user_id, created_at) VALUES (?,?,?,?)",
            (payload.name.strip(), payload.description.strip(), user["id"], time.time())).lastrowid
        for user_id in member_ids:
            db.execute("INSERT OR IGNORE INTO team_members(team_id, user_id) VALUES (?,?)",
                       (team_id, user_id))
        return team_view(db, _load_team(db, team_id), _members_for(db, team_id))


@router.patch("/teams/{team_id}")
def edit_team(team_id: int, payload: TeamEdit, user=Depends(require_user)):
    if payload.name is None and payload.description is None and payload.member_user_ids is None:
        raise HTTPException(422, "Send a name, a description, or a member list.")
    with storage.transaction() as db:
        team = _load_team(db, team_id)
        if team["owner_user_id"] != user["id"] and not user["is_admin"]:
            raise HTTPException(403, "Only the team owner can edit this team.")
        if payload.name is not None:
            db.execute("UPDATE teams SET name=? WHERE id=?", (payload.name.strip(), team_id))
        if payload.description is not None:
            db.execute("UPDATE teams SET description=? WHERE id=?", (payload.description.strip(), team_id))
        if payload.member_user_ids is not None:
            member_ids = _validate_members(db, payload.member_user_ids)
            db.execute("DELETE FROM team_members WHERE team_id=?", (team_id,))
            for user_id in member_ids:
                db.execute("INSERT OR IGNORE INTO team_members(team_id, user_id) VALUES (?,?)",
                           (team_id, user_id))
        return team_view(db, _load_team(db, team_id), _members_for(db, team_id))


@router.delete("/teams/{team_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_team(team_id: int, user=Depends(require_user)):
    with storage.transaction() as db:
        team = _load_team(db, team_id)
        if team["owner_user_id"] != user["id"] and not user["is_admin"]:
            raise HTTPException(403, "Only the team owner can delete this team.")
        db.execute("DELETE FROM team_members WHERE team_id=?", (team_id,))
        db.execute("DELETE FROM teams WHERE id=?", (team_id,))


@router.get("/invites")
def list_invites(user=Depends(require_user)):
    """Pending board invitations for this account. Shown in the notification
    bell with Accept / Decline."""
    with storage.lock, storage.connection() as db:
        rows = db.execute(
            "SELECT i.id, i.board_id, i.created_at, b.name AS board_name, "
            "u.username AS inviter_username, u.person_id AS inviter_person_id, t.name AS team_name "
            "FROM board_invites i JOIN team_boards b ON b.id=i.board_id "
            "JOIN users u ON u.id=i.invited_by LEFT JOIN teams t ON t.id=i.team_id "
            "WHERE i.invited_user_id=? AND i.status='pending' ORDER BY i.created_at DESC",
            (user["id"],)).fetchall()
        invites = []
        for row in rows:
            inviter = storage.people.get(row["inviter_person_id"], {})
            invites.append({
                "id": row["id"], "board_id": row["board_id"], "board_name": row["board_name"],
                "inviter_name": inviter.get("name", row["inviter_username"]),
                "inviter_username": row["inviter_username"],
                "team_name": row["team_name"] or "",
                "created_at": row["created_at"],
            })
        return {"invites": invites, "count": len(invites)}


def _decide_invite(invite_id, user, accept):
    with storage.transaction() as db:
        row = db.execute(
            "SELECT i.*, b.name AS board_name FROM board_invites i "
            "JOIN team_boards b ON b.id=i.board_id WHERE i.id=?", (invite_id,)).fetchone()
        if row is None or row["invited_user_id"] != user["id"]:
            raise HTTPException(404, "Invitation not found.")
        if row["status"] != "pending":
            raise HTTPException(409, "This invitation was already answered.")
        now = time.time()
        if not accept:
            db.execute("UPDATE board_invites SET status='declined', decided_at=? WHERE id=?",
                       (now, invite_id))
            return {"status": "declined", "board_id": row["board_id"]}
        existing = db.execute("SELECT status FROM board_members WHERE board_id=? AND user_id=?",
                              (row["board_id"], user["id"])).fetchone()
        if existing is None:
            db.execute("INSERT INTO board_members VALUES (?,?,?,?,?,?)",
                       (row["board_id"], user["id"], "member", "active", now, now))
        elif existing["status"] != "active":
            db.execute("UPDATE board_members SET status='active', decided_at=? "
                       "WHERE board_id=? AND user_id=?", (now, row["board_id"], user["id"]))
        db.execute("UPDATE board_invites SET status='accepted', decided_at=? WHERE id=?",
                   (now, invite_id))
        db.execute("INSERT INTO audit_log(at, actor_user_id, action, board_id, subject) "
                   "VALUES (?,?,?,?,?)", (now, user["id"], "board.invite_accept",
                                          row["board_id"], user["id"]))
        return {"status": "accepted", "board_id": row["board_id"], "board_name": row["board_name"]}


@router.post("/invites/{invite_id}/accept")
def accept_invite(invite_id: int, user=Depends(require_user)):
    return _decide_invite(invite_id, user, accept=True)


@router.post("/invites/{invite_id}/decline")
def decline_invite(invite_id: int, user=Depends(require_user)):
    return _decide_invite(invite_id, user, accept=False)


def invite_rows(db, board_id):
    """Pending invites for one board, used by the invite drawer's summary."""
    return db.execute(
        "SELECT i.id, i.invited_user_id, i.status, u.username, u.person_id FROM board_invites i "
        "JOIN users u ON u.id=i.invited_user_id WHERE i.board_id=? AND i.status='pending'",
        (board_id,)).fetchall()
