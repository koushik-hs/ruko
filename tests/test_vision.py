import json
import os
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from ruko import llm, vision
from ruko.checker import diagnose
from ruko.config import DEMO_DIR, Settings
from ruko.models import Transcription


@pytest.mark.parametrize(("written", "expected"), [
    ("  x = (−5 ± √1) ÷ 2  ", "x = (-5 ± sqrt(1)) / 2"),
    ("D = b² − 4 a c = 25 − 24", "D = b**2 - 4*a*c = 25 - 24"),
    ("a = 1, b = −5 c = 6", "a = 1, b = -5, c = 6"),
    ("(x − 2) (x + 3) = 2 x^2", "(x - 2)*(x + 3) = 2*x**2"),
    ("2√(b² − 4ac) × 0.5x", "2*sqrt(b**2 - 4*a*c) * 0.5*x"),
    ("3x√16 = 12x", "3*x*sqrt(16) = 12*x"),
    ("y(y+1) = 3xy", "y*(y+1) = 3*x*y"),
    ("x = 3 or x = √ 4", "x = 3 or x = sqrt(4)"),
    ("x = 5 + 1 ÷ 2", "x = 5 + 1 / 2"),
    (r"x = (-5 \pm \sqrt(1))/2", "x = (-5 ± sqrt(1))/2"),
    (r"x = (-5 q \sqrt(1))/2", "x = (-5*q*sqrt(1))/2"),
    ("x = (−5 +/- √?) ÷", "x = (-5 ± √?) /"),
])
def test_normalise_only_changes_notation(written: str, expected: str) -> None:
    assert vision.normalise(written) == expected
    assert vision.normalise(expected) == expected


def test_mock_transcription_is_the_shared_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RUKO_MOCK", "1")
    monkeypatch.setattr(llm, "_request_json", lambda *args: pytest.fail("Unexpected live call"))
    expected = Transcription.model_validate_json((DEMO_DIR / "sign_of_b_dropped.json").read_bytes())
    assert vision.transcribe((DEMO_DIR / "sign_of_b_dropped.jpg").read_bytes()) == expected


def test_parseable_auxiliary_step_counts_as_work_even_when_calculation_needs_attention():
    reading = Transcription.model_validate_json((DEMO_DIR / "sign_of_b_dropped.json").read_bytes())
    line = reading.steps[0]
    line.raw_text = line.sympy_text = "D = 25 - 24 = 9"
    reading.steps = [line]
    assert vision.usable_attempt(reading)
    line.raw_text = line.sympy_text = "D = ???"
    assert not vision.usable_attempt(reading)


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
            "is_math_attempt": True,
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
    assert vision.transcribe(photo.getvalue(), settings=settings) == result.model_copy(update={"from_cache": True})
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
    with Image.open(BytesIO(vision.prepare_image(photo.getvalue()))) as sent:
        assert (sent.size, sent.mode) == ((80, 40), "RGB")
        assert sent.getpixel((10, 10))[0] < 10
        assert sent.getpixel((70, 10))[0] > 245


@pytest.mark.parametrize(("original", "expected"), [
    ((700, 2100), (533, 1600)), ((2400, 1200), (1600, 800)),
])
def test_prepare_upright_portrait_and_landscape(original, expected) -> None:
    photo = BytesIO()
    Image.new("RGB", original).save(photo, format="PNG")
    with Image.open(BytesIO(vision.prepare_image(photo.getvalue()))) as sent:
        assert sent.size == expected


def _reading(raw_step: str = "x = (−5 ± √1)/2", bbox=None) -> dict:
    return {
        "is_math_attempt": True,
        "problem_text": "x² − 5x + 6 = 0",
        "problem_equation": "x² − 5x + 6 = 0",
        "steps": [{"raw_text": raw_step, "kind": "answer", "bbox": bbox}],
        "confidence": 0.73,
    }


