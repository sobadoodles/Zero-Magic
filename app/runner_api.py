"""Runner API — the board-side surface for agent-runner runs (P4 W1a).

The poll worker is a separate process and must NOT open the SQLite file the server owns,
so it records and lists runs through these endpoints instead (agent Bearer token). Runs
are board-scoped like every other record: you can only write/read a run for a card that
lives on one of your boards. This also surfaces `runner_runs` for the UI (recheck A10 —
the raw run log is a server-side triage field, not returned to ordinary members).
"""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, field_validator

import threading
import time

from app import runner, storage
from app.auth import require_user
from app.runner import RunnerError
from app.team_boards import board_for_write

router = APIRouter(prefix="/api/v1/runner", tags=["Runner"], dependencies=[Depends(require_user)])

STATUSES = {"pending", "running", "passed", "failed"}


class RunnerRunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    card_id: int
    status: str
    branch: str | None = None
    base: str | None = None
    head_sha: str | None = None
    pr_url: str | None = None
    pr_number: int | None = None
    session_id: str | None = None
    reason: str | None = None
    cost: float | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    created_at: float | None = None
    finished_at: float | None = None
    log: str | None = None

    @field_validator("status")
    @classmethod
    def _status_known(cls, v):
        if v not in STATUSES:
            raise ValueError(f"status must be one of {sorted(STATUSES)}")
        return v

    @field_validator("log")
    @classmethod
    def _bound_log(cls, v):
        return v[-4000:] if v else v


def _card_on_caller_board(card_id: int, user) -> dict:
    card = storage.cards.get(card_id)
    if card is None or card.get("board_id") != board_for_write(user):
        # 404 not 403: do not reveal whether another board owns the card.
        raise HTTPException(status_code=404, detail="Card not found.")
    return card


def _view(row, is_admin: bool) -> dict:
    row = dict(row)
    if not is_admin:
        row["log"] = None  # triage text stays server-side for members
    return row


@router.post("/runs", status_code=status.HTTP_201_CREATED)
def record_run(payload: RunnerRunIn, user=Depends(require_user)):
    _card_on_caller_board(payload.card_id, user)
    body = payload.model_dump()
    body["id"] = body.pop("run_id")          # DB column is `id`; API field is `run_id`
    body["created_at"] = body["created_at"] or time.time()
    with storage.lock, storage.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT OR REPLACE INTO runner_runs (id,card_id,branch,base,head_sha,pr_url,"
            "pr_number,session_id,status,reason,cost,tokens_in,tokens_out,created_at,"
            "finished_at,log) VALUES (:id,:card_id,:branch,:base,:head_sha,:pr_url,"
            ":pr_number,:session_id,:status,:reason,:cost,:tokens_in,:tokens_out,"
            ":created_at,:finished_at,:log)",
            body,
        )
    return _view(body, bool(user["is_admin"]))


class LaunchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    card_id: int


# In-process guard against a double-click starting two runs before either has written its
# `running` row; the durable half of the guard stays runner_runs' active-run check.
_launch_lock = threading.Lock()
_launching: set[int] = set()


def _run_in_thread(card_id: int, cfg, agent_user) -> None:
    try:
        runner.run_card(card_id, cfg=cfg, board=runner.LocalBoard(agent_user=agent_user))
    except Exception:  # the run row already records RunnerError; this is the safety net
        import logging
        logging.getLogger("zero_magic.runner").exception("in-app agent run crashed: card %s", card_id)
    finally:
        with _launch_lock:
            _launching.discard(card_id)


@router.post("/launch", status_code=status.HTTP_202_ACCEPTED)
def launch_run(payload: LaunchIn, user=Depends(require_user)):
    """Start an agent run from the site (admin only). Returns immediately; the run executes
    on a daemon thread with the in-process LocalBoard — legal because this process already
    owns the SQLite file (single-Uvicorn-worker rule)."""
    card = _card_on_caller_board(payload.card_id, user)
    if not user["is_admin"]:
        raise HTTPException(status_code=403, detail="Only a workspace owner can start an agent run.")
    if card.get("stage") != "Ready":
        raise HTTPException(status_code=409,
                            detail=f"Move the card to Ready first (it is in {card.get('stage')}).")
    try:
        cfg = runner.config()
        agent_user = runner.resolve_agent_user()
    except RunnerError as exc:
        raise HTTPException(status_code=503, detail=f"The agent runner is not configured on this server: {exc}")
    with _launch_lock:
        if payload.card_id in _launching or runner._has_active_run(payload.card_id):
            raise HTTPException(status_code=409, detail="An agent run is already in progress for this card.")
        _launching.add(payload.card_id)
    threading.Thread(target=_run_in_thread, args=(payload.card_id, cfg, agent_user), daemon=True).start()
    return {"card_id": payload.card_id, "status": "running",
            "detail": "Agent started. Watch 'Agent runs' on this card; the PR link appears when it finishes."}


