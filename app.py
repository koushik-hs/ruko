"""Streamlit controls for the Ruko vision, checker, and tutor APIs."""

from dataclasses import replace
from io import BytesIO

import streamlit as st
from PIL import Image

from ruko import checker, tutor, vision
from ruko.config import DEMO_DIR, Settings, load_settings
from ruko.llm import LLMError
from ruko.models import TutorState
from ruko.ui import components

DEMO_PHOTO = DEMO_DIR / "sign_of_b_dropped.jpg"


def text(english: str, hinglish: str) -> str:
    return hinglish if st.session_state.language == "Hinglish" else english


def clear_diagnosis() -> None:
    st.session_state.update(
        confirmed=False, diagnosis=None, tutor_state=TutorState(language=st.session_state.language),
        chat=[],
    )


def clear_reading() -> None:
    clear_diagnosis()
    st.session_state.update(
        prepared=None, original_ocr=None, edited_reading=None, editor_content=None, read_failed=False,
    )
    st.session_state.reading_id += 1


def select_photo(photo: bytes | None, *, demo: bool = False) -> None:
    st.session_state.update(photo=photo, demo=demo, rotation=0)
    clear_reading()


def upload_changed(key: str) -> None:
    upload = st.session_state[key]
    select_photo(upload.getvalue() if upload is not None else None)


def use_demo() -> None:
    st.session_state.upload_id += 1
    select_photo(DEMO_PHOTO.read_bytes(), demo=True)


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
            state.original_ocr = vision.transcribe_prepared(state.prepared, settings=settings)
    except LLMError:
        state.read_failed = True
        return
    state.read_failed = False


def review_reading(settings: Settings) -> None:
    state = st.session_state
    if state.original_ocr is None:
        if st.button(text("Read photo", "Photo padho"), type="primary"):
            read_photo(settings)
            if state.original_ocr is not None:
                st.rerun()
        if state.read_failed:
            st.warning(text("I couldn't read this photo. Check your Gemini setup or try the demo.",
                            "Photo nahi padh paaya. Gemini setup check karo ya demo try karo."))
            st.button(text("Use demo instead", "Demo use karo"), on_click=use_demo)
        return

    original = state.original_ocr
    default_lines = "\n".join(step.raw_text for step in original.steps)
    draft_equation, draft_lines = state.editor_content or (original.problem_sympy, default_lines)
    st.subheader(text("Did I read this right?", "Kya maine sahi padha?"))
    equation = st.text_input(text("Problem equation", "Problem ki equation"),
                             value=draft_equation, key=f"equation_{state.reading_id}")
    lines = st.text_area(text("Steps, one per line", "Steps, har line par ek"),
                         value=draft_lines, height=135, key=f"steps_{state.reading_id}")
    with st.expander(text("Original photo reading", "Photo ki original reading")):
        st.text(original.problem_text)
        st.text(default_lines)
        st.caption(f"OCR confidence {original.confidence:.0%}")

    if state.editor_content != (equation, lines):
        is_edit = state.editor_content is not None
        clear_diagnosis()
        state.editor_content = (equation, lines)
        state.edited_reading = vision.revise_transcription(
            original, equation, lines.split("\n"),
            trust_boxes=not settings.mock or (state.demo and state.rotation == 0),
        )
        if is_edit:
            state.diagnosis = checker.diagnose(state.edited_reading)

    if st.button(text("Confirm", "Confirm karo"), type="primary", disabled=state.confirmed):
        state.diagnosis = checker.diagnose(state.edited_reading)
        messages, state.tutor_state = tutor.start(state.edited_reading, language=state.language)
        state.confirmed = True
        state.chat = [("assistant", messages)]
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
    state.chat.extend([("user", [reply]), ("assistant", messages)])
    st.rerun()


def tutoring() -> None:
    state = st.session_state
    session = state.tutor_state
    hinglish = state.language == "Hinglish"
    if session.stage == "HINTING":
        st.markdown(components.hint_dots(session.hint_level, hinglish=hinglish), unsafe_allow_html=True)
    for role, messages in state.chat:
        with st.chat_message(role):
            st.markdown(components.chat_bubble(role, messages), unsafe_allow_html=True)
    stars = components.star_chips(session.praise_log, hinglish=hinglish)
    if stars and session.stage != "DONE":
        st.markdown(stars, unsafe_allow_html=True)
    if session.stage == "DONE":
        for index, note in enumerate(session.mistake_notebook):
            with st.container(border=True):
                st.subheader("Mistake Notebook")
                card, download = components.notebook(note, session.praise_log, hinglish=hinglish)
                st.markdown(card, unsafe_allow_html=True)
                st.download_button(text("Download notebook", "Notebook download karo"), data=download,
                                   file_name="ruko-mistake-notebook.txt", mime="text/plain",
                                   key=f"download_note_{index}")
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


def show_progress(slot) -> None:
    state = st.session_state
    session = state.tutor_state
    if state.photo is None:
        current = 0
    elif not state.confirmed or session.stage == "CONFIRM_TRANSCRIPTION":
        current = 1
    elif session.stage == "HINTING" and session.hint_level == 0:
        current = 2
    elif session.stage == "DONE":
        current = 5
    elif session.stage == "TWIN":
        current = 4
    else:
        current = 3
    slot.markdown(components.stepper(current, hinglish=state.language == "Hinglish"),
                  unsafe_allow_html=True)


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
    effects = st.sidebar.toggle("Effects", value=True, key="ruko_effects")
    st.sidebar.button("Reset", on_click=reset)

    settings = load_settings()
    if state.demo:
        settings = replace(settings, mock=True)
    st.sidebar.markdown("**MOCK**" if settings.mock else "**LIVE**")
    if settings.mock and not state.demo and state.photo is not None:
        st.sidebar.caption(text("Mock mode uses the demo reading.", "Mock mode demo reading use karta hai."))

    components.inject_theme()
    components.ghost_trail(enabled=effects, on_upload=state.photo is None)
    if state.photo is None:
        components.hero(text("Wait. Look at this line.", "Ruko. Is line ko dekho."))
    else:
        st.title("रुको")
    progress = st.empty()
    upload_key = f"upload_{state.upload_id}"
    st.file_uploader(text("Upload a photo", "Photo upload karo"), type=["jpg", "jpeg", "png", "webp"],
                     key=upload_key, on_change=upload_changed, args=(upload_key,))
    demos = st.columns(2)
    demos[0].button("Aarav demo", on_click=use_demo)
    demos[1].button("Meena demo", on_click=use_demo)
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
            st.button(text("Use demo instead", "Demo use karo"), on_click=use_demo)
            return

    photo_column, reading_column = st.columns(2)
    with reading_column:
        review_reading(settings)
    with photo_column:
        box = state.tutor_state.focus_bbox if state.confirmed else None
        marked = components.marked_photo(
            state.prepared, box,
            text("Handwriting photo. The red ellipse marks the line to review.",
                 "Handwriting photo. Laal ghera check karne wali line dikhata hai."),
        )
        if marked is not None:
            st.markdown(marked, unsafe_allow_html=True)
        else:
            with Image.open(BytesIO(state.prepared)) as photo:
                st.image(vision.draw_circle(photo, box), use_container_width=True)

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
