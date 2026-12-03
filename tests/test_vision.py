import json
import os
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from ruko import llm, vision
from ruko.checker import diagnose
from ruko.config import DEMO_DIR, PROJECT_ROOT, Settings
from ruko.models import Transcription


@pytest.mark.parametrize(("written", "expected"), [
    ("  x = (−5 ± √1) ÷ 2  ", "x = (-5 ± sqrt(1)) / 2"),
    ("D = b² − 4 a c = 25 − 24", "D = b**2 - 4*a*c = 25 - 24"),
    ("(x − 2) (x + 3) = 2 x^2", "(x - 2)*(x + 3) = 2*x**2"),
    ("2√(b² − 4ac) × 0.5x", "2*sqrt(b**2 - 4*a*c) * 0.5*x"),
    ("3x√16 = 12x", "3*x*sqrt(16) = 12*x"),
    ("y(y+1) = 3xy", "y*(y+1) = 3*x*y"),
    ("x = 3 or x = √ 4", "x = 3 or x = sqrt(4)"),
    ("x = 5 + 1 ÷ 2", "x = 5 + 1 / 2"),
    ("x = (−5 +/- √?) ÷", "x = (-5 ± √?) /"),
])
def test_normalise_only_changes_notation(written: str, expected: str) -> None:
    assert vision.normalise(written) == expected
    assert vision.normalise(expected) == expected


def test_mock_transcription_is_the_shared_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RUKO_MOCK", "1")
    monkeypatch.setattr(llm, "_request_json", lambda *args: pytest.fail("Unexpected live call"))
    expected = Transcription.model_validate_json((DEMO_DIR / "sign_of_b_dropped.json").read_bytes())
    assert vision.transcribe(b"mock photo") == expected


def test_transcription_prepares_photo_caches_and_keeps_mistakes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = Image.new("L", (2000, 1000), "white")
    source.paste(0, (0, 0, 1000, 1000))
    orientation = Image.Exif()
    orientation[274] = 6  # Phone stored pixels sideways; left half should become top half.
    photo = BytesIO()
    source.save(photo, format="JPEG", exif=orientation)
    raw_line = "x = (−5 ± √1) ÷ 2"
    calls = []

    def request(prompt, schema, image, mime_type, settings, temperature):
        calls.append(temperature)
        assert prompt.startswith(
            "Transcribe EXACTLY what the student wrote, including mistakes. "
            "Never correct, simplify or complete anything. "
            "If a character is unclear, keep your best reading and lower confidence."
        )
        assert "sympy_text" not in json.dumps(schema.model_json_schema())
        assert temperature == 0
        assert mime_type == "image/jpeg"
        with Image.open(BytesIO(image)) as sent:
            assert (sent.mode, sent.size) == ("RGB", (800, 1600))
            assert sent.getpixel((400, 200))[0] < 10
            assert sent.getpixel((400, 1400))[0] > 245
        return json.dumps({
            "problem_text": "Solve x² − 5x + 6 = 0.",
            "problem_equation": "x² − 5x + 6 = 0",
            "steps": [
                {"raw_text": "x² − 5x + 6 = 0", "kind": "equation", "bbox": [30, 20, 2, 200]},
                {"raw_text": raw_line, "kind": "answer", "bbox": [280, 50, 380, 650]},
            ],
            "confidence": 0.72,
        })

    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(llm, "_request_json", request)
    settings = Settings(gemini_model="test-model", gemini_api_key="unused")
    result = vision.transcribe(photo.getvalue(), settings=settings)
    assert vision.transcribe(photo.getvalue(), settings=settings) == result
    assert calls == [0]
    assert result.problem_sympy == "x**2 - 5*x + 6 = 0"
    assert result.confidence == 0.72
    assert result.steps[0].bbox is None
    assert result.steps[1].idx == 2
    assert result.steps[1].raw_text == raw_line
    assert result.steps[1].bbox == [280, 50, 380, 650]
    assert diagnose(result).misconception_tag == "sign_of_b_dropped"


@pytest.mark.parametrize("box", [None, [], [0, 5, 20], [0, 1, 1001, 40],
                                 [10, 5, 10, 40], [0, 30, 40, 20], [0, "5", 20, 40]])
def test_unusable_box_skips_overlay(box) -> None:
    image = Image.new("RGB", (200, 100), "white")
    assert vision.draw_circle(image, box) is image
    assert vision._WrittenLine(raw_text="2x = 4", kind="equation", bbox=box).bbox is None


def test_draw_circle_uses_oriented_width_and_height_and_padding() -> None:
    image = Image.new("L", (100, 200), "white")
    image.getexif()[274] = 6
    marked = vision.draw_circle(image, [100, 250, 300, 750])
    assert marked.size == (200, 100)
    difference = ImageChops.difference(marked, Image.new("RGB", marked.size, "white"))
    assert difference.getbbox() == (48, 8, 153, 33)
    assert marked.getpixel((100, 8)) == (255, 0, 0)
    assert marked.getpixel((100, 20)) == (255, 255, 255)
    assert image.size == (100, 200)


def test_small_transparent_photo_keeps_size_and_visible_ink() -> None:
    ink = Image.new("RGBA", (80, 40))
    ink.paste((0, 0, 0, 255), (0, 0, 40, 40))
    photo = BytesIO()
    ink.save(photo, format="PNG")
    with Image.open(BytesIO(vision._prepare_image(photo.getvalue()))) as sent:
        assert (sent.size, sent.mode) == ((80, 40), "RGB")
        assert sent.getpixel((10, 10))[0] < 10
        assert sent.getpixel((70, 10))[0] > 245


@pytest.mark.live
@pytest.mark.skipif(os.getenv("RUKO_LIVE_TEST") != "1", reason="Set RUKO_LIVE_TEST=1 to contact Gemini")
def test_live_photo_transcription(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RUKO_MOCK", "0")
    photo = (PROJECT_ROOT / "sample_handwriting.jpg").read_bytes()
    result = vision.transcribe(photo, cache=False)
    assert result.problem_text.strip() and result.problem_sympy.strip()
    assert result.steps and all(step.raw_text.strip() for step in result.steps)
    assert 0 <= result.confidence <= 1
