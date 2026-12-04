"""Streamlit controls for the Ruko vision, checker, and tutor APIs."""

import streamlit as st
from decimal import Decimal
from PIL import Image

from ruko import checker, tutor, vision
from ruko.config import DEMO_DIR, Settings, load_settings
from ruko.models import TutorState
from ruko.ui import components

DEMOS = (
    ("Formula working", "Formula ki working", "sign_of_b_dropped.jpg", 0),
    ("Discriminant working", "Discriminant ki working", "wrong_discriminant.jpg", 0),
    ("Root branches", "Roots ki branches", "sample_handwriting.jpg", 270),
)


def text(english: str, hinglish: str) -> str:
    return hinglish if st.session_state.language == "Hinglish" else english


def clear_diagnosis() -> None:
    st.session_state.update(
        confirmed=False, diagnosis=None, tutor_state=TutorState(language=st.session_state.language),
        chat=[], checkpoints={}, notebook_open=False,
    )


def clear_reading() -> None:
    clear_diagnosis()
    st.session_state.update(
        prepared=None, original_ocr=None, edited_reading=None, editor_content=None, read_failed=False,
        original_usable=False, edited_usable=False,
    )
    st.session_state.reading_id += 1


def select_photo(photo: bytes | None, *, demo: str | None = None, angle: int = 0) -> None:
    st.session_state.update(photo=photo, demo=demo, rotation=angle)
    clear_reading()


def upload_changed(key: str) -> None:
    upload = st.session_state[key]
    select_photo(upload.getvalue() if upload is not None else None)


def use_demo(filename: str, angle: int) -> None:
    st.session_state.upload_id += 1
    select_photo((DEMO_DIR / filename).read_bytes(), demo=filename, angle=angle)


def reset() -> None:
    st.session_state.upload_id += 1
    select_photo(None)


def rotate(angle: int) -> None:
    st.session_state.rotation = angle
    clear_reading()


def read_photo(settings: Settings) -> None:
    state = st.session_state
    try:
        with st.spinner(text("Reading the handwriting…", "Handwriting padh rahe hain…")):
            state.original_ocr = vision.transcribe(state.prepared, prepared=True, settings=settings)
    except vision.NoCannedReading:
        state.read_failed = "no_fixture"
        return
    except Exception:
        # Keep provider/SDK exception text and credentials out of the student interface.
        state.read_failed = True
        return
    state.original_usable = vision.usable_attempt(state.original_ocr)
    state.read_failed = False


def unreadable_notice() -> None:
    st.warning(text(vision.UNUSABLE_MESSAGE,
                    "Is photo mein maths ka sawaal aur tumhari working saaf nahi dikh rahi. Dono ki clear photo upload karo."))


def begin_lesson() -> None:
    state = st.session_state
    state.diagnosis = checker.diagnose(state.edited_reading)
    messages, state.tutor_state = tutor.start(state.edited_reading, language=state.language)
    state.confirmed = True
    state.chat = [("assistant", messages)]