def test_cache_partitions_requests_and_supports_fresh_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []

    def request(*args) -> str:
        calls.append(args)
        return json.dumps(_reading())

    monkeypatch.setattr(llm, "_request_json", request)
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path)
    settings = Settings(gemini_model="test-model", gemini_api_key="unused")
    def jpeg(color: str) -> bytes:
        photo = BytesIO()
        Image.new("RGB", (40, 30), color).save(photo, format="PNG")
        return vision.prepare_image(photo.getvalue())

    first, second = jpeg("white"), jpeg("black")
    vision.transcribe_prepared(first, settings=settings)
    vision.transcribe_prepared(first, settings=settings)
    assert len(calls) == 1
    vision.transcribe_prepared(second, settings=settings)
    vision.transcribe_prepared(first, settings=Settings(gemini_model="other", gemini_api_key="unused"))
    monkeypatch.setattr(vision, "PROMPT", vision.PROMPT + "\nExtra instruction.")
    vision.transcribe_prepared(first, settings=settings)
    monkeypatch.setattr(vision, "NORMALISATION_VERSION", vision.NORMALISATION_VERSION + 1)
    vision.transcribe_prepared(first, settings=settings)
    llm.generate_json(vision.PROMPT, vision._Reading, image=first, mime_type="image/jpeg",
                      settings=settings, cache=True, cache_version=vision.NORMALISATION_VERSION,
                      temperature=0.2)
    assert len(calls) == 6
    vision.transcribe_prepared(first, settings=settings, cache=False)
    assert len(calls) == 7
    with pytest.raises(vision.NoCannedReading, match="No canned reading for this image"):
        vision.transcribe_prepared(first, settings=Settings(mock=True))
    vision.transcribe_prepared(first, settings=settings)
    assert len(calls) == 7


@pytest.mark.parametrize("bad_response", [
    "not JSON", "{}", '{"steps":[],"problem_text":"x=1","problem_equation":"x=1","confidence":0.9}',
    json.dumps({**_reading(), "steps": [{"raw_text": None, "kind": "answer"}]}),
])
def test_incomplete_responses_do_not_poison_vision_cache(
    bad_response: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    replies = iter([bad_response, json.dumps(_reading())])
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(llm, "_request_json", lambda *args: next(replies))
    settings = Settings(gemini_model="test-model", gemini_api_key="unused")
    with pytest.raises(llm.LLMError, match="did not match the schema"):
        vision.transcribe_prepared(b"prepared", settings=settings)
    assert not list(tmp_path.iterdir())
    result = vision.transcribe_prepared(b"prepared", settings=settings)
    assert vision.transcribe_prepared(b"prepared", settings=settings) == result.model_copy(update={"from_cache": True})
    assert result.steps[0].bbox is None
    assert diagnose(result).misconception_tag == "sign_of_b_dropped"


def test_cli_annotates_same_prepared_image_and_reports_uncertainty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    from scripts import try_vision

    photo = tmp_path / "sideways.jpg"
    Image.new("RGB", (100, 200), "white").save(photo)
    original = photo.read_bytes()
    sent = []
    reading = _reading(bbox=[100, 250, 300, 750])

    def request(prompt, schema, image, *args) -> str:
        sent.append(image)
        return json.dumps(reading)

    monkeypatch.setattr(try_vision, "CACHE_DIR", tmp_path / "outputs")
    monkeypatch.setattr(try_vision, "load_settings",
                        lambda: Settings(gemini_model="test-model", gemini_api_key="unused"))
    monkeypatch.setattr(llm, "_request_json", request)
    monkeypatch.setattr("sys.argv", ["try_vision", str(photo), "--rotate", "90", "--no-cache"])
    assert try_vision.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["diagnosis"]["first_wrong_idx"] == 1
    assert report["diagnosis"]["misconception_tag"] == "sign_of_b_dropped"
    assert report["ellipse_drawn"]
    with Image.open(BytesIO(sent[0])) as prepared, Image.open(report["annotated_image"]) as annotated:
        assert annotated.size == prepared.size == (200, 100)
        difference = ImageChops.difference(annotated, prepared)
        assert difference.getbbox() == (48, 8, 153, 33)
        assert annotated.getpixel((100, 8)) == (255, 0, 0)
    assert photo.read_bytes() == original

    reading["steps"].insert(0, {"raw_text": "x = ?", "kind": "equation"})
    assert try_vision.main() == 0
    review = json.loads(capsys.readouterr().out)
    assert review["review_transcription"]
    assert review["diagnosis"]["step_verdicts"] == ["unverified", "wrong"]
    assert review["diagnosis"]["needs_transcription_confirmation"]
    assert review["diagnosis"]["misconception_tag"] == "unknown"
    assert review["annotated_image"] != report["annotated_image"]


@pytest.mark.live
@pytest.mark.skipif(os.getenv("RUKO_LIVE_TEST") != "1", reason="Set RUKO_LIVE_TEST=1 to contact Gemini")
def test_live_photo_transcription(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RUKO_MOCK", "0")
    photo = (DEMO_DIR / "sample_handwriting.jpg").read_bytes()
    result = vision.transcribe_prepared(vision.prepare_image(photo, clockwise=270),
                                        settings=vision.load_settings(), cache=False)
    assert result.problem_text.strip() and result.problem_sympy.strip()
    assert result.steps and all(step.raw_text.strip() for step in result.steps)
    assert 0 <= result.confidence <= 1
