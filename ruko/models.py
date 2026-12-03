"""Data contracts shared by vision, the checker, and the tutor."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

Coordinate = Annotated[int, Field(ge=0, le=1000)]
Language = Literal["English", "Hindi", "Hinglish", "Kannada", "Tamil"]
StepVerdict = Literal["ok", "wrong", "unverified"]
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


class Step(BaseModel):
    idx: int = Field(ge=1)
    raw_text: str
    sympy_text: str
    kind: Literal["equation", "expression", "answer"]
    bbox: list[Coordinate] | None = Field(
        default=None,
        min_length=4,
        max_length=4,
        description="[ymin, xmin, ymax, xmax], normalized to 0–1000",
    )

    @field_validator("bbox")
    @classmethod
    def check_box_order(cls, bbox: list[int] | None) -> list[int] | None:
        if bbox is not None:
            ymin, xmin, ymax, xmax = bbox
            if ymin >= ymax or xmin >= xmax:
                raise ValueError("The bounding box must have a positive width and height.")
        return bbox


class Transcription(BaseModel):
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
    what: str
    why: str
    habit: str


class TutorState(BaseModel):
    stage: Stage = "UPLOAD"
    hint_level: int = Field(default=0, ge=0, le=4)
    confusion_score: int = Field(default=0, ge=0)
    praise_log: list[str] = Field(default_factory=list)
    mistake_notebook: list[MistakeNote] = Field(default_factory=list)
    language: Language = "English"
    twin_problem: TwinProblem | None = None
    wrong_reply_count: int = Field(default=0, ge=0)
