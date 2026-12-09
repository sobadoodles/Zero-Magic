"""Local accounts, hashed passwords, one-use invitations, and revocable cookies."""
import hashlib
import hmac
import os
import re
import secrets
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app import storage
from app.schemas import PersonName, ShortText, require_visible_text
from app.observability import security_event

router = APIRouter(prefix="/api/v1/auth", tags=["Accounts"])
COOKIE = "zero_magic_session"
SESSION_SECONDS = 30 * 86400
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("password")
    @classmethod
    def password_is_visible(cls, value):
        # A 12-character password made only of zero-width fillers cannot be
        # typed back, and a lone surrogate would 500 the hash/save path.
        return require_visible_text(value)


class Setup(Credentials):
    person_id: int | None = Field(default=None, ge=1, strict=True)
    name: PersonName


class AcceptInvite(Credentials):
    token: str = Field(min_length=20, max_length=128)


class InviteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    person_id: int = Field(ge=1, strict=True)


class Register(Credentials):
    """Self-serve sign-up. One call creates BOTH the person profile and the
    member account (mirroring what an owner-invite + accept pair achieve), so a
    registered teammate is immediately present in `/people` and the `@handle`
    directory. Always `is_admin = 0` — registration can never mint an owner."""
    name: PersonName
    avatar_color: str = Field(default="", pattern="^(indigo|blue|teal|green|amber|orange|pink|purple)?$")
    skills: list[ShortText] = Field(default_factory=list, max_length=30)
    responsibility: str = Field(default="", max_length=2000)
    join_code: str | None = Field(default=None, min_length=10, max_length=120)


def normalized_username(value):
    value = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9_.-]{3,40}", value):
        raise HTTPException(422, "Use 3–40 letters, numbers, dots, underscores, or hyphens for the username.")
    return value


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def normalize_code(code):
    """Join codes are stored as a SHA-256 of the alphanumeric-only uppercase
    form; mirror `app/team_boards.py` so a code pasted with spaces/dashes still
    matches. Kept here (not imported) to avoid an auth↔team_boards cycle."""
    return "".join(character for character in code.upper() if character.isalnum())


REGISTER_WINDOW_SECONDS = 900
REGISTER_IP_MAX = 20  # new accounts per IP per window — thwarts sign-up spam (A07)


def hash_password(password):
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
    return f"scrypt${salt.hex()}${key.hex()}"


def verify_password(password, saved):
    try:
        _, salt, expected = saved.split("$")
        key = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
        return hmac.compare_digest(key.hex(), expected)
    except (ValueError, TypeError):
        return False


DUMMY_HASH = hash_password("not-a-real-password-constant")


def user_read(row):
    person = storage.people.get(row["person_id"])
    if not person:
        raise HTTPException(401, "Account profile is unavailable.")
    keys = row.keys()
    return {"id": row["id"], "username": row["username"], "person_id": row["person_id"],
            "name": person["name"], "is_admin": bool(row["is_admin"]),
            # N-2: agents are ordinary accounts with an explicit flag, so the
            # card rules can refuse them Validation/Done even with a valid token.
            "is_agent": bool(row["is_agent"]) if "is_agent" in keys else False}


def require_user(request: Request):
    """Session cookie first, then `Authorization: Bearer <token>`. Both paths
    resolve to the same account row, so routers that trust `require_user` do
    not need to care which one they got. Some owner-only routes
    (`/auth/tokens/*`) additionally require the cookie path so a leaked API
    token cannot mint another one; see `require_cookie_user`."""
    token = request.cookies.get(COOKIE, "")
    if token and len(token) <= 200:
        with storage.lock, storage.connection() as db:
            row = db.execute("SELECT users.* FROM sessions JOIN users ON users.id=sessions.user_id WHERE token_hash=? AND expires>?",
                             (digest(token), time.time())).fetchone()
            if row:
                user = user_read(row)
                user["auth_via"] = "session"
                return user
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        api_token = auth[7:].strip()
        if 20 <= len(api_token) <= 200:
            with storage.lock, storage.connection() as db:
                row = db.execute(
                    "SELECT users.* FROM api_tokens JOIN users ON users.id=api_tokens.owner_id "
                    "WHERE api_tokens.token_hash=? AND api_tokens.revoked_at IS NULL AND api_tokens.expires_at>?",
                    (digest(api_token), time.time())).fetchone()
                if row:
                    db.execute("UPDATE api_tokens SET last_used_at=? WHERE token_hash=?",
                               (time.time(), digest(api_token)))
                user = user_read(row) if row else None
            if user:
                user["auth_via"] = "token"
                return user
    if token:
        raise HTTPException(401, "Your session expired. Sign in again.")
    raise HTTPException(401, "Sign in to continue.")


