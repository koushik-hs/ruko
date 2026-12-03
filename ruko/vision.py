"""Transcribe a photo and locate its handwritten steps on the upright image."""

from io import BytesIO
from hashlib import sha256
import re

from PIL import Image, ImageDraw, ImageOps
from pydantic import BaseModel, Field, PrivateAttr, TypeAdapter, ValidationError, field_validator

from ruko.config import Settings, load_settings
from ruko import checker
from ruko.llm import LLMError, generate_json
from ruko.models import BoundingBox, Step, StepKind, Transcription
from ruko.notation import NORMALISATION_VERSION, normalise

PROMPT = """Transcribe EXACTLY what the student wrote, including mistakes. Never correct, simplify or complete anything. If a character is unclear, keep your best reading and lower confidence.
Copy the problem statement and its equation as written. Preserve handwritten math symbols.
If there is no written question, leave both problem fields empty. Copy a, b, c assignments as steps.
Set is_math_attempt to false if the image is not a maths question with a handwritten attempt.
Use empty strings or an empty step list for missing material. Never invent a question or working.
List each line of the student's attempt in reading order, including scratch work and repeated lines.
Use plain text, with no LaTeX commands. Copy a visible plus sign above a minus as ±, and a lone plus sign as +. Copy the sign of each handwritten number independently of what the equation suggests.
Use / for a clearly visible division stroke or fraction bar. Use parentheses to represent the visible extent of a fraction bar or radical.
Give each line's raw text, kind, and bounding box [ymin,xmin,ymax,xmax] on a 0–1000 scale.
Include the entire handwritten line in its box, including both parts of a stacked fraction.
Use null if you cannot locate a line. Give one confidence score from 0 to 1."""

_BOX = TypeAdapter(BoundingBox)


def _usable_box(value: object) -> list[int] | None:
    try:
        return _BOX.validate_python(value, strict=True)
    except ValidationError:
        # A bad location should cost one highlight, not the student's written work.
        return None


class _WrittenLine(BaseModel):
    raw_text: str
    kind: StepKind
    bbox: BoundingBox | None = None

    @field_validator("bbox", mode="before")
    @classmethod
    def discard_bad_box(cls, value: object) -> list[int] | None:
        return _usable_box(value)


class _Reading(BaseModel):
    _from_cache: bool = PrivateAttr(default=False)

    def model_post_init(self, context) -> None:
        self._from_cache = bool(context and context.get("from_cache"))

    is_math_attempt: bool = Field(strict=True)
    problem_text: str
    problem_equation: str = Field(description="Verbatim math portion of the problem statement")
    steps: list[_WrittenLine]
    confidence: float = Field(ge=0, le=1)


MIN_ATTEMPT_CONFIDENCE = 0.60
UNUSABLE_MESSAGE = ("This doesn't look like a maths question with your working. "
                    "Please upload a clear photo of the question and your attempt.")


def usable_attempt(reading: Transcription) -> bool:
    """Check for readable working before producing verdicts or starting a tutor."""
    if not reading.is_math_attempt or reading.confidence < MIN_ATTEMPT_CONFIDENCE:
        return False
    try:
        problem = checker.parse_problem(reading.problem_sympy)
    except checker._PARSE_ERRORS:
        return False
    coefficients = dict(zip("abc", problem.all_coeffs())) if problem.degree() == 2 else {}
    for step in reading.steps:
        try:
            auxiliary = checker.auxiliary_text(step, problem.gen)
            if auxiliary is None:
                checker.step_values(step, problem.gen)
            elif coefficients:
                checker.auxiliary_values(auxiliary, coefficients)
            else:
                continue
            return True
        except checker._PARSE_ERRORS:
            continue
    return False


def _upright_rgb(source: Image.Image) -> Image.Image:
    image = ImageOps.exif_transpose(source)
    # Transparent digital ink needs a paper-colored background when saved as JPEG.
    if image.has_transparency_data:
        ink = image.convert("RGBA")
        image = Image.new("RGB", ink.size, "white")
        image.paste(ink, mask=ink.getchannel("A"))
        return image
    return image.convert("RGB")


def prepare_image(image_bytes: bytes, *, clockwise: int = 0) -> bytes:
    """Encode the exact image shared by Gemini and the photo CLI's overlay."""
    with Image.open(BytesIO(image_bytes)) as source:
        image = _upright_rgb(source)
        if clockwise:
            image = image.rotate(-clockwise, expand=True)
        image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
        output = BytesIO()
        image.save(output, format="JPEG", quality=90)
        return output.getvalue()


class NoCannedReading(LLMError):
    pass


