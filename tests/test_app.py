import json
from io import BytesIO

from PIL import Image, ImageDraw

import pytest
from streamlit.testing.v1 import AppTest

from ruko import checker, llm, tutor, vision
from ruko.config import DEMO_DIR, PROJECT_ROOT


def button(app: AppTest, label: str):
    return next(widget for widget in app.button if widget.label == label)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("RUKO_MOCK", "1")
    monkeypatch.setattr(llm, "_request_json", lambda *a: pytest.fail("Unexpected network call"))


def open_demo(name: str = "Formula working") -> AppTest:
    app = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=15).run()
    button(app, name).click().run()
    assert not app.exception
    return app


def test_demo_chat_selfcheck_twin_and_notebook(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "")
    app = open_demo()
    assert app.session_state.photo == (DEMO_DIR / "sign_of_b_dropped.jpg").read_bytes()
    assert app.session_state.original_ocr.is_math_attempt
    assert all("MOCK" not in item.value for item in app.sidebar.markdown)
    assert app.subheader[0].value == "Did I read this right?"
    button(app, "Confirm").click().run()

    assert not app.exception
    assert app.session_state.tutor_state.focus_bbox is not None
    assert app.success[0].value == "Step 1 is solid."
    assert any("<ellipse " in item.value for item in app.markdown)
    app.sidebar.toggle[0].set_value(True).run()
    assert app.sidebar.json
    button(app, "Ask for a hint").click().run()
    app.chat_input[0].set_value("pata nahi").run()
    assert app.session_state.tutor_state.hint_level == 2

    next(field for field in app.text_input if field.label == "When x =").set_value("-2")
    next(field for field in app.text_input if field.label == "I get").set_value("0")
    button(app, "Check substitution").click().run()
    assert app.session_state.tutor_state.hint_level == 3
    assert app.session_state.chat[-2] == ("user", ["check -2 -> 0"])

    app.sidebar.selectbox[0].set_value("Hinglish").run()
    assert app.session_state.tutor_state.hint_level == 3
    app.chat_input[0].set_value("b = -5").run()
    app.chat_input[0].set_value("x = (5 ± 1)/2").run()
    app.chat_input[0].set_value("Minus sign chhoot gaya.").run()
    assert app.session_state.tutor_state.stage == "TWIN"
    button(app, "Meri notebook dekho").click().run()
    assert any("Abhi try nahi kiya" in item.value for item in app.markdown)
    button(app, "Lesson par wapas").click().run()
    app.chat_input[0].set_value("5 aur 7").run()
    assert not app.exception
    assert app.session_state.tutor_state.stage == "DONE"
    assert any(heading.value == "Meri Mistake Notebook" for heading in app.subheader)
    assert any("ruko-notebook" in item.value and "Twin solve kiya" in item.value for item in app.markdown)
    button(app, "Reset").click().run()
    assert app.session_state.photo is None and app.session_state.chat == []


def test_edit_clears_confirmation_and_boxes_and_requires_recheck() -> None:
    app = open_demo()
    original = app.session_state.original_ocr.model_dump()
    button(app, "Confirm").click().run()
    button(app, "Ask for a hint").click().run()
    assert app.session_state.tutor_state.hint_level == 1

    app.text_area[0].set_value("x² − 5x + 6 = 0\nx = ?").run()
    assert not app.session_state.confirmed
    assert app.session_state.chat == []
    assert app.session_state.tutor_state.hint_level == 0
    assert app.session_state.diagnosis.step_verdicts == ["ok", "unverified"]
    assert all(line.bbox is None for line in app.session_state.edited_reading.steps)
    assert app.session_state.original_ocr.model_dump() == original
    button(app, "Confirm").click().run()
    assert app.session_state.tutor_state.stage == "CONFIRM_TRANSCRIPTION"
    assert app.warning[0].value == "Please re-check line 2 against the photo."
    assert not app.chat_input

    app.text_area[0].set_value("x² − 5x + 6 = 0\nx = (5 + 1)/2").run()
    assert app.session_state.diagnosis.misconception_tag == "forgot_plus_minus"
    button(app, "Confirm").click().run()
    assert app.session_state.tutor_state.misconception_tag == "forgot_plus_minus"
    assert app.session_state.tutor_state.focus_bbox is None
    assert all("<ellipse " not in item.value for item in app.markdown)
    button(app, "90°").click().run()
    assert not app.exception
    assert app.session_state.rotation == 90 and not app.session_state.confirmed
    assert app.warning[0].value == "No canned reading for this image"
    assert app.session_state.tutor_state.focus_bbox is None