def require_cookie_user(request: Request):
    """Owner-only cookie path. Used for `/auth/tokens` CRUD so that an
    accidentally leaked API token cannot be used to mint a replacement.
    A valid Bearer caller is *authenticated* but not *authorized* on this
    surface, so we return 403, not 401 (per A01 in `architecture.md`)."""
    token = request.cookies.get(COOKIE, "")
    auth = request.headers.get("authorization", "")
    if not token or len(token) > 200:
        if auth.startswith("Bearer "):
            raise HTTPException(403, "Sign in with a browser session to manage API tokens.")
        raise HTTPException(401, "Sign in with a browser session to manage API tokens.")
    with storage.lock, storage.connection() as db:
        row = db.execute("SELECT users.* FROM sessions JOIN users ON users.id=sessions.user_id WHERE token_hash=? AND expires>?",
                         (digest(token), time.time())).fetchone()
        if not row:
            raise HTTPException(401, "Your session expired. Sign in again.")
    user = user_read(row)
    user["auth_via"] = "session"
    return user


def require_admin(user=Depends(require_user)):
    if not user["is_admin"]:
        raise HTTPException(403, "Only the workspace owner can manage logins and team members.")
    return user


def require_cookie_admin(user=Depends(require_cookie_user)):
    if not user["is_admin"]:
        raise HTTPException(403, "Only the workspace owner can manage API tokens.")
    return user


def issue_session(db, response, user_id):
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
    db.execute("INSERT INTO sessions VALUES (?,?,?)", (digest(token), user_id, time.time() + SESSION_SECONDS))
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, secure=COOKIE_SECURE,
                        samesite="strict", path="/")


@router.get("/status")
def status():
    with storage.lock, storage.connection() as db:
        needed = db.execute("SELECT count(*) FROM users").fetchone()[0] == 0
        return {"setup_required":needed,"existing_people":[{"id":p["id"],"name":p["name"]} for p in storage.people.values()] if needed else []}


@router.get("/me")
def me(user=Depends(require_user)):
    return user


@router.post("/setup", status_code=201)
def setup(payload: Setup, response: Response):
    username = normalized_username(payload.username)
    if not payload.name.strip():
        raise HTTPException(422, "Name cannot be blank.")
    password_hash = hash_password(payload.password)
    with storage.transaction() as db:
        if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            raise HTTPException(409, "Workspace owner already exists. Sign in instead.")
        if payload.person_id is not None:
            if payload.person_id not in storage.people:
                raise HTTPException(404, "Existing profile not found.")
            person_id = payload.person_id
        else:
            person_id = next(storage.person_ids)
            person = {"id": person_id, "name": payload.name.strip(), "skills": [], "responsibility": ""}
            storage.people[person_id] = person
        # Flush before the foreign-key reference is created.
        storage.flush(db)
        user_id = db.execute("INSERT INTO users(username,password_hash,person_id,is_admin,created_at) VALUES (?,?,?,1,?)",
                             (username, password_hash, person_id, time.time())).lastrowid
        issue_session(db, response, user_id)
        return user_read(db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone())


