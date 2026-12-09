"""Team boards: one shared board per team, entered with a join code the owner approves.

Phase P1 of docs/specs/boards.md: the board entity, membership, the join flow
and an audit trail. Cards, people, projects and documents are not scoped to a
board yet (P2-P3). Routes live under /api/v1/team-boards because /api/v1/boards
already names the project-scoped document boards.

A join code never grants access by itself. It creates a pending request that
the board owner approves or rejects. The code is shown once, stored only as a
SHA-256 digest, and is never written to the audit log.
"""
import base64
import json
import secrets
import time
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from app import storage
from app.auth import digest, require_user
from app.schemas import NonBlankText

router = APIRouter(prefix="/api/v1/team-boards", tags=["Team boards"],
                   dependencies=[Depends(require_user)])
MAX_BOARDS_PER_OWNER = 10
JOIN_ATTEMPTS = 20
JOIN_WINDOW_SECONDS = 900
DEFAULT_BOARD_NAME = "Zero Magic"


class BoardCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: NonBlankText = Field(max_length=80)
    # description is clearable, so plain str ("" allowed), not NonBlankText.
    description: str = Field(default="", max_length=300)


class BoardEdit(BaseModel):
    """PATCH: name and/or description. Each is validated only when present;
    a body with neither is rejected so an empty PATCH cannot silently no-op."""
    model_config = ConfigDict(extra="forbid")
    name: NonBlankText | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=300)


class JoinInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=10, max_length=60)


class MemberAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int = Field(ge=1, strict=True)
    role: str = Field(default="member", pattern="^(member|leader)$")