def review_reading(settings: Settings) -> None:
    state = st.session_state
    if state.original_ocr is None:
        if state.read_failed == "no_fixture":
            st.warning("No canned reading for this image")
            return
        if state.read_failed:
            st.warning(text("This photo couldn't be read. In the project's .env file, set GEMINI_API_KEY and GEMINI_MODEL. Check your connection and quota, then retry.",
                            "Photo nahi padh paaye. Project ki .env file mein GEMINI_API_KEY aur GEMINI_MODEL set karo. Connection aur quota check karke retry karo."))
            request = st.button(text("Retry", "Dobara try karo"), type="primary")
        else:
            request = bool(state.demo) or st.button(text("Read photo", "Photo padho"), type="primary")
        if request:
            read_photo(settings)
            st.rerun()
        return
    if not state.original_usable:
        unreadable_notice()
        return

    original = state.original_ocr
    shown_equation = components.display_math(original.problem_sympy)
    shown_lines = [components.display_math(step.raw_text) for step in original.steps]
    draft_equation, draft_lines = state.editor_content or (shown_equation, "\n".join(shown_lines))
    st.subheader(text("Did I read this right?", "Kya maine sahi padha?"))
    if original.problem_reconstructed:
        st.info(text("The question wasn't in your photo, so I built it from a, b, c. Please check it.",
                     "Photo mein sawaal nahi tha. Maine a, b, c se banaya hai. Please check karo."))
    equation = st.text_input(text("Problem equation", "Problem ki equation"),
                             value=draft_equation, key=f"equation_{state.reading_id}")
    lines = st.text_area(text("Steps, one per line", "Steps, har line par ek"),
                         value=draft_lines, height=135, key=f"steps_{state.reading_id}")
    if state.editor_content != (equation, lines):
        is_edit = state.editor_content is not None
        clear_diagnosis()
        state.editor_content = (equation, lines)
        # Typesetting for display alone is not an edit and must preserve original line boxes.
        entered = lines.split("\n")
        raw_lines = [s.raw_text for s in original.steps] if entered == shown_lines else entered
        state.edited_reading = vision.revise_transcription(
            original, original.problem_sympy if equation == shown_equation else equation, raw_lines,
        )
        state.edited_usable = vision.usable_attempt(state.edited_reading)
        if is_edit and state.edited_usable:
            state.diagnosis = checker.diagnose(state.edited_reading)
    if not state.edited_usable:
        unreadable_notice()
        return

    with st.expander(text("Original photo reading", "Photo ki original reading")):
        st.text(components.display_math(original.problem_text))
        st.text("\n".join(shown_lines))
    percent = (Decimal(str(original.confidence)) * 100).normalize()
    source = text(" · from earlier reading", " · pehle ki reading se") if original.from_cache else ""
    st.caption(f"OCR confidence {percent:f}%{source}")

    if st.button(text("Confirm", "Confirm karo"), type="primary", disabled=state.confirmed):
        begin_lesson()
        st.rerun()

    if not state.confirmed:
        return
    if state.tutor_state.stage == "CONFIRM_TRANSCRIPTION":
        for message in state.chat[0][1]:
            st.warning(message)
        st.markdown(components.transcription_lines(
            state.edited_reading.steps, state.diagnosis, None, hinglish=state.language == "Hinglish",
        ), unsafe_allow_html=True)
        return
    diagnosis = state.diagnosis
    if diagnosis.correct_prefix_count:
        count = diagnosis.correct_prefix_count
        summary = text(
            "Step 1 is solid." if count == 1 else f"Steps 1–{count} are solid.",
            "Step 1 sahi hai." if count == 1 else f"Steps 1–{count} sahi hain.",
        )
        st.success(summary)
    st.markdown(components.transcription_lines(
        state.edited_reading.steps, diagnosis, state.tutor_state.focus_line,
        hinglish=state.language == "Hinglish",
    ), unsafe_allow_html=True)


def submit_reply(reply: str) -> None:
    state = st.session_state
    messages, state.tutor_state = tutor.handle(state.tutor_state, reply)
    if state.tutor_state.stage == "DONE" and state.tutor_state.mistake_notebook:
        state.notebook_open = True
    state.chat.extend([("user", [reply]), ("assistant", messages)])
    st.rerun()