@router.post("/login")
def login(payload: Credentials, request: Request, response: Response):
    username = normalized_username(payload.username)
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    # Persist limits across restarts; return generic error for unknown usernames.
    with storage.lock, storage.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM login_attempts WHERE attempted_at < ?", (now-900,))
        if db.execute("SELECT count(*) FROM login_attempts WHERE scope IN (?,?)", ("ip:"+ip, "user:"+username)).fetchone()[0] >= 20:
            security_event("auth.login_rate_limited", "login rate limit hit", username=username, ip=ip)
            raise HTTPException(429, "Too many attempts. Wait 15 minutes and try again.")
        row = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        valid = verify_password(payload.password, row["password_hash"] if row else DUMMY_HASH)
        if not row or not valid:
            db.executemany("INSERT INTO login_attempts VALUES (?,?)", [("ip:"+ip,now),("user:"+username,now)])
            db.commit()  # Keep rate-limit evidence even though the HTTP request fails.
            # No password, no hash, no "user exists": the same generic event either way.
            security_event("auth.login_failed", "login failed", username=username, ip=ip)
            raise HTTPException(401, "Username or password is incorrect.")
        db.execute("DELETE FROM login_attempts WHERE scope=?", ("user:"+username,))
        issue_session(db, response, row["id"])
        return user_read(row)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response):
    with storage.lock, storage.connection() as db:
        db.execute("DELETE FROM sessions WHERE token_hash=?", (digest(request.cookies.get(COOKIE,"")),))
    response.delete_cookie(COOKIE, path="/", secure=COOKIE_SECURE, httponly=True, samesite="strict")


@router.post("/invitations", status_code=201)
def invite(payload: InviteInput, user=Depends(require_admin)):
    with storage.transaction() as db:
        if payload.person_id not in storage.people:
            raise HTTPException(404, "Person not found.")
        if db.execute("SELECT 1 FROM users WHERE person_id=?", (payload.person_id,)).fetchone():
            raise HTTPException(409, "This person already has a login.")
        db.execute("DELETE FROM invitations WHERE person_id=?", (payload.person_id,))
        token = secrets.token_urlsafe(32)
        expires = time.time()+48*3600
        db.execute("INSERT INTO invitations VALUES (?,?,?,0)", (digest(token),payload.person_id,expires))
        return {"token":token,"expires_at":datetime.fromtimestamp(expires,timezone.utc).isoformat()}


class InvitationToken(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=20, max_length=128)


TOKEN_MAX_ACTIVE = 20


class TokenCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=80)
    expires_in_days: int = Field(default=90, ge=1, le=365)


def _token_row_view(row):
    return {"id": row["id"], "label": row["label"], "created_at": row["created_at"],
            "expires_at": row["expires_at"], "revoked_at": row["revoked_at"],
            "last_used_at": row["last_used_at"]}


@router.get("/tokens")
def list_tokens(user=Depends(require_user)):
    """Own token metadata only (never the raw value); scoped by owner_id, so
    every account sees exactly its own tokens (self-service rule decided 1 Dec)."""
    with storage.lock, storage.connection() as db:
        rows = db.execute(
            "SELECT id,label,created_at,expires_at,revoked_at,last_used_at FROM api_tokens "
            "WHERE owner_id=? ORDER BY created_at DESC", (user["id"],)).fetchall()
    return {"tokens": [_token_row_view(r) for r in rows]}


@router.post("/tokens", status_code=201)
def mint_token(payload: TokenCreate, user=Depends(require_cookie_user)):
    label = payload.label.strip()
    if not label:
        raise HTTPException(422, "Token label cannot be blank.")
    raw = secrets.token_urlsafe(32)
    now = time.time()
    expires = now + payload.expires_in_days * 86400
    with storage.transaction() as db:
        active = db.execute(
            "SELECT count(*) FROM api_tokens WHERE owner_id=? AND revoked_at IS NULL AND expires_at>?",
            (user["id"], now)).fetchone()[0]
        if active >= TOKEN_MAX_ACTIVE:
            raise HTTPException(409, f"Only {TOKEN_MAX_ACTIVE} active API tokens per account; revoke one first.")
        row = db.execute(
            "INSERT INTO api_tokens(token_hash,owner_id,label,created_at,expires_at) VALUES (?,?,?,?,?) "
            "RETURNING id",
            (digest(raw), user["id"], label, now, expires)).fetchone()
    return {"token": raw, "id": row["id"], "label": label,
            "created_at": now, "expires_at": expires,
            "note": "This is the only time the token is shown. Store it privately."}


