"""Transcribe a photo and locate its handwritten steps on the upright image."""

from io import BytesIO

from PIL import Image, ImageDraw, ImageOps
from pydantic import BaseModel, Field, TypeAdapter, ValidationError, field_validator

from ruko.config import Settings, load_settings
from ruko.llm import generate_json
from ruko.models import BoundingBox, Step, StepKind, Transcription
from ruko.notation import normalise

PROMPT = """Transcribe EXACTLY what the student wrote, including mistakes. Never correct, simplify or complete anything. If a character is unclear, keep your best reading and lower confidence.
Copy the problem statement and its equation as written. Preserve handwritten math symbols.
List each line of the student's attempt in reading order, including scratch work and repeated lines.
Use parentheses to represent the visible extent of a fraction bar or radical.
Give each line's raw text, kind, and bounding box [ymin,xmin,ymax,xmax] on a 0–1000 scale.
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
    problem_text: str
    problem_equation: str = Field(description="Verbatim math portion of the problem statement")
    steps: list[_WrittenLine]
    confidence: float = Field(ge=0, le=1)


def _upright_rgb(source: Image.Image) -> Image.Image:
    image = ImageOps.exif_transpose(source)
    # Transparent digital ink needs a paper-colored background when saved as JPEG.
    if image.has_transparency_data:
        ink = image.convert("RGBA")
        image = Image.new("RGB", ink.size, "white")
        image.paste(ink, mask=ink.getchannel("A"))
        return image
    return image.convert("RGB")


def _prepare_image(image_bytes: bytes) -> bytes:
    with Image.open(BytesIO(image_bytes)) as source:
        image = _upright_rgb(source)
        image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
        output = BytesIO()
        image.save(output, format="JPEG", quality=90)
        return output.getvalue()


def transcribe(
    image_bytes: bytes, *, settings: Settings | None = None, cache: bool = True
) -> Transcription:
    settings = settings or load_settings()
    if settings.mock:
        return generate_json(PROMPT, Transcription, mock_fixture="sign_of_b_dropped", settings=settings)

    reading = generate_json(
        PROMPT, _Reading, image=_prepare_image(image_bytes), mime_type="image/jpeg",
        temperature=0, cache=cache, settings=settings,
    )
    return Transcription(
        problem_text=reading.problem_text,
        problem_sympy=normalise(reading.problem_equation),
        confidence=reading.confidence,
        steps=[
            Step(idx=i, raw_text=line.raw_text, sympy_text=normalise(line.raw_text),
                 kind=line.kind, bbox=line.bbox)
            for i, line in enumerate(reading.steps, start=1)
        ],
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