def tutoring() -> None:
    state = st.session_state
    session = state.tutor_state
    hinglish = state.language == "Hinglish"
    if session.stage == "HINTING":
        st.markdown(components.hint_dots(session.hint_level, hinglish=hinglish), unsafe_allow_html=True)
    for role, messages in state.chat:
        st.markdown(components.chat_bubble(role, messages), unsafe_allow_html=True)
    notes = components.praise_notes(session.praise_log, hinglish=hinglish)
    if notes and session.stage != "DONE":
        st.markdown(notes, unsafe_allow_html=True)
    if session.stage in {"FIXED", "ASK_WHY"} or session.mistake_notebook:
        st.button(text("See my notebook", "Meri notebook dekho"), on_click=set_notebook, args=(True,))
    if session.stage == "DONE":
        return
    if session.stage == "HINTING" and session.hint_level == 2:
        with st.form("self_check", clear_on_submit=True):
            left, right = st.columns(2)
            value = left.text_input(text("When x =", "Jab x ="))
            result = right.text_input(text("I get", "Mujhe milta hai"))
            send = st.form_submit_button(text("Check substitution", "Substitution check karo"))
        if send:
            if value.strip() and result.strip():
                submit_reply(f"check {value.strip()} -> {result.strip()}")
            st.info(text("Enter both a value and a result.", "Value aur result dono likho."))
    if session.stage == "HINTING" and st.button(text("Ask for a hint", "Hint maango")):
        submit_reply("hint")
    reply = st.chat_input(text("Write your next step", "Apna agla step likho"))
    if reply:
        submit_reply(reply)


def set_notebook(opened: bool) -> None:
    st.session_state.notebook_open = opened


def notebook_page() -> None:
    session = st.session_state.tutor_state
    st.subheader(text("Mistake Notebook", "Meri Mistake Notebook"))
    st.button(text("Back to lesson", "Lesson par wapas"), on_click=set_notebook, args=(False,))
    if not session.mistake_notebook:
        st.write(text("Why do you think this happened?", "Tumhe kya lagta hai, aisa kyun hua?"))
        if reply := st.chat_input(text("Add your reflection", "Apni wajah likho")):
            submit_reply(reply)
        return
    card, download = components.notebook(tutor.notebook_note(session), session.praise_log,
                                         hinglish=session.language == "Hinglish")
    st.markdown(card, unsafe_allow_html=True)
    st.download_button(text("Download notebook", "Notebook download karo"), data=download,
                       file_name="ruko-mistake-notebook.txt", mime="text/plain")


def revisit(index: int) -> None:
    state = st.session_state
    if index == 0:
        reset()
        return
    if index == 1:
        clear_diagnosis()
        return
    # Rebuild from the confirmed reading and just the replies needed to enter this stage.
    # This discards later hints, praise and notebook entries without bypassing verification.
    boundary = state.checkpoints[index]
    replies = [messages[0] for role, messages in state.chat[:boundary] if role == "user"]
    earlier = {i: end for i, end in state.checkpoints.items() if i < index}
    clear_diagnosis()
    begin_lesson()
    for reply in replies:
        messages, state.tutor_state = tutor.handle(state.tutor_state, reply)
        state.chat.extend([("user", [reply]), ("assistant", messages)])
    state.checkpoints = earlier


def show_progress(slot) -> None:
    state = st.session_state
    session = state.tutor_state
    if state.photo is None:
        current = 0
    elif not state.confirmed or session.stage == "CONFIRM_TRANSCRIPTION":
        current = 1
    elif session.stage == "HINTING" and session.hint_level == 0:
        current = 2
    elif state.get("notebook_open", False) and session.mistake_notebook:
        current = 5
    elif session.stage == "TWIN" or (session.stage == "DONE" and session.mistake_notebook):
        current = 4
    else:
        current = 3
    state.checkpoints.setdefault(current, len(state.chat))
    with slot.container(key="breadcrumb", horizontal=True, gap="small", vertical_alignment="center"):
        for index, label in enumerate(components.progress_labels(state.language == "Hinglish")):
            if index == current:
                st.markdown(f'<span class="current-step" aria-current="step">{label}</span>',
                            unsafe_allow_html=True)
            else:
                if index == 5:
                    st.button(label, key="progress_5", type="tertiary", disabled=not session.mistake_notebook,
                              on_click=set_notebook, args=(True,))
                    continue
                available = index < current and (index < 2 or index in state.checkpoints)
                if state.get("notebook_open", False):
                    # The active lesson breadcrumb is a return link, never a replay.
                    destination = 4 if session.stage in {"TWIN", "DONE"} else 3
                    st.button(label, key=f"progress_{index}", type="tertiary", disabled=index != destination,
                              on_click=set_notebook, args=(False,))
                    continue
                st.button(label, key=f"progress_{index}", type="tertiary", disabled=not available,
                          on_click=revisit, args=(index,))