@router.delete("/tokens/{token_id}", status_code=204)
def revoke_token(token_id: int, user=Depends(require_cookie_user)):
    with storage.lock, storage.connection() as db:
        row = db.execute("SELECT id, revoked_at FROM api_tokens WHERE id=? AND owner_id=?",
                         (token_id, user["id"])).fetchone()
        if not row:
            raise HTTPException(404, "Token not found.")
        if row["revoked_at"] is not None:
            raise HTTPException(409, "Token already revoked.")
        db.execute("UPDATE api_tokens SET revoked_at=? WHERE id=?", (time.time(), token_id))
    security_event("auth.token_revoked", "API token revoked",
                   user_id=user["id"], token_id=token_id)


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current: str = Field(min_length=12, max_length=128)
    new: str = Field(min_length=12, max_length=128)


@router.post("/change-password")
def change_password(payload: PasswordChange, request: Request, response: Response,
                    user=Depends(require_user)):
    """Self-service password change. Verifies the current password, then
    revokes every session and API token — keeping THIS browser session alive
    when the caller arrived by cookie. A caller who arrived by Bearer token
    ends up logged out by design: the stolen-token story is exactly what a
    password change is supposed to break."""
    with storage.lock, storage.connection() as db:
        row = db.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
        if not verify_password(payload.current, row["password_hash"]):
            raise HTTPException(401, "That is not your current password.")
        if payload.current == payload.new:
            raise HTTPException(422, "The new password must differ from the current one.")
        db.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(payload.new), user["id"]))
        current_cookie = request.cookies.get(COOKIE, "")
        keep = digest(current_cookie) if current_cookie else None
        rows = db.execute("SELECT token_hash FROM sessions WHERE user_id=?", (user["id"],)).fetchall()
        stale = [r["token_hash"] for r in rows if r["token_hash"] != keep]
        for h in stale:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (h,))
        db.execute("UPDATE api_tokens SET revoked_at=? WHERE owner_id=? AND revoked_at IS NULL",
                   (time.time(), user["id"]))
    return {"status": "changed", "sessions_revoked": len(stale) + (0 if keep else 1),
            "tokens_revoked": True}


@router.post("/sign-out-others")
def sign_out_others(request: Request, user=Depends(require_user)):
    """End every OTHER browser session; this one keeps working. Bearer
    callers have no browser session, so the count is simply 0."""
    current = request.cookies.get(COOKIE, "")
    keep = digest(current) if current else None
    with storage.lock, storage.connection() as db:
        rows = db.execute("SELECT token_hash FROM sessions WHERE user_id=?", (user["id"],)).fetchall()
        stale = [r["token_hash"] for r in rows if r["token_hash"] != keep]
        for h in stale:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (h,))
    return {"sessions_revoked": len(stale)}


@router.post("/invitation")
def invitation(payload: InvitationToken):
    token = payload.token
    with storage.lock, storage.connection() as db:
        row = db.execute("SELECT * FROM invitations WHERE token_hash=? AND used=0 AND expires>?", (digest(token),time.time())).fetchone()
        if not row:
            raise HTTPException(404, "Invitation is invalid, expired, or already used.")
        return {"name":storage.people[row["person_id"]]["name"]}


@router.post("/accept-invite", status_code=201)
def accept(payload: AcceptInvite, response: Response):
    username = normalized_username(payload.username)
    password_hash = hash_password(payload.password)
    with storage.transaction() as db:
        row = db.execute("SELECT * FROM invitations WHERE token_hash=? AND used=0 AND expires>?", (digest(payload.token),time.time())).fetchone()
        if not row:
            raise HTTPException(409, "Invitation is invalid, expired, or already used.")
        if db.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            raise HTTPException(409, "Username is already taken.")
        if db.execute("SELECT 1 FROM users WHERE person_id=?", (row["person_id"],)).fetchone():
            raise HTTPException(409, "This person already has a login.")
        user_id = db.execute("INSERT INTO users(username,password_hash,person_id,created_at) VALUES (?,?,?,?)",
                             (username,password_hash,row["person_id"],time.time())).lastrowid
        db.execute("UPDATE invitations SET used=1 WHERE token_hash=?", (digest(payload.token),))
        issue_session(db,response,user_id)
        return user_read(db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone())


