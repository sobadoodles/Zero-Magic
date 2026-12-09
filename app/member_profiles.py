"""Scoped skill overrides for team boards and projects.

One fact, one place: the global profile lives on the `people` record
(`skills` / `responsibility`). A row in `member_profiles` *replaces* those two
fields for exactly one board or one project and never copies itself back into
the global profile. Resetting an override is therefore a DELETE, not a restore
from a stale copy.

Who may write an override:
  * the person themselves (their own scoped description),
  * the workspace owner (is_admin),
  * the board owner for a board override,
  * the project creator for a project override.

Planning precedence (used by the AI assistant): when a plan is scoped to a
project or a team board, the scoped override is serialized instead of the
global skills, and `skills_source` says which one was used.
"""
import json
import time
from copy import deepcopy
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app import storage
from app.auth import require_user
from app.schemas import SafeText, ShortText

router = APIRouter(prefix="/api/v1", tags=["Member profiles"],
                   dependencies=[Depends(require_user)])

BOARD = "board"
PROJECT = "project"


class MemberSkillsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skills: list[ShortText] = Field(default_factory=list, max_length=30)
    responsibility: SafeText = Field(default="", max_length=2000)


def _scope_id(value):
    return str(value)


def _target_person(db, user_id):
    row = db.execute("SELECT id, username, person_id FROM users WHERE id=?", (user_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Account not found.")
    return row


def _board_row(db, board_id, user):
    row = db.execute(
        "SELECT b.id, b.owner_user_id, m.role, m.status FROM team_boards b "
        "JOIN board_members m ON m.board_id=b.id WHERE b.id=? AND m.user_id=?",
        (board_id, user["id"])).fetchone()
    if row is None:
        raise HTTPException(404, "Team board not found.")
    if row["status"] != "active":
        raise HTTPException(403, "Your request is waiting for the board owner's approval.")
    return row


def _project_row(project_id):
    project = storage.projects.get(_scope_id(project_id))
    if project is None:
        raise HTTPException(404, "Project not found.")
    return project


def _require_board_editor(board, target_user_id, user):
    if target_user_id == user["id"] or user["is_admin"] or board["owner_user_id"] == user["id"]:
        return
    raise HTTPException(403, "Only the board owner or workspace owner can customize this skill set.")


def _require_project_editor(project, target_user_id, user):
    if target_user_id == user["id"] or user["is_admin"] or project.get("owner_id") == user["id"]:
        return
    raise HTTPException(403, "Only the project creator or workspace owner can customize this skill set.")


def record_for(db, scope, scope_id, user_id):
    row = db.execute(
        "SELECT * FROM member_profiles WHERE scope=? AND scope_id=? AND user_id=?",
        (scope, _scope_id(scope_id), user_id)).fetchone()
    if row is None:
        return None
    return {"scope": row["scope"], "scope_id": row["scope_id"], "user_id": row["user_id"],
            "skills": json.loads(row["skills"]), "responsibility": row["responsibility"],
            "updated_by": row["updated_by"], "updated_at": row["updated_at"]}


def overrides_for_scope(db, scope, scope_id):
    rows = db.execute(
        "SELECT * FROM member_profiles WHERE scope=? AND scope_id=?",
        (scope, _scope_id(scope_id))).fetchall()
    return {row["user_id"]: {"skills": json.loads(row["skills"]),
                             "responsibility": row["responsibility"],
                             "updated_by": row["updated_by"],
                             "updated_at": row["updated_at"]} for row in rows}


def upsert(db, scope, scope_id, user_id, payload, actor_id):
    now = time.time()
    db.execute(
        "INSERT INTO member_profiles(scope, scope_id, user_id, skills, responsibility, updated_by, updated_at) "
        "VALUES (?,?,?,?,?,?,?) ON CONFLICT(scope, scope_id, user_id) DO UPDATE SET "
        "skills=excluded.skills, responsibility=excluded.responsibility, "
        "updated_by=excluded.updated_by, updated_at=excluded.updated_at",
        (scope, _scope_id(scope_id), user_id, json.dumps(payload.skills, ensure_ascii=False),
         payload.responsibility, actor_id, now))
    return record_for(db, scope, scope_id, user_id)


def response(record, person):
    if record is None:
        return {"scope": None, "scope_id": None, "user_id": None, "overridden": False,
                "skills": list(person.get("skills", [])),
                "responsibility": person.get("responsibility", "")}
    return {**record, "overridden": True,
            "updated_at": datetime.fromtimestamp(record["updated_at"], timezone.utc).isoformat()}


def _audit(db, actor_id, action, scope, scope_id, target_user_id):
    # Board overrides ride the existing board audit trail. Project overrides are
    # still audited with board_id NULL so the actor/action is never lost.
    board_id = int(scope_id) if scope == BOARD else None
    db.execute("INSERT INTO audit_log(at, actor_user_id, action, board_id, subject) VALUES (?,?,?,?,?)",
               (time.time(), actor_id, action, board_id, str(target_user_id)))


@router.put("/team-boards/{board_id}/members/{user_id}/skills")
def set_board_skills(board_id: int, user_id: int, payload: MemberSkillsInput,
                     user=Depends(require_user)):
    with storage.transaction() as db:
        board = _board_row(db, board_id, user)
        _require_board_editor(board, user_id, user)
        target = _target_person(db, user_id)
        member = db.execute("SELECT status FROM board_members WHERE board_id=? AND user_id=?",
                            (board_id, user_id)).fetchone()
        if member is None or member["status"] != "active":
            raise HTTPException(404, "That account is not an active member of this board.")
        record = upsert(db, BOARD, board_id, user_id, payload, user["id"])
        _audit(db, user["id"], "board.member_skills", BOARD, board_id, user_id)
        person = storage.people.get(target["person_id"], {})
        return response(record, person)


@router.delete("/team-boards/{board_id}/members/{user_id}/skills")
def reset_board_skills(board_id: int, user_id: int, user=Depends(require_user)):
    with storage.transaction() as db:
        board = _board_row(db, board_id, user)
        _require_board_editor(board, user_id, user)
        target = _target_person(db, user_id)
        db.execute("DELETE FROM member_profiles WHERE scope=? AND scope_id=? AND user_id=?",
                   (BOARD, _scope_id(board_id), user_id))
        _audit(db, user["id"], "board.member_skills_reset", BOARD, board_id, user_id)
        person = storage.people.get(target["person_id"], {})
        return response(None, person)


@router.put("/projects/{project_id}/members/{user_id}/skills")
def set_project_skills(project_id: UUID, user_id: int, payload: MemberSkillsInput,
                       user=Depends(require_user)):
    with storage.transaction() as db:
        project = _project_row(project_id)
        _require_project_editor(project, user_id, user)
        target = _target_person(db, user_id)
        record = upsert(db, PROJECT, project["id"], user_id, payload, user["id"])
        _audit(db, user["id"], "project.member_skills", PROJECT, project["id"], user_id)
        person = storage.people.get(target["person_id"], {})
        return response(record, person)


@router.delete("/projects/{project_id}/members/{user_id}/skills")
def reset_project_skills(project_id: UUID, user_id: int, user=Depends(require_user)):
    with storage.transaction() as db:
        project = _project_row(project_id)
        _require_project_editor(project, user_id, user)
        target = _target_person(db, user_id)
        db.execute("DELETE FROM member_profiles WHERE scope=? AND scope_id=? AND user_id=?",
                   (PROJECT, project["id"], user_id))
        _audit(db, user["id"], "project.member_skills_reset", PROJECT, project["id"], user_id)
        person = storage.people.get(target["person_id"], {})
        return response(None, person)


# ---- Read helpers used by the board roster, the directory and the assistant --

def snapshot():
    """Deterministic override rows for proposal fingerprints."""
    with storage.lock, storage.connection() as db:
        rows = db.execute(
            "SELECT scope, scope_id, user_id, skills, responsibility, updated_by, updated_at "
            "FROM member_profiles ORDER BY scope, scope_id, user_id").fetchall()
    return [dict(row) for row in rows]


def scope_for_cards(project_id, cards):
    """The most specific common scope for a set of cards, or (None, None).
    A project wins over a board because it is the narrower description."""
    if project_id:
        return PROJECT, _scope_id(project_id)
    projects = {c.get("project_id") for c in cards if c.get("project_id")}
    if len(projects) == 1:
        project = storage.projects.get(next(iter(projects)))
        if project is not None:
            return PROJECT, project["id"]
    boards = {c.get("board_id") for c in cards if c.get("board_id") is not None}
    if len(boards) == 1:
        return BOARD, _scope_id(next(iter(boards)))
    return None, None


def scoped_people(people, scope, scope_id):
    """Deep-copy profiles, replacing skills/responsibility with the scoped
    override when one exists. Every item gets `skills_source` so the model (and
    any future UI) can explain which description it saw."""
    if scope not in (BOARD, PROJECT) or not scope_id:
        return [{**deepcopy(person), "skills_source": "global"} for person in people]
    with storage.lock, storage.connection() as db:
        rows = db.execute(
            "SELECT p.*, u.person_id FROM member_profiles p JOIN users u ON u.id=p.user_id "
            "WHERE p.scope=? AND p.scope_id=?", (scope, _scope_id(scope_id))).fetchall()
    by_person = {row["person_id"]: row for row in rows}
    result = []
    for person in people:
        item = deepcopy(person)
        row = by_person.get(person["id"])
        if row is not None:
            item["skills"] = json.loads(row["skills"])
            item["responsibility"] = row["responsibility"]
            item["skills_source"] = "project override" if scope == PROJECT else "team override"
        else:
            item["skills_source"] = "global"
        result.append(item)
    return result
