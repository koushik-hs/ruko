from io import BytesIO

from PIL import Image

from ruko.models import Diagnosis, MistakeNote, Step
from ruko.ui.components import (
    chat_bubble, display_math, hint_dots, marked_photo, notebook, paper_photo, progress_labels,
    transcription_lines,
)


def test_stepper_and_hints_expose_current_progress() -> None:
    assert progress_labels(False) == ("Upload", "Check reading", "Find the line", "Think", "Twin", "Notebook")
    hints = hint_dots(2, hinglish=False)
    assert "Hint 2 of 4" in hints and hints.count("<i ") == 4
    assert hints.count('class="filled"') == 2


def test_overlay_renders_only_a_valid_box() -> None:
    assert marked_photo(b"test", None, "Photo") is None
    assert marked_photo(b"test", [0, 30, 100, 20], "Photo") is None
    preview = marked_photo(b"test", [100, 250, 300, 750], 'Photo "with" mark')
    assert 'viewBox="0 0 1000 1000"' in preview
    assert '<ellipse cx="500.0" cy="200.0" rx="270.0" ry="120.0"' in preview
    assert 'alt="Photo &quot;with&quot; mark"' in preview


def test_transcription_rows_use_plain_feedback_and_escaped_text() -> None:
    steps = [
        Step(idx=i, raw_text=raw, sympy_text=raw, kind="answer")
        for i, raw in enumerate(("x = 0", "<mark>text</mark>", "x = ?"), start=1)
    ]
    diagnosis = Diagnosis(step_verdicts=["ok", "wrong", "unverified"], correct_prefix_count=1)
    rows = transcription_lines(steps, diagnosis, 2, hinglish=False)
    assert all(label in rows for label in ("Solid", "Look at this line", "Please check this"))
    assert "<mark>" not in rows and "&lt;mark&gt;" in rows
    assert "wrong" not in rows and "incorrect" not in rows


def test_chat_and_notebook_escape_student_text_and_preserve_download() -> None:
    reflection = "<img src=x onerror=alert(1)>"
    bubble = chat_bubble("user", [reflection])
    assert "<img" not in bubble and "&lt;img" in bubble
    note = MistakeNote(what="Sign of b", why=reflection, habit="Keep brackets")
    card, download = notebook(note, ["subproblem", "twin"], hinglish=False)
    assert "<img" not in card
    assert "Solved the smaller problem" in card and "Solved the twin" in card
    assert reflection in download and "Keep brackets" in download
    assert '<path ' in card and "★" not in card + download


def test_display_math_typesets_without_evaluating_or_changing_prose() -> None:
    assert display_math("x**2 - 5*x = (-5 +/- sqrt(1))/2") == "x² − 5x = (−5 ± √(1))/2"
    assert display_math("Please re-check line 2.") == "Please re-check line 2."
    assert "√(1)" in chat_bubble("assistant", ["x = (-(-5) ± sqrt(1))/2"])


def test_display_photo_preserves_highlight_coordinates_and_tints_only_the_preview():
    source = Image.new("RGB", (80, 40), "#aa88ee")
    source.paste("#301050", (0, 0, 40, 40))
    photo = BytesIO()
    source.save(photo, format="JPEG")
    original = photo.getvalue()
    with Image.open(BytesIO(paper_photo(original))) as preview:
        assert preview.size == source.size
        for point, expected in [((15, 20), (31, 36, 48)), ((65, 20), (246, 241, 231))]:
            assert max(abs(a-b) for a, b in zip(preview.getpixel(point), expected)) <= 3
    assert photo.getvalue() == original