def live_transport(monkeypatch, tmp_path, request):
    monkeypatch.setenv("RUKO_MOCK", "0")
    monkeypatch.setenv("GEMINI_API_KEY", "offline-test-key")
    monkeypatch.setenv("GEMINI_MODEL", "offline-test-model")
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(llm, "_request_json", request)


def response(**changes):
    data = dict(is_math_attempt=True, problem_text="Solve 2x = 8", problem_equation="2x = 8",
                confidence=0.91, steps=[{"kind": "answer", "raw_text": "x = 4"}])
    return json.dumps({**data, **changes})


@pytest.mark.parametrize("changes", [
    {"is_math_attempt": False}, {"steps": []}, {"problem_equation": "shopping list"},
    {"steps": [{"kind": "equation", "raw_text": "???!"}]},
    {"steps": [{"kind": "expression", "raw_text": "  "}]},
    {"confidence": vision.MIN_ATTEMPT_CONFIDENCE - 0.01},
])
def test_unusable_live_reading_stops_before_diagnosis(monkeypatch, tmp_path, changes):
    live_transport(monkeypatch, tmp_path, lambda *args: response(**changes))
    def forbidden(*args, **kwargs):
        pytest.fail("Unusable working entered the diagnosis/tutor pipeline")
    monkeypatch.setattr(checker, "diagnose", forbidden)
    monkeypatch.setattr(tutor, "start", forbidden)
    app = open_demo()
    assert app.warning[0].value == vision.UNUSABLE_MESSAGE
    assert app.get("file_uploader") and not app.chat_input
    assert not app.text_area and not app.caption and app.session_state.diagnosis is None
    assert not any(widget.label == "Confirm" for widget in app.button)


@pytest.mark.parametrize("mode", ["missing_key", "api_error"])
def test_retry_keeps_photo_and_uses_live_transport(monkeypatch, tmp_path, mode):
    images = []
    def request(prompt, schema, image, *args):
        images.append(image)
        if mode == "api_error" and len(images) == 1:
            raise llm.LLMError("sensitive provider detail")
        return response()
    live_transport(monkeypatch, tmp_path, request)
    if mode == "missing_key":
        monkeypatch.setenv("GEMINI_API_KEY", "")
    app = open_demo("Discriminant working")
    assert ".env" in app.warning[0].value and "GEMINI_API_KEY" in app.warning[0].value
    assert "provider detail" not in app.warning[0].value
    assert app.session_state.original_ocr is None and not app.chat_input
    monkeypatch.setenv("GEMINI_API_KEY", "restored-test-key")
    button(app, "Retry").click().run()
    assert not app.exception
    assert app.session_state.original_ocr.problem_sympy == "2*x = 8"
    assert images and all(image == vision.prepare_image((DEMO_DIR / "wrong_discriminant.jpg").read_bytes()) for image in images)


def test_three_demos_send_distinct_oriented_photos_and_share_cache(monkeypatch, tmp_path):
    images = []
    def request(prompt, schema, image, *args):
        images.append(image)
        return response(confidence=(0.60, 0.8175, 0.935)[len(images)-1],
                        steps=[{"kind": "answer", "raw_text": f"x = {len(images)}"}])
    live_transport(monkeypatch, tmp_path, request)
    app = open_demo()
    for label, answer, caption in [
        (None, 1, "60%"), ("Discriminant working", 2, "81.75%"),
        ("Root branches", 3, "93.5%"), ("Formula working", 1, "60% · from earlier reading"),
    ]:
        if label:
            button(app, label).click().run()
        assert not app.exception and app.text_area
        assert app.session_state.original_ocr.steps[0].raw_text == f"x = {answer}"
        assert app.caption[0].value == f"OCR confidence {caption}"
        assert app.session_state.diagnosis is None and not app.session_state.chat
        assert app.session_state.tutor_state.stage == "UPLOAD"
        button(app, "Confirm").click().run()
        assert app.session_state.tutor_state.stage == "HINTING"
        assert app.session_state.diagnosis is not None
    assert images == [vision.prepare_image((DEMO_DIR / name).read_bytes(), clockwise=angle)
                      for name, angle in (("sign_of_b_dropped.jpg", 0), ("wrong_discriminant.jpg", 0),
                                          ("sample_handwriting.jpg", 270))]


def test_missing_question_reconstructed_from_written_coefficients(monkeypatch, tmp_path):
    live_transport(monkeypatch, tmp_path, lambda *args: response(
        problem_text="", problem_equation="", steps=[
            {"kind": "equation", "raw_text": "a = 2, b = −3, c = 1"}]))
    app = open_demo()
    assert app.session_state.original_ocr.problem_reconstructed
    assert app.info[0].value == "The question wasn't in your photo, so I built it from a, b, c. Please check it."
    assert checker.parse_problem(app.text_input[0].value).all_coeffs() == [2, -3, 1]
    app.text_input[0].set_value("x² + x = 0").run()
    assert app.session_state.edited_reading.problem_sympy == "x**2 + x = 0"