def photo_controls() -> None:
    state = st.session_state
    key = f"upload_{state.upload_id}"
    if state.photo is None:
        upload, examples = st.columns([1.2, 1], gap="large")
    else:
        upload = st.container()
        examples = st.expander(text("Practice photos", "Practice ki photos"))
    with upload:
        if state.photo is None:
            st.subheader(text("Your photo", "Tumhari photo"))
            st.write(text("Include the question and your handwritten steps.",
                          "Sawaal aur apne handwritten steps ek saath dikhao."))
        st.file_uploader(text("Upload a photo", "Photo upload karo"), type=["jpg", "jpeg", "png", "webp"],
                         key=key, on_change=upload_changed, args=(key,))
    with examples:
        if state.photo is None:
            st.subheader(text("Practice photos", "Practice ki photos"))
            with st.container(key="practice_preview"):
                st.image(components.paper_photo((DEMO_DIR / DEMOS[0][2]).read_bytes()), width="stretch")
        with st.container(horizontal=True, gap="small"):
            for english, hinglish, name, angle in DEMOS:
                st.button(text(english, hinglish), on_click=use_demo, args=(name, angle))


def main() -> None:
    st.set_page_config(page_title="Ruko", layout="wide")
    state = st.session_state
    if "tutor_state" not in state:
        state.update(language="English", upload_id=0, reading_id=0)
        select_photo(None)
    st.sidebar.selectbox("Language", ("English", "Hinglish"), key="language")
    if state.tutor_state.language != state.language:
        state.tutor_state = state.tutor_state.model_copy(update={"language": state.language})
    teacher = st.sidebar.toggle("Teacher view")
    st.sidebar.button("Reset", on_click=reset)

    settings = load_settings()
    components.inject_theme()
    if state.photo is None:
        components.hero(text("Wait. Look at this line.", "Ruko. Is line ko dekho."))
    else:
        st.title("रुको")
    progress = st.empty()
    if state.get("notebook_open", False):
        show_progress(progress)
        notebook_page()
        return
    photo_controls()
    if state.photo is None:
        show_progress(progress)
        return

    with st.container(key="ruko_rotation"):
        rotations = st.columns(4)
        for column, angle in zip(rotations, (0, 90, 180, 270)):
            column.button(f"{angle}°", key=f"rotate_{angle}", disabled=angle == state.rotation,
                          on_click=rotate, args=(angle,))
    if state.prepared is None:
        try:
            state.prepared = vision.prepare_image(state.photo, clockwise=state.rotation)
        except (OSError, ValueError, Image.DecompressionBombError):
            show_progress(progress)
            st.warning(text("I couldn't open this photo.", "Photo nahi khul paaya."))
            return

    photo_column, reading_column = st.columns(2)
    with reading_column:
        review_reading(settings)
    with photo_column:
        box = state.tutor_state.focus_bbox if state.confirmed else None
        paper = components.paper_photo(state.prepared)
        marked = components.marked_photo(
            paper, box,
            text("Handwriting photo. The red ellipse marks the line to review.",
                 "Handwriting photo. Laal ghera check karne wali line dikhata hai."),
        )
        if marked is not None:
            st.markdown(marked, unsafe_allow_html=True)
        else:
            st.image(paper, width="stretch")

    show_progress(progress)
    if teacher and state.confirmed:
        st.sidebar.caption("SymPy verdicts")
        st.sidebar.json(state.diagnosis.model_dump(), expanded=False)
        st.sidebar.write(f"Misconception {state.tutor_state.misconception_tag}")
        st.sidebar.write(f"Confusion score {state.tutor_state.confusion_score}")
        st.sidebar.write(f"Hint level L{state.tutor_state.hint_level}")
    if state.confirmed and state.tutor_state.stage != "CONFIRM_TRANSCRIPTION":
        tutoring()


if __name__ == "__main__":
    main()
