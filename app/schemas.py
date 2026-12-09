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

# --- shared text rules ------------------------------------------------------
# Code points that Unicode reports as printable (or that `str.isspace()`
# ignores) but that render as nothing: fillers, zero-width joiners/separators,
# bidi controls, the braille blank and the combining grapheme joiner. A title
# made only of these used to pass `isprintable()` and create an unreadable card.
INVISIBLE_CODE_POINTS = frozenset({
    0x00AD,  # soft hyphen
    0x034F,  # combining grapheme joiner
    0x061C,  # Arabic letter mark
    0x115F, 0x1160,  # Hangul choseong / jungseong filler
    0x17B4, 0x17B5,  # Khmer vowel inherent AQ / AA
    0x180B, 0x180C, 0x180D, 0x180E,  # Mongolian selectors / vowel separator
    0x200B, 0x200C, 0x200D,  # zero-width space / non-joiner / joiner
    0x200E, 0x200F,  # left-to-right / right-to-left mark
    0x202A, 0x202B, 0x202C, 0x202D, 0x202E,  # bidi embedding/override
    0x2060, 0x2061, 0x2062, 0x2063, 0x2064,  # word joiner + invisible operators
    0x2066, 0x2067, 0x2068, 0x2069,  # bidi isolates
    0x2800,  # braille pattern blank
    0x3164,  # Hangul filler
    0xFEFF,  # BOM / zero-width no-break space
    0xFFA0,  # halfwidth Hangul filler
})

# Arabic yeh/kaf -> Persian forms. One table, shared with search normalisation,
# so "ياسمن" and "یاسمن" are the same directory person instead of two rows.
ARABIC_TO_PERSIAN = {0x064A: "\u06cc", 0x0643: "\u06a9"}


def reject_surrogates(value: str) -> str:
    """Refuse lone UTF-16 surrogates (``\\ud800``) as ordinary bad input.

    JSON can carry them, but UTF-8 (and therefore SQLite) cannot encode them:
    left unchecked they surface as a 500 from the storage layer. A10 says a
    malformed request is a 422, never an internal error.
    """
    if any(0xD800 <= ord(character) <= 0xDFFF for character in value):
        raise ValueError("Text contains an unsupported character.")
    return value


def require_visible_text(value: str) -> str:
    reject_surrogates(value)
    if not any(
        character.isprintable()
        and not character.isspace()
        and ord(character) not in INVISIBLE_CODE_POINTS
        for character in value
    ):
        raise ValueError("Text must contain a visible character")
    return value


def fold_persian(value: str) -> str:
    """Fold Arabic yeh/kaf to their Persian forms (BUG-4, name normalisation)."""
    return value.translate(ARABIC_TO_PERSIAN)


NonBlankText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
    AfterValidator(require_visible_text),
]

# A free-text field that may be empty but must still be encodable (surrogates).
SafeText = Annotated[str, AfterValidator(reject_surrogates)]

# One short line (a skill, a label): visible and length-capped per item. The
# list cap alone let a single skill be a 100 KB string (BUG-11).
ShortText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=60),
    AfterValidator(require_visible_text),
]

# Person names additionally fold the Arabic/Persian letter pairs (BUG-4).
PersonName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
    AfterValidator(require_visible_text),
    AfterValidator(fold_persian),
]

# One acceptance criterion: only the list used to be capped, so a single item
# could carry an unbounded blob (BUG-2).
Criterion = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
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
    title: NonBlankText = Field(max_length=200)
    goal: NonBlankText = Field(max_length=2000)
    acceptance_criteria: list[Criterion] = Field(default_factory=list, max_length=12)
    out_of_scope: SafeText = Field(default="", max_length=1500)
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
    title: NonBlankText | None = Field(default=None, max_length=200)
    goal: NonBlankText | None = Field(default=None, max_length=2000)
    acceptance_criteria: list[Criterion] | None = Field(default=None, max_length=12)
    out_of_scope: SafeText | None = Field(default=None, max_length=1500)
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