@pytest.mark.parametrize(("label", "tag"), [
    ("Formula working", "sign_of_b_dropped"), ("Discriminant working", "wrong_discriminant"),
    ("Root branches", "forgot_plus_minus"),
])
def test_mock_demo_matches_its_own_handwriting(label, tag):
    app = open_demo(label)
    button(app, "Confirm").click().run()
    assert app.session_state.diagnosis.misconception_tag == tag


def test_breadcrumb_rebuilds_each_completed_stage_and_disables_future_steps():
    app = open_demo()
    assert button(app, "Twin").disabled
    assert app.text_input[0].value == "x² − 5x + 6 = 0"
    button(app, "Confirm").click().run()
    button(app, "Ask for a hint").click().run()
    app.chat_input[0].set_value("x = (5 ± 1)/2").run()
    button(app, "See my notebook").click().run()
    assert not app.session_state.tutor_state.mistake_notebook
    app.chat_input[0].set_value("I dropped the sign.").run()
    assert any("Not attempted yet" in item.value for item in app.markdown)
    button(app, "Back to lesson").click().run()
    app.chat_input[0].set_value("5, 7").run()
    assert app.session_state.tutor_state.mistake_notebook
    button(app, "Twin").click().run()
    assert app.session_state.tutor_state.stage == "DONE"
    assert app.session_state.tutor_state.mistake_notebook[0].practice_solved and not button(app, "Notebook").disabled
    button(app, "Think").click().run()
    assert app.session_state.tutor_state.hint_level == 1 and not app.session_state.tutor_state.twin_problem
    button(app, "Find the line").click().run()
    assert app.session_state.tutor_state.hint_level == 0 and len(app.session_state.chat) == 1
    button(app, "Check reading").click().run()
    assert not app.session_state.confirmed and app.session_state.diagnosis is None
    assert not app.session_state.chat and not app.chat_input and app.text_area
    button(app, "Upload").click().run()
    assert not app.exception and app.session_state.photo is None


def test_edit_can_become_unusable_and_recover_without_stale_lesson(monkeypatch):
    app = open_demo()
    button(app, "Confirm").click().run()
    with monkeypatch.context() as patch:
        patch.setattr(checker, "diagnose", lambda *a: pytest.fail("Diagnosed an unusable edit"))
        app.text_area[0].set_value("???").run()
        assert app.warning[0].value == vision.UNUSABLE_MESSAGE
        assert not app.caption and not app.chat_input and app.session_state.diagnosis is None
    app.text_area[0].set_value("x = (−5 ± √1)/2").run()
    button(app, "Confirm").click().run()
    assert not app.exception and app.session_state.tutor_state.misconception_tag == "sign_of_b_dropped"
    assert app.session_state.tutor_state.focus_bbox is None


def test_square_64_photo_unknown_notebook_and_language(monkeypatch, tmp_path):
    photo = Image.new("RGB", (320, 180), "white")
    ImageDraw.Draw(photo).multiline_text((20, 20), "x² = 64\nx = 7", fill="black")
    data = BytesIO()
    photo.save(data, format="PNG")

    def reader(prompt, schema, image, *args):
        assert image == vision.prepare_image(data.getvalue())
        return response(problem_text="x² = 64", problem_equation="x² = 64",
                        steps=[{"kind": "answer", "raw_text": "x = 7"}])

    live_transport(monkeypatch, tmp_path, reader)
    app = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=15).run()
    app.session_state.photo = data.getvalue()
    app.run()
    button(app, "Read photo").click().run()
    button(app, "Confirm").click().run()
    assert app.session_state.tutor_state.misconception_tag == "unknown"
    app.chat_input[0].set_value("x = ±8").run()
    app.chat_input[0].set_value("I guessed.").run()
    before = app.session_state.tutor_state.model_dump()
    button(app, "Notebook").click().run()
    assert any("The cause is unclear" in m.value and "Write one operation per line" in m.value
               for m in app.markdown)
    app.sidebar.selectbox[0].set_value("Hinglish").run()
    assert any("I guessed." in m.value and "Har line par ek operation" in m.value for m in app.markdown)
    button(app, "Lesson par wapas").click().run()
    assert not app.exception
    assert app.session_state.tutor_state.model_dump() == {**before, "language": "Hinglish"}
