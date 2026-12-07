from typing import Annotated
from datetime import datetime
from pydantic import AfterValidator, field_validator
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

def require_visible_text(value: str) -> str:
    if not any(c.isprintable() and not c.isspace() for c in value):
        raise ValueError("Text must contain a visible character")
    return value


NonBlankText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
    AfterValidator(require_visible_text),
]


def normalize_due_date(value):
    """Accept an ISO-8601 date or datetime (e.g. `2026-12-12` or
    `2026-12-12T09:00`); blank/null clears the deadline; anything else is a
    422. Stored as-is (the client owns the string it sent) so reads round-trip."""
    if value is None:
        return None
    value = str(value).strip()
    if not value:
        return None
    try:
        datetime.fromisoformat(value)
    except ValueError:
        raise ValueError("Deadline must be an ISO date such as 2026-12-12.")
    return value


class CardCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str | None = Field(default=None, pattern=r"^[0-9a-f-]{36}$")
    title: NonBlankText
    goal: NonBlankText
    acceptance_criteria: list[NonBlankText] = Field(default_factory=list)
    out_of_scope: str = ""
    due_date: str | None = None
    # Optional lightweight work type (UI, Backend, Testing, Docs, Research, Ops
    # or a short custom label). Empty means "let the track record infer it".
    work_type: str = Field(default="", max_length=40)

    @field_validator("due_date", mode="before")
    @classmethod
    def _due(cls, value):
        return normalize_due_date(value)


class CardUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str | None = Field(default=None, pattern=r"^[0-9a-f-]{36}$")
    title: NonBlankText | None = None
    goal: NonBlankText | None = None
    acceptance_criteria: list[NonBlankText] | None = None
    out_of_scope: str | None = None
    due_date: str | None = None
    work_type: str | None = Field(default=None, max_length=40)

    @field_validator("due_date", mode="before")
    @classmethod
    def _due(cls, value):
        return normalize_due_date(value)

    @model_validator(mode="before")
    @classmethod
    def reject_null_values(cls, data):
        if isinstance(data, dict):
            for field, value in data.items():
                # project_id, due_date and work_type are explicitly clearable
                # to null; every other field must send a real value.
                if value is None and field not in ("project_id", "due_date", "work_type"):
                    raise ValueError(f"{field} cannot be null")

        return data
    
from enum import Enum
class CardStage(str, Enum):
    SPEC = "Spec"
    READY = "Ready"
    BUILDING = "Building"
    CHECKS = "Checks"
    VALIDATION = "Validation"
    DONE = "Done"


class CardStageUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: CardStage


class CommentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: NonBlankText = Field(max_length=10000)


class CommentRead(BaseModel):
    id: int
    card_id: int
    author: str
    text: str
    author_id: int | None = None
    created_at: str | None = None
    user_id: int | None = None
    board_id: int | None = None