@router.get("/runs")
def list_runs(card_id: int | None = Query(default=None), user=Depends(require_user)):
    with storage.lock, storage.connection() as db:
        if card_id is not None:
            _card_on_caller_board(card_id, user)
            rows = db.execute(
                "SELECT * FROM runner_runs WHERE card_id=? ORDER BY created_at DESC LIMIT 50",
                (card_id,)).fetchall()
        else:
            ids = [c["id"] for c in storage.cards.values()
                   if c.get("board_id") == board_for_write(user)]
            if not ids:
                return {"runs": []}
            marks = ",".join("?" * len(ids))
            rows = db.execute(
                # `marks` is only "?" placeholders; the card ids stay bound parameters.
                f"SELECT * FROM runner_runs WHERE card_id IN ({marks}) "  # nosec B608
                "ORDER BY created_at DESC LIMIT 50", ids).fetchall()
    return {"runs": [_view(dict(r), bool(user["is_admin"])) for r in rows]}


# --- advisory reviewer (Days 42-44) -------------------------------------------
# See docs/specs/reviewer-agent.md. Spending model quota is an owner action
# (like /launch); reading the findings is board-scoped for every member.

class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    card_id: int


_review_lock = threading.Lock()
_reviewing: set[int] = set()


def _review_in_thread(card_id: int, card: dict, user: dict) -> None:
    import logging
    from app import reviewer
    try:
        reviewer.review_card(card, user)
    except reviewer.ReviewError as error:
        logging.getLogger("zero_magic.reviewer").warning(
            "reviewer stopped: card %s (%s): %s", card_id, error.kind, error)
    except Exception:
        logging.getLogger("zero_magic.reviewer").exception(
            "reviewer crashed: card %s", card_id)
    finally:
        with _review_lock:
            _reviewing.discard(card_id)


@router.post("/review", status_code=status.HTTP_202_ACCEPTED)
def start_review(payload: ReviewIn, user=Depends(require_user)):
    """Start one advisory review for a Checks/Validation card (admin only).

    Returns immediately; the review row appears under GET /reviews. It never
    moves the card - a human still decides in the validation screen.
    """
    from app import reviewer
    card = _card_on_caller_board(payload.card_id, user)
    if not user["is_admin"]:
        raise HTTPException(status_code=403, detail="Only a workspace owner can start a review.")
    if card.get("stage") not in ("Checks", "Validation"):
        raise HTTPException(status_code=409,
                            detail=f"Move the card to Checks first (it is in {card.get('stage')}).")
    if reviewer.latest_builder_run(payload.card_id) is None:
        raise HTTPException(status_code=409,
                            detail="This card has no finished agent run with a pull request to review.")
    with _review_lock:
        if payload.card_id in _reviewing:
            raise HTTPException(status_code=409, detail="A review is already running for this card.")
        _reviewing.add(payload.card_id)
    threading.Thread(target=_review_in_thread, args=(payload.card_id, card, user),
                     daemon=True).start()
    return {"card_id": payload.card_id, "status": "running",
            "detail": "Review started. The findings appear here when it finishes."}


@router.get("/reviews")
def list_reviews(card_id: int | None = Query(default=None), user=Depends(require_user)):
    from app import reviewer
    if card_id is not None:
        _card_on_caller_board(card_id, user)
        reviews = reviewer.get_reviews(card_id)
        visible = {card_id}
    else:
        ids = [c["id"] for c in storage.cards.values()
               if c.get("board_id") == board_for_write(user)]
        reviews = reviewer.get_reviews(board_card_ids=ids)
        visible = set(ids)
    with _review_lock:
        reviewing = sorted(_reviewing & visible)
    return {"reviews": reviews, "reviewing": reviewing}