class MemberRole(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = Field(pattern="^(member|leader)$")


class InviteInput(BaseModel):
    """Invite one or more saved Teams plus extra individuals. Teams expand to
    the people checked at invite time; the rows never re-sync afterwards."""
    model_config = ConfigDict(extra="forbid")
    team_ids: list[int] = Field(default_factory=list, max_length=30)
    user_ids: list[int] = Field(default_factory=list, max_length=200)


def is_overdue(due_date):
    """A deadline is overdue only while the card is still open; callers pass
    open cards. Date-only values expire at the end of their day."""
    if not due_date:
        return False
    try:
        text = str(due_date)
        if len(text) <= 10:
            return date.fromisoformat(text) < date.today()
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed < datetime.now(timezone.utc)
    except ValueError:
        return False


def new_join_code():
    # 128 random bits, base32 (no ambiguous 0/1/8/9 issues), grouped for reading.
    raw = base64.b32encode(secrets.token_bytes(16)).decode().rstrip("=")
    return "-".join(raw[index:index + 4] for index in range(0, len(raw), 4))


def normalize_code(code):
    return "".join(character for character in code.upper() if character.isalnum())


def audit(db, actor_id, action, board_id, subject=None):
    db.execute("INSERT INTO audit_log(at, actor_user_id, action, board_id, subject) VALUES (?,?,?,?,?)",
               (time.time(), actor_id, action, board_id, None if subject is None else str(subject)))


def create_board_row(db, name, owner_id, description=""):
    count = db.execute("SELECT count(*) FROM team_boards WHERE owner_user_id=?", (owner_id,)).fetchone()[0]
    if count >= MAX_BOARDS_PER_OWNER:
        raise HTTPException(409, f"Each owner can have at most {MAX_BOARDS_PER_OWNER} team boards.")
    now = time.time()
    code = new_join_code()
    cursor = db.execute(
        "INSERT INTO team_boards(name, description, owner_user_id, join_code_hash, join_code_rotated_at, created_at) VALUES (?,?,?,?,?,?)",
        (name, description, owner_id, digest(normalize_code(code)), now, now))
    board_id = cursor.lastrowid
    db.execute("INSERT INTO board_members VALUES (?,?,?,?,?,?)", (board_id, owner_id, "owner", "active", now, now))
    audit(db, owner_id, "board.create", board_id)
    return board_id, code


def default_board_id(db):
    """The original workspace board, or None before the first user exists."""
    row = db.execute("SELECT id FROM team_boards ORDER BY id LIMIT 1").fetchone()
    return row["id"] if row else None


def was_removed_from_a_board(db, user_id):
    """Removal tombstone: `remove_member` deletes the row and audits
    `board.remove_member` with the user id as subject. An account removed from
    its last board must not fall back to the default board's data."""
    return db.execute(
        "SELECT 1 FROM audit_log WHERE action='board.remove_member' AND subject=? LIMIT 1",
        (str(user_id),)).fetchone() is not None


def accessible_board_ids(db, user):
    """P2: the boards a caller may read and write.

    - Workspace owner (is_admin) sees every board.
    - Otherwise, active `board_members` rows plus the **home (default) board**:
      invited and self-serve accounts never get a membership row for it, so
      without this they would lose their own board the moment they join another
      one. Explicit removal from the home board is the only way to lose it.
    - An account removed from every board sees nothing.
    """
    if user["is_admin"]:
        return {row["id"] for row in db.execute("SELECT id FROM team_boards")}
    rows = db.execute("SELECT board_id FROM board_members WHERE user_id=? AND status='active'",
                      (user["id"],)).fetchall()
    mine = {row["board_id"] for row in rows}
    first = default_board_id(db)
    if first is not None and not _removed_from(db, user["id"], first):
        mine.add(first)
    return mine


def _removed_from(db, user_id, board_id):
    """Removal tombstone for one specific board (audit_log subject is the user id)."""
    return db.execute(
        "SELECT 1 FROM audit_log WHERE action='board.remove_member' AND subject=? AND board_id=? LIMIT 1",
        (str(user_id), board_id)).fetchone() is not None


def ensure_board_access(db, board_id, user):
    """404, never 403, for a board the caller cannot see (no id probing)."""
    if board_id is None or int(board_id) not in accessible_board_ids(db, user):
        raise HTTPException(404, "Team board not found.")
    return int(board_id)


def ensure_record_access(db, record, user, label="Record"):
    """Every scoped read/write funnels through here. The workspace owner is
    exempt; everyone else must hold an active membership in the record's
    board. Legacy records without `board_id` belong to the default board."""
    if user["is_admin"]:
        return
    board_id = record.get("board_id")
    if board_id is None:
        board_id = default_board_id(db)
    if board_id is None or int(board_id) not in accessible_board_ids(db, user):
        raise HTTPException(404, f"{label} not found.")


def manages_board(db, board_id, user):
    """Owner, workspace owner, or a board leader. Used by the Leader powers
    (join decisions, member/leader role changes). The board owner role itself
    is protected at the call site."""
    row = db.execute(
        "SELECT b.id, b.name, b.owner_user_id, m.role AS member_role, m.status AS member_status "
        "FROM team_boards b LEFT JOIN board_members m ON m.board_id=b.id AND m.user_id=? "
        "WHERE b.id=?", (user["id"], board_id)).fetchone()
    if row is None:
        raise HTTPException(404, "Team board not found.")
    if user["is_admin"]:
        return dict(row)
    if row["member_status"] != "active":
        raise HTTPException(404, "Team board not found.")
    if row["member_role"] not in ("owner", "leader"):
        raise HTTPException(403, "Only the board owner or a leader can do this.")
    return dict(row)


def _ensure_selection_table(db):
    # Created lazily too: TestClient does not always fire startup events, so the
    # startup migration alone cannot be relied on in tests.
    db.execute("CREATE TABLE IF NOT EXISTS board_selections ("
               "user_id INTEGER PRIMARY KEY, board_id INTEGER NOT NULL, at REAL NOT NULL)")


def selected_board_id(db, user):
    """The caller's explicitly chosen board, or None when unset/no longer accessible."""
    _ensure_selection_table(db)
    row = db.execute("SELECT board_id FROM board_selections WHERE user_id=?", (user["id"],)).fetchone()
    if row and int(row["board_id"]) in accessible_board_ids(db, user):
        return int(row["board_id"])
    return None


def content_board_id(db, user):
    """The board the caller is working in: their selection if still accessible, else
    board_for_write's fallback. Read views filter to this; membership still decides access."""
    return selected_board_id(db, user) or board_for_write(user)


def record_board_id(db, record):
    """Legacy records predate tenancy and belong to the default board."""
    return record.get("board_id") or default_board_id(db)


def board_for_write(user):
    """Which board a write is stamped to: the caller's explicit selection while it is
    still accessible, then the first active membership, then the default board for an
    account that has never been removed from one. A removed account with no memberships
    cannot write anywhere.
    Nesting storage.transaction() inside a route transaction is safe: the
    same connection is reused (see app/storage.py)."""
    with storage.transaction() as db:
        ensure_default_board(db)
        chosen = selected_board_id(db, user)
        if chosen is not None:
            return chosen
        mine = db.execute(
            "SELECT b.id FROM team_boards b JOIN board_members m ON m.board_id=b.id "
            "WHERE m.user_id=? AND m.status='active' ORDER BY b.id LIMIT 1",
            (user["id"],)).fetchone()
        if mine:
            return mine["id"]
        first = default_board_id(db)
        if first is None or (not user["is_admin"] and was_removed_from_a_board(db, user["id"])):
            raise HTTPException(403, "You are not a member of any team board.")
        return first


def migrate_stamp_records():
    """P2 migration, run at startup: schema additions (description column on
    databases created before it existed — idempotent ALTER), default board for
    pre-tenancy databases, and board_id stamped on every scoped record."""
    with storage.transaction() as db:
        db.execute("CREATE TABLE IF NOT EXISTS board_selections ("
                   "user_id INTEGER PRIMARY KEY, board_id INTEGER NOT NULL, at REAL NOT NULL)")
        columns = [row["name"] for row in db.execute("PRAGMA table_info(team_boards)")]
        if columns and "description" not in columns:
            # SQLite ADD COLUMN with a constant default is instant and safe;
            # no rewrite, no data loss. Pre-tenancy DBs pick this up at boot.
            db.execute("ALTER TABLE team_boards ADD COLUMN description TEXT NOT NULL DEFAULT ''")
        ensure_default_board(db)
        first = db.execute("SELECT id FROM team_boards ORDER BY id LIMIT 1").fetchone()
        if first is None:
            # A brand-new database has no users yet, so there is no owner to
            # create a default board for. Correctly a no-op: every later
            # write stamps its board lazily via board_for_write. Must never
            # raise, or the app cannot boot on an empty DB.
            return
        for records in (storage.cards, storage.comments, storage.projects):
            for record in records.values():
                record.setdefault("board_id", first["id"])


def ensure_default_board(db):
    """Existing databases predate team boards: the first owner gets the default
    board, and every current account becomes an active member. Idempotent."""
    if db.execute("SELECT 1 FROM team_boards LIMIT 1").fetchone():
        return
    owner = db.execute("SELECT id FROM users WHERE is_admin=1 ORDER BY id LIMIT 1").fetchone()
    if owner is None:
        return
    board_id, _ = create_board_row(db, DEFAULT_BOARD_NAME, owner["id"],
                                   "The original workspace board, migrated automatically.")
    now = time.time()
    for user in db.execute("SELECT id FROM users WHERE id<>? ORDER BY id", (owner["id"],)).fetchall():
        db.execute("INSERT INTO board_members VALUES (?,?,?,?,?,?)", (board_id, user["id"], "member", "active", now, now))
        audit(db, owner["id"], "board.migrate_member", board_id, user["id"])


def membership(db, board_id, user):
    """The caller's membership row. Non-members get 404 (boards cannot be probed);
    a pending caller gets a clear 403 because they already hold the code."""
    row = db.execute("SELECT b.id, b.name, b.owner_user_id, m.role, m.status FROM team_boards b "
                     "JOIN board_members m ON m.board_id=b.id WHERE b.id=? AND m.user_id=?",
                     (board_id, user["id"])).fetchone()
    if row is None:
        raise HTTPException(404, "Team board not found.")
    if row["status"] != "active":
        raise HTTPException(403, "Your request is waiting for the board owner's approval.")
    return row


def owner_of(db, board_id, user):
    row = membership(db, board_id, user)
    if row["owner_user_id"] != user["id"]:
        raise HTTPException(403, "Only the board owner can do this.")
    return row


def board_view(row, user):
    data = dict(row)  # callers pass either an sqlite3.Row or a merged dict
    view = {"id": data["id"], "name": data["name"], "description": data.get("description", ""),
            "role": data["role"], "status": data["status"],
            "is_owner": data["owner_user_id"] == user["id"]}
    # The list query adds these columns; create/edit responses omit them.
    for count_field in ("member_count", "pending_count", "card_count", "pending_invite_count"):
        if count_field in data:
            view[count_field] = data[count_field]
    return view


@router.get("")
def list_boards(user=Depends(require_user)):
    with storage.transaction() as db:
        ensure_default_board(db)
        # Member/pending counts ride along so the board list shows real info
        # without the frontend making one members call per board (N+1).
        rows = db.execute(
            "SELECT b.id, b.name, b.description, b.owner_user_id, m.role, m.status, "
            "(SELECT count(*) FROM board_members a WHERE a.board_id=b.id AND a.status='active') AS member_count, "
            "(SELECT count(*) FROM board_members a WHERE a.board_id=b.id AND a.status='pending') AS pending_count, "
            "(SELECT count(*) FROM board_invites i WHERE i.board_id=b.id AND i.status='pending') AS pending_invite_count, "
            "(SELECT count(*) FROM cards c WHERE json_extract(c.data,'$.board_id')=b.id) AS card_count "
            "FROM team_boards b JOIN board_members m ON m.board_id=b.id WHERE m.user_id=? "
            "ORDER BY b.created_at, b.id",
            (user["id"],)).fetchall()
        # Invited/self-serve accounts have no membership ROW for the home board,
        # but they may still use it (see accessible_board_ids) - so it must show
        # up in the switcher too, as a plain member.
        present = {row["id"] for row in rows}
        home = default_board_id(db)
        if home is not None and home not in present and home in accessible_board_ids(db, user):
            extra = db.execute(
                "SELECT b.id, b.name, b.description, b.owner_user_id, 'member' AS role, 'active' AS status, "
                "(SELECT count(*) FROM board_members a WHERE a.board_id=b.id AND a.status='active') AS member_count, "
                "(SELECT count(*) FROM board_members a WHERE a.board_id=b.id AND a.status='pending') AS pending_count, "
                "(SELECT count(*) FROM board_invites i WHERE i.board_id=b.id AND i.status='pending') AS pending_invite_count, "
                "(SELECT count(*) FROM cards c WHERE json_extract(c.data,'$.board_id')=b.id) AS card_count "
                "FROM team_boards b WHERE b.id=?", (home,)).fetchone()
            if extra is not None:
                rows = [extra] + list(rows)
        cards = list(storage.cards.values())
        views = []
        for row in rows:
            view = board_view(row, user)
            board_cards = [card for card in cards if card.get("board_id") == row["id"]]
            open_cards = [card for card in board_cards if card.get("stage") != "Done"]
            view["active_card_count"] = len(open_cards)
            view["overdue_count"] = sum(1 for card in open_cards if is_overdue(card.get("due_date")))
            preview = []
            for member in db.execute(
                    "SELECT u.username, u.person_id, m.role FROM board_members m "
                    "JOIN users u ON u.id=m.user_id WHERE m.board_id=? AND m.status='active' "
                    "ORDER BY CASE m.role WHEN 'owner' THEN 0 WHEN 'leader' THEN 1 ELSE 2 END, u.username "
                    "LIMIT 5", (row["id"],)).fetchall():
                person = storage.people.get(member["person_id"], {})
                preview.append({"username": member["username"], "name": person.get("name", member["username"]),
                                "avatar_color": person.get("avatar_color", ""), "role": member["role"]})
            view["member_preview"] = preview
            views.append(view)
        return {"boards": views}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_board(payload: BoardCreate, user=Depends(require_user)):
    with storage.transaction() as db:
        board_id, code = create_board_row(db, payload.name.strip(), user["id"], payload.description.strip())
        row = db.execute("SELECT id, name, description, owner_user_id FROM team_boards WHERE id=?", (board_id,)).fetchone()
        return {"board": board_view({**dict(row), "role": "owner", "status": "active"}, user),
                "join_code": code, "join_code_note": "Shown once. Share it with teammates, then rotate it if it leaks."}


@router.patch("/{board_id}")
def edit_board(board_id: int, payload: BoardEdit, user=Depends(require_user)):
    """Rename and/or re-describe a board. Owner-only; at least one field must
    be sent (an empty PATCH is a client bug, not a silent no-op). Audited."""
    if payload.name is None and payload.description is None:
        raise HTTPException(422, "Send a name, a description, or both.")
    with storage.transaction() as db:
        owner_of(db, board_id, user)
        if payload.name is not None:
            db.execute("UPDATE team_boards SET name=? WHERE id=?", (payload.name.strip(), board_id))
        if payload.description is not None:
            db.execute("UPDATE team_boards SET description=? WHERE id=?", (payload.description.strip(), board_id))
        audit(db, user["id"], "board.edit", board_id)
        row = db.execute("SELECT id, name, description, owner_user_id FROM team_boards WHERE id=?", (board_id,)).fetchone()
        return board_view({**dict(row), "role": "owner", "status": "active"}, user)


@router.post("/join")
def join_board(payload: JoinInput, user=Depends(require_user)):
    """Join-code shortcut: a valid code adds the signed-in account to the board
    immediately. The code is the invitation; there is no second approval step.
    Attempts commit on their own connection so a rejected code still counts."""
    scope = f"join:{user['id']}"
    with storage.lock, storage.connection() as db:
        db.execute("DELETE FROM login_attempts WHERE scope=? AND attempted_at<?",
                   (scope, time.time() - JOIN_WINDOW_SECONDS))
        recent = db.execute("SELECT count(*) FROM login_attempts WHERE scope=?", (scope,)).fetchone()[0]
        if recent >= JOIN_ATTEMPTS:
            raise HTTPException(429, "Too many join attempts. Wait a few minutes and try again.")
        db.execute("INSERT INTO login_attempts VALUES (?,?)", (scope, time.time()))
    with storage.transaction() as db:
        row = db.execute("SELECT id, name, owner_user_id FROM team_boards WHERE join_code_hash=?",
                         (digest(normalize_code(payload.code)),)).fetchone()
        if row is None:
            raise HTTPException(404, "That code does not match a team board.")
        existing = db.execute("SELECT status, role FROM board_members WHERE board_id=? AND user_id=?",
                              (row["id"], user["id"])).fetchone()
        if existing is not None and existing["status"] == "active":
            return {"board": board_view({**dict(row), "role": existing["role"], "status": "active"}, user),
                    "message": "Already joined."}
        now = time.time()
        if existing is not None:
            db.execute("UPDATE board_members SET status='active', decided_at=? "
                       "WHERE board_id=? AND user_id=?", (now, row["id"], user["id"]))
        else:
            db.execute("INSERT INTO board_members VALUES (?,?,?,?,?,?)",
                       (row["id"], user["id"], "member", "active", now, now))
        audit(db, user["id"], "board.join", row["id"], user["id"])
        return {"board": board_view({**dict(row), "role": "member", "status": "active"}, user),
                "message": "Joined the board."}


@router.get("/selection")
def current_selection(user=Depends(require_user)):
    """The board the caller is currently working in (drives the sidebar switcher)."""
    with storage.transaction() as db:
        return {"board_id": content_board_id(db, user)}


@router.post("/{board_id}/select")
def select_board(board_id: int, user=Depends(require_user)):
    """Switch the caller's working board. 404 (not 403) for a board they cannot see."""
    with storage.transaction() as db:
        ensure_board_access(db, board_id, user)
        _ensure_selection_table(db)
        db.execute(
            "INSERT INTO board_selections(user_id,board_id,at) VALUES (?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET board_id=excluded.board_id, at=excluded.at",
            (user["id"], board_id, time.time()))
    return {"board_id": board_id}


@router.get("/{board_id}/members")
def list_members(board_id: int, user=Depends(require_user)):
    with storage.transaction() as db:
        board = membership(db, board_id, user)
        is_owner = board["owner_user_id"] == user["id"]
        caller_role = board["role"]
        # Phase 2: leaders manage joins and member<->leader roles, so the roster
        # reports can_manage to them too. Removal, rotation and board editing
        # stay owner-only (those routes check is_owner directly).
        can_manage = is_owner or user["is_admin"] or caller_role == "leader"
        can_add = can_manage
        rows = db.execute(
            "SELECT m.user_id, m.role, m.status, m.requested_at, m.decided_at, "
            "u.username, u.person_id, u.is_admin FROM board_members m "
            "JOIN users u ON u.id=m.user_id WHERE m.board_id=? "
            "ORDER BY CASE m.role WHEN 'owner' THEN 0 WHEN 'leader' THEN 1 ELSE 2 END, u.username",
            (board_id,)).fetchall()
        overrides = {row["user_id"]: row for row in db.execute(
            "SELECT * FROM member_profiles WHERE scope='board' AND scope_id=?", (str(board_id),))}
        members = []
        for row in rows:
            if row["status"] != "active" and not (is_owner or caller_role in ("owner", "leader")):
                continue
            person = storage.people.get(row["person_id"], {})
            override = overrides.get(row["user_id"])
            global_skills = list(person.get("skills", []))
            members.append({
                "user_id": row["user_id"], "person_id": row["person_id"],
                "name": person.get("name", row["username"]), "username": row["username"],
                "role": row["role"], "status": row["status"],
                "avatar_color": person.get("avatar_color", ""),
                "global_skills": global_skills,
                "global_responsibility": person.get("responsibility", ""),
                "skills": json.loads(override["skills"]) if override else global_skills,
                "responsibility": override["responsibility"] if override else person.get("responsibility", ""),
                "overridden": override is not None,
                "is_owner": bool(row["is_admin"]),
            })
        return {"board_id": board_id, "is_owner": is_owner, "caller_role": caller_role,
                "can_manage": can_manage, "can_add": can_add, "members": members}


@router.post("/{board_id}/members", status_code=status.HTTP_201_CREATED)
def add_member(board_id: int, payload: MemberAdd, user=Depends(require_user)):
    """Add a registered account by user id. The board owner (and the workspace
    owner) add directly; a leader's addition becomes a pending request so the
    owner still decides who joins. Idempotent for existing members."""
    with storage.transaction() as db:
        board = membership(db, board_id, user)
        is_owner = board["owner_user_id"] == user["id"]
        if not (is_owner or user["is_admin"] or board["role"] == "leader"):
            raise HTTPException(403, "Only the board owner, a leader, or the workspace owner can add members.")
        target = db.execute("SELECT id, username, person_id FROM users WHERE id=?",
                            (payload.user_id,)).fetchone()
        if target is None:
            raise HTTPException(404, "No account with that id.")
        existing = db.execute("SELECT role, status FROM board_members WHERE board_id=? AND user_id=?",
                              (board_id, payload.user_id)).fetchone()
        if existing is not None:
            if existing["status"] == "active":
                return {"user_id": payload.user_id, "role": existing["role"],
                        "status": "active", "message": "Already a member."}
            return {"user_id": payload.user_id, "role": existing["role"],
                    "status": existing["status"], "message": "Their request is already waiting for approval."}
        direct = is_owner or user["is_admin"]
        role = payload.role if direct else "member"
        member_status = "active" if direct else "pending"
        now = time.time()
        db.execute("INSERT INTO board_members VALUES (?,?,?,?,?,?)",
                   (board_id, payload.user_id, role, member_status, now, now if direct else None))
        audit(db, user["id"], "board.add_member" if direct else "board.add_request", board_id, payload.user_id)
        return {"user_id": payload.user_id, "role": role, "status": member_status,
                "message": "Added to the board." if direct else "Request sent. The board owner will approve it."}


@router.post("/{board_id}/invites", status_code=status.HTTP_201_CREATED)
def invite_to_board(board_id: int, payload: InviteInput, user=Depends(require_user)):
    """Invite saved Teams (expanded to their current members) plus extra people.
    Invitations wait for the invited account to accept in their notification
    bell. Existing members and already-pending invitations are skipped."""
    with storage.transaction() as db:
        board = membership(db, board_id, user)
        is_owner = board["owner_user_id"] == user["id"]
        if not (is_owner or user["is_admin"] or board["role"] == "leader"):
            raise HTTPException(403, "Only the board owner, a leader, or the workspace owner can invite.")
        targets = {}
        for team_id in payload.team_ids:
            team = db.execute("SELECT id FROM teams WHERE id=?", (team_id,)).fetchone()
            if team is None:
                raise HTTPException(404, "One of the selected teams no longer exists.")
            for row in db.execute("SELECT user_id FROM team_members WHERE team_id=?", (team_id,)):
                targets.setdefault(row["user_id"], team_id)
        for user_id in payload.user_ids:
            targets.setdefault(user_id, None)
        invited, skipped, now = [], [], time.time()
        for target_user_id, team_id in targets.items():
            target = db.execute("SELECT id, username FROM users WHERE id=?", (target_user_id,)).fetchone()
            if target is None:
                raise HTTPException(404, "No account with that id.")
            existing = db.execute("SELECT status FROM board_members WHERE board_id=? AND user_id=?",
                                  (board_id, target_user_id)).fetchone()
            if existing is not None and existing["status"] == "active":
                skipped.append({"user_id": target_user_id, "username": target["username"],
                                "reason": "already_member"})
                continue
            pending = db.execute(
                "SELECT 1 FROM board_invites WHERE board_id=? AND invited_user_id=? AND status='pending'",
                (board_id, target_user_id)).fetchone()
            if pending is not None:
                skipped.append({"user_id": target_user_id, "username": target["username"],
                                "reason": "already_invited"})
                continue
            db.execute(
                "INSERT INTO board_invites(board_id, invited_user_id, invited_by, team_id, status, created_at) "
                "VALUES (?,?,?,?,'pending',?)",
                (board_id, target_user_id, user["id"], team_id, now))
            invited.append({"user_id": target_user_id, "username": target["username"],
                            "team_id": team_id})
        audit(db, user["id"], "board.invite", board_id, len(invited))
        return {"board_id": board_id, "invited": invited, "skipped": skipped,
                "count": len(invited)}


@router.patch("/{board_id}/members/{target_user_id}")
def set_member_role(board_id: int, target_user_id: int, payload: MemberRole,
                    user=Depends(require_user)):
    """Owner or Leader Member <-> Leader switch. The owner role itself is never
    editable here; ownership transfer is a separate decision."""
    with storage.transaction() as db:
        manages_board(db, board_id, user)
        row = db.execute("SELECT role, status FROM board_members WHERE board_id=? AND user_id=?",
                         (board_id, target_user_id)).fetchone()
        if row is None:
            raise HTTPException(404, "No such member.")
        if row["role"] == "owner":
            raise HTTPException(422, "The board owner's role cannot be changed here.")
        if row["status"] != "active":
            raise HTTPException(409, "Approve this request before changing their role.")
        db.execute("UPDATE board_members SET role=? WHERE board_id=? AND user_id=?",
                   (payload.role, board_id, target_user_id))
        audit(db, user["id"], "board.member_role", board_id, target_user_id)
        return {"user_id": target_user_id, "role": payload.role}


def decide(board_id, target_user_id, user, approve):
    with storage.transaction() as db:
        board = manages_board(db, board_id, user)
        row = db.execute("SELECT role, status FROM board_members WHERE board_id=? AND user_id=?",
                         (board_id, target_user_id)).fetchone()
        if row is None:
            raise HTTPException(404, "No such join request.")
        if row["role"] == "owner" or target_user_id == board["owner_user_id"]:
            raise HTTPException(422, "The board owner's membership cannot be changed here.")
        if row["status"] != "pending":
            raise HTTPException(409, "This person is already a member.")
        if approve:
            db.execute("UPDATE board_members SET status='active', decided_at=? WHERE board_id=? AND user_id=?",
                       (time.time(), board_id, target_user_id))
            audit(db, user["id"], "board.approve", board_id, target_user_id)
            return {"status": "active"}
        db.execute("DELETE FROM board_members WHERE board_id=? AND user_id=?", (board_id, target_user_id))
        audit(db, user["id"], "board.reject", board_id, target_user_id)
        return {"status": "rejected"}


@router.post("/{board_id}/requests/{target_user_id}/approve")
def approve_request(board_id: int, target_user_id: int, user=Depends(require_user)):
    return decide(board_id, target_user_id, user, approve=True)


@router.post("/{board_id}/requests/{target_user_id}/reject")
def reject_request(board_id: int, target_user_id: int, user=Depends(require_user)):
    return decide(board_id, target_user_id, user, approve=False)


@router.delete("/{board_id}/members/{target_user_id}")
def remove_member(board_id: int, target_user_id: int, user=Depends(require_user)):
    with storage.transaction() as db:
        board = owner_of(db, board_id, user)
        if target_user_id == board["owner_user_id"]:
            raise HTTPException(422, "The board owner cannot be removed.")
        cursor = db.execute("DELETE FROM board_members WHERE board_id=? AND user_id=?", (board_id, target_user_id))
        if cursor.rowcount == 0:
            raise HTTPException(404, "No such member.")
        db.execute("DELETE FROM member_profiles WHERE scope='board' AND scope_id=? AND user_id=?",
                   (str(board_id), target_user_id))
        audit(db, user["id"], "board.remove_member", board_id, target_user_id)
        # No silent handoffs (the human-decides law): their cards on this
        # board become unassigned and the owner is alerted to reassign them.
        target = db.execute("SELECT person_id, username FROM users WHERE id=?", (target_user_id,)).fetchone()
        orphaned = []
        if target:
            for card in storage.cards.values():
                if card.get("board_id") == board_id and card.get("assignee") \
                        and str(card["assignee"].get("identifier")) == str(target["person_id"]):
                    card["assignee"] = None
                    orphaned.append(card["id"])
                    from app.activities import record as log_record
                    log_record(card, "unassigned", user["id"], user["name"],
                               f"unassigned after {target['username']} was removed from this board")
            if orphaned:
                db.execute("INSERT INTO alerts(user_id, kind, text, card_ids, created_at) VALUES (?,?,?,?,?)",
                           (user["id"], "member_removed",
                            f"{target['username']} was removed from this board; "
                            f"{len(orphaned)} card(s) they held need a new owner.",
                            json.dumps(orphaned), time.time()))
        return {"status": "removed", "unassigned_cards": orphaned}


@router.post("/{board_id}/join-code/rotate")
def rotate_join_code(board_id: int, user=Depends(require_user)):
    with storage.transaction() as db:
        owner_of(db, board_id, user)
        code = new_join_code()
        db.execute("UPDATE team_boards SET join_code_hash=?, join_code_rotated_at=? WHERE id=?",
                   (digest(normalize_code(code)), time.time(), board_id))
        audit(db, user["id"], "board.rotate_code", board_id)
        return {"join_code": code, "join_code_note": "Shown once. The previous code stops working now."}
