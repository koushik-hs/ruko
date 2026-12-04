"""Data contracts shared by vision, the checker, and the tutor."""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

Coordinate = Annotated[int, Field(ge=0, le=1000)]
StepKind = Literal["equation", "expression", "answer"]
Language = Literal["English", "Hindi", "Hinglish", "Kannada", "Tamil"]
StepVerdict = Literal["ok", "wrong", "unverified"]
MAX_CONFUSION = 8
Stage = Literal[
    "UPLOAD",
    "CONFIRM_TRANSCRIPTION",
    "HINTING",
    "FIXED",
    "ASK_WHY",
    "EXPLAIN_AND_HABIT",
    "TWIN",
    "DONE",
]


def _check_box_order(bbox: list[int]) -> list[int]:
    ymin, xmin, ymax, xmax = bbox
    if ymin >= ymax or xmin >= xmax:
        raise ValueError("The bounding box must have a positive width and height.")
    return bbox


BoundingBox = Annotated[
    list[Coordinate],
    Field(min_length=4, max_length=4, description="[ymin, xmin, ymax, xmax], normalized to 0–1000"),
    AfterValidator(_check_box_order),
]


class Step(BaseModel):
    idx: int = Field(ge=1)
    raw_text: str
    sympy_text: str
    kind: StepKind
    bbox: BoundingBox | None = None


class Transcription(BaseModel):
    from_cache: bool = False
    problem_reconstructed: bool = False
    # Older stored transcriptions predate the photo guard. Live OCR requires an explicit flag.
    is_math_attempt: bool = True
    problem_text: str
    problem_sympy: str
    steps: list[Step]
    confidence: float = Field(ge=0, le=1)


class Diagnosis(BaseModel):
    first_wrong_idx: int | None = None
    first_unverified_idx: int | None = None
    needs_transcription_confirmation: bool = False
    correct_prefix_count: int = Field(default=0, ge=0)
    # Match transcription order so each line has a verdict even if labels repeat.
    step_verdicts: list[StepVerdict] = Field(default_factory=list)
    # Auxiliary or unreadable lines have no local root-set comparison.
    local_equivalence: list[bool | None] = Field(default_factory=list)
    misconception_tag: str = "unknown"
    # Tutor code can read these fields explicitly. Ordinary serialization omits them.
    final_answers: list[str] = Field(default_factory=list, exclude=True, repr=False)
    expected_step_text: str | None = Field(default=None, exclude=True, repr=False)


class TwinProblem(BaseModel):
    problem_text: str
    problem_sympy: str


class MistakeNote(BaseModel):
    practice_solved: bool = False
    what: str
    why: str
    habit: str


class TutorState(BaseModel):
    stage: Stage = "UPLOAD"
    hint_level: int = Field(default=0, ge=0, le=4)
    confusion_score: int = Field(default=0, ge=0, le=MAX_CONFUSION)
    praise_log: list[str] = Field(default_factory=list)
    mistake_notebook: list[MistakeNote] = Field(default_factory=list)
    language: Language = "English"
    twin_problem: TwinProblem | None = None
    wrong_reply_count: int = Field(default=0, ge=0)
    unexpected_reply_count: int = Field(default=0, ge=0, le=2)
    problem_sympy: str | None = None
    focus_line: int | None = None
    focus_bbox: BoundingBox | None = None
    misconception_tag: str = "unknown"
    correction_variables: list[str] = Field(default_factory=list)
    expects_root_step: bool = False
    last_wrong_signature: str | None = None
    subproblem_solved: bool = False
    reflection: str = ""
