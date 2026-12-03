from streamlit.testing.v1 import AppTest

from ruko.config import DEMO_DIR, PROJECT_ROOT, Settings
from ruko.llm import LLMError


def button(app: AppTest, label: str):
    return next(widget for widget in app.button if widget.label == label)


def open_demo(name: str = "Aarav") -> AppTest:
    app = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=15).run()
    button(app, f"{name} demo").click().run()
    assert not app.exception
    return app


def test_demo_chat_selfcheck_twin_and_notebook(monkeypatch) -> None:
    monkeypatch.setenv("RUKO_MOCK", "0")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    app = open_demo("Meena")
    assert app.session_state.photo == (DEMO_DIR / "sign_of_b_dropped.jpg").read_bytes()
    assert app.session_state.original_ocr is None
    assert any(item.value == "**MOCK**" for item in app.sidebar.markdown)
    button(app, "Read photo").click().run()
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
    app.chat_input[0].set_value("5 aur 7").run()
    assert not app.exception
    assert app.session_state.tutor_state.stage == "DONE"
    assert any(heading.value == "Mistake Notebook" for heading in app.subheader)
    assert any("ruko-notebook" in item.value and "Twin solve kiya" in item.value for item in app.markdown)
    button(app, "Reset").click().run()
    assert app.session_state.photo is None and app.session_state.chat == []


def test_edit_clears_confirmation_and_boxes_and_requires_recheck() -> None:
    app = open_demo()
    button(app, "Read photo").click().run()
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
    assert app.session_state.rotation == 90 and app.session_state.original_ocr is None


def test_photo_read_error_can_switch_to_shared_demo(monkeypatch) -> None:
    from ruko import vision

    monkeypatch.setenv("RUKO_MOCK", "0")
    real_reading = vision.transcribe_prepared

    def read(image: bytes, *, settings: Settings):
        if not settings.mock:
            raise LLMError("Gemini unavailable")
        return real_reading(image, settings=settings)

    monkeypatch.setattr(vision, "transcribe_prepared", read)
    app = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=15).run()
    # Set the uploaded bytes directly so this runs on versions without a file-uploader test widget.
    app.session_state.photo = (DEMO_DIR / "wrong_discriminant.jpg").read_bytes()
    app.run()
    button(app, "Read photo").click().run()
    assert app.warning
    button(app, "Use demo instead").click().run()
    button(app, "Read photo").click().run()
    assert not app.exception
    assert app.session_state.original_ocr.steps[-1].sympy_text == "x = (-5 ± sqrt(1))/2"