@router.post("/register", status_code=201)
def register(payload: Register, request: Request, response: Response):
    """Self-serve sign-up: create a person profile + a `member` account in one
    atomic call and issue the same session cookie `/login` uses. Never grants
    admin. An optional valid `join_code` files a pending membership request."""
    username = normalized_username(payload.username)
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    with storage.transaction() as db:
        # A workspace needs an owner before public sign-up opens, so register
        # can never race the single-owner claim (docs/auth-model.md §5.5).
        if not db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            raise HTTPException(409, "Set up the workspace owner first, then teammates can create their own accounts.")
        db.execute("DELETE FROM login_attempts WHERE attempted_at < ?", (now - REGISTER_WINDOW_SECONDS,))
        if db.execute("SELECT count(*) FROM login_attempts WHERE scope=? AND attempted_at>?",
                      ("reg-ip:" + ip, now - REGISTER_WINDOW_SECONDS)).fetchone()[0] >= REGISTER_IP_MAX:
            raise HTTPException(429, "Too many new accounts from this device. Wait a few minutes.")
        if db.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            raise HTTPException(409, "Username is already taken.")
        # Resolve the optional join code BEFORE any write, so a bad code leaves
        # no half-created account (the transaction rolls the whole thing back).
        board = None
        if payload.join_code is not None:
            board = db.execute("SELECT id, name FROM team_boards WHERE join_code_hash=?",
                               (digest(normalize_code(payload.join_code)),)).fetchone()
            if not board:
                raise HTTPException(409, "That join code is not valid or has expired.")
        person_id = next(storage.person_ids)
        storage.people[person_id] = {
            "id": person_id, "name": payload.name.strip(),
            "skills": [s.strip() for s in payload.skills if s.strip()],
            "responsibility": payload.responsibility.strip(),
            "job_title": "", "contact": "", "status": "", "away": False,
            "avatar_color": payload.avatar_color,
        }
        storage.flush(db)  # persist the people row before the FK reference below
        user_id = db.execute(
            "INSERT INTO users(username,password_hash,person_id,is_admin,created_at) VALUES (?,?,?,?,?)",
            (username, hash_password(payload.password), person_id, 0, now)).lastrowid
        if board:
            # Join-code shortcut: registering with a valid code lands the new
            # account on the board immediately (and therefore in the directory).
            db.execute("INSERT INTO board_members VALUES (?,?,?,?,?,?)",
                       (board["id"], user_id, "member", "active", now, now))
        db.execute("INSERT INTO login_attempts VALUES (?,?)", ("reg-ip:" + ip, now))
        issue_session(db, response, user_id)
        user = user_read(db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone())
        if board:
            user["joined_board"] = {"name": board["name"], "status": "active"}
        return user


@router.get("/check-username")
def check_username(username: str):
    """Public availability probe for the live sign-up check. Reveals whether a
    handle is taken — an accepted enumeration trade-off for self-serve signup
    on a localhost prototype; recorded in architecture.md A07/A01."""
    value = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9_.-]{3,40}", value):
        return {"available": False, "normalized": None,
                "reason": "Use 3–40 letters, numbers, dots, underscores, or hyphens."}
    with storage.lock, storage.connection() as db:
        taken = db.execute("SELECT 1 FROM users WHERE username=?", (value,)).fetchone()
    return {"available": not taken, "normalized": value,
            "reason": None if not taken else "Username is already taken."}


@router.get("/directory")
def directory(query: str = "", limit: int = 20, user=Depends(require_admin)):
    """The global @username lookup the owner needs to add teammates by handle.
    Admin-only so the roster is not disclosed to members or anonymous callers."""
    needle = query.strip().lower()
    cap = max(1, min(limit, 50))
    with storage.lock, storage.connection() as db:
        rows = db.execute("SELECT username, person_id FROM users WHERE is_admin=0 ORDER BY username").fetchall()
    handles = []
    for row in rows:
        name = storage.people.get(row["person_id"], {}).get("name", "")
        if needle and needle not in row["username"] and needle not in name.lower():
            continue
        handles.append({"username": row["username"], "name": name})
        if len(handles) >= cap:
            break
    return {"handles": handles}