# These fingerprints bind the test data to the prepared pixels, including orientation.
_FIXTURES = {
    "065c377be3cd4ddb2ea6ecc95837ae1713995b600f0211f2b162317650dfb687": "sign_of_b_dropped",
    "8356c0fdc89d0cd83e6ed8fe37746b3091e328fd7256997ffd11792471a2d839": "wrong_discriminant",
    "ffcd100b65eb5f197fd0ef94980eec65312150e2819dbe8e342ddfebc444cf99": "sample_handwriting",
    "fec4285b871129c3f3d7c3e9662a93788201d617eae46fe3b5f5b69797e2b81d": "sample_handwriting",
}


def transcribe(
    image_bytes: bytes, *, settings: Settings | None = None, cache: bool = True, prepared: bool = False
) -> Transcription:
    settings = settings or load_settings()
    jpeg = image_bytes if prepared else prepare_image(image_bytes)
    return transcribe_prepared(jpeg, settings=settings, cache=cache)


def transcribe_prepared(
    jpeg: bytes, *, settings: Settings, cache: bool = True
) -> Transcription:
    """Transcribe a JPEG already returned by prepare_image()."""
    if settings.mock:
        fixture = _FIXTURES.get(sha256(jpeg).hexdigest())
        if fixture is None:
            raise NoCannedReading("No canned reading for this image")
        return generate_json(PROMPT, Transcription, mock_fixture=fixture, settings=settings)
    reading = generate_json(
        PROMPT, _Reading, image=jpeg, mime_type="image/jpeg",
        temperature=0, cache=cache, cache_version=NORMALISATION_VERSION, settings=settings,
    )
    equation = reading.problem_equation.strip()
    reconstructed = False
    if reading.is_math_attempt and not equation and not reading.problem_text.strip():
        for line in reading.steps:
            # Require three explicit numeric assignments on one complete line; never guess a sign.
            parts = normalise(line.raw_text).split(",")
            matches = [re.fullmatch(r"\s*([abc])\s*=\s*([+-]?\d{1,12}(?:\.\d{1,12})?)\s*", p) for p in parts]
            if len(matches) == 3 and all(matches):
                values = {m[1]: m[2] for m in matches}
                if set(values) == set("abc"):
                    a, b, c = (values[k] for k in "abc")
                    equation = f"({a})*x**2 + ({b})*x + ({c}) = 0"
                    reconstructed = True
                    break
    return Transcription(
        from_cache=reading._from_cache, problem_reconstructed=reconstructed,
        is_math_attempt=reading.is_math_attempt,
        problem_text=reading.problem_text,
        problem_sympy=normalise(equation),
        confidence=reading.confidence,
        steps=[
            Step(idx=i, raw_text=line.raw_text, sympy_text=normalise(line.raw_text),
                 kind=line.kind, bbox=line.bbox)
            for i, line in enumerate(reading.steps, start=1)
        ],
    )


def revise_transcription(
    original: Transcription, equation: str, lines: list[str], *, trust_boxes: bool = True,
) -> Transcription:
    """Build an editable reading without altering the original OCR or its geometry."""
    original_lines = [step.raw_text for step in original.steps]
    edited = equation != original.problem_sympy or lines != original_lines
    keep_boxes = trust_boxes and not edited
    steps = []
    for position, line in enumerate(lines):
        old = original.steps[position] if len(lines) == len(original.steps) else None
        if old is not None and line == old.raw_text:
            kind = old.kind
        elif position == len(lines) - 1:
            kind = "answer"
        else:
            kind = "equation" if "=" in line else "expression"
        steps.append(Step(idx=position + 1, raw_text=line, sympy_text=normalise(line), kind=kind,
                          bbox=old.bbox if keep_boxes and old is not None else None))
    return Transcription(
        from_cache=original.from_cache, problem_reconstructed=original.problem_reconstructed,
        is_math_attempt=original.is_math_attempt,
        problem_text=equation if equation != original.problem_sympy else original.problem_text,
        problem_sympy=normalise(equation),
        confidence=original.confidence,
        steps=steps,
    )


def draw_circle(image: Image.Image, bbox: list[int] | None) -> Image.Image:
    box = _usable_box(bbox)
    if box is None:
        return image
    # Gemini saw the EXIF-oriented image. Use that same coordinate frame at full resolution.
    marked = _upright_rgb(image)
    width, height = marked.size
    ymin, xmin, ymax, xmax = box
    pad = max(2, round(min(width, height) * 0.008))
    bounds = (
        max(0, round(xmin * width / 1000) - pad),
        max(0, round(ymin * height / 1000) - pad),
        min(width - 1, round(xmax * width / 1000) + pad),
        min(height - 1, round(ymax * height / 1000) + pad),
    )
    ImageDraw.Draw(marked).ellipse(bounds, outline="red", width=max(2, pad // 2))
    return marked
