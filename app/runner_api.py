"""Runner API — the board-side surface for agent-runner runs (P4 W1a).

The poll worker is a separate process and must NOT open the SQLite file the server owns,
so it records and lists runs through these endpoints instead (agent Bearer token). Runs
are board-scoped like every other record: you can only write/read a run for a card that
lives on one of your boards. This also surfaces `runner_runs` for the UI (recheck A10 —
the raw run log is a server-side triage field, not returned to ordinary members).
"""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, field_validator

import time

from app import storage
from app.auth import require_user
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
                f"SELECT * FROM runner_runs WHERE card_id IN ({marks}) "
                "ORDER BY created_at DESC LIMIT 50", ids).fetchall()
    return {"runs": [_view(dict(r), bool(user["is_admin"])) for r in rows]}
