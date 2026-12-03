"""Small presentation helpers for the Streamlit app."""

from base64 import b64encode
from html import escape
from pathlib import Path

import streamlit as st
from streamlit.components import v1
from pydantic import TypeAdapter, ValidationError

from ruko.models import BoundingBox, Diagnosis, MistakeNote, Step

_HERE = Path(__file__).resolve().parent
_THEME = (_HERE / "theme.css").read_text(encoding="utf-8")
_GHOST = (_HERE / "ghost_cursor.js").read_text(encoding="utf-8")
_BOX = TypeAdapter(BoundingBox)
_PRAISE = {
    "found_sign": ("Checked the coefficient sign", "Coefficient ka sign check kiya"),
    "substitution": ("Verified a substitution", "Substitution check ki"),
    "subproblem": ("Solved the smaller problem", "Chhoti problem solve ki"),
    "correction": ("Fixed the highlighted line", "Highlighted line sahi ki"),
    "twin": ("Solved the twin", "Twin solve kiya"),
}


def inject_theme() -> None:
    st.markdown(f"<style>{_THEME}</style>", unsafe_allow_html=True)


def ghost_trail(*, enabled: bool, on_upload: bool) -> None:
    intensity = 0.0 if not enabled else (1.0 if on_upload else 0.3)
    script = _GHOST.replace("__RUKO_TRAIL_INTENSITY__", str(intensity))
    v1.html(f"<script>{script}</script>", height=0)


def hero(tagline: str) -> None:
    st.markdown(
        f'<header class="ruko-hero"><h1 lang="hi">रुको</h1><p>{escape(tagline)}</p></header>',
        unsafe_allow_html=True,
    )


def stepper(current: int, *, hinglish: bool = False) -> str:
    labels = (
        ("Upload", "Reading check", "Line dekho", "Socho", "Twin", "Notebook")
        if hinglish else ("Upload", "Check reading", "Find the line", "Think", "Twin", "Notebook")
    )
    items = []
    for index, label in enumerate(labels):
        current_attr = ' aria-current="step"' if index == current else ""
        completed = " is-complete" if index < current else ""
        items.append(f'<li class="ruko-step{completed}"{current_attr}>{escape(label)}</li>')
    return '<nav aria-label="Lesson progress"><ol class="ruko-stepper">' + "".join(items) + "</ol></nav>"


def marked_photo(jpeg: bytes, bbox: list[int] | None, alt: str) -> str | None:
    try:
        top, left, bottom, right = _BOX.validate_python(bbox, strict=True)
    except ValidationError:
        return None
    # The SVG and JPEG use the same upright coordinate frame.
    left, right = max(2, left - 20), min(998, right + 20)
    top, bottom = max(2, top - 20), min(998, bottom + 20)
    encoded = b64encode(jpeg).decode("ascii")
    return (
        '<div class="ruko-photo">'
        f'<img src="data:image/jpeg;base64,{encoded}" alt="{escape(alt)}">'
        '<svg viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-hidden="true">'
        f'<ellipse cx="{(left + right) / 2}" cy="{(top + bottom) / 2}" '
        f'rx="{(right - left) / 2}" ry="{(bottom - top) / 2}" pathLength="1" '
        'vector-effect="non-scaling-stroke"></ellipse></svg></div>'
    )


def transcription_lines(steps: list[Step], diagnosis: Diagnosis, focus: int | None, *, hinglish: bool) -> str:
    rows = []
    for position, (step, verdict) in enumerate(zip(steps, diagnosis.step_verdicts)):
        status, icon, label = "", "", ""
        if verdict == "unverified":
            status, icon = "unverified", "?"
            label = "Yeh line check karo" if hinglish else "Please check this"
        elif step.idx == focus:
            status, icon = "focus", "↗"
            label = "Yeh line dekho" if hinglish else "Look at this line"
        elif verdict == "ok" and position < diagnosis.correct_prefix_count:
            status, icon = "solid", "✓"
            label = "Sahi hai" if hinglish else "Solid"
        rows.append(
            f'<li class="ruko-line {status}"><span class="ruko-line-number">{step.idx}</span>'
            f'<span class="ruko-line-text">{escape(step.raw_text)}</span>'
            f'<span class="ruko-line-status"><span aria-hidden="true">{icon}</span> {label}</span></li>'
        )
    return '<ol class="ruko-reading" aria-label="Transcription review">' + "".join(rows) + "</ol>"


def chat_bubble(role: str, messages: list[str]) -> str:
    lines = "".join(f"<p>{escape(message)}</p>" for message in messages)
    variant = "student" if role == "user" else "teacher"
    return f'<div class="ruko-bubble ruko-bubble--{variant}">{lines}</div>'


def hint_dots(level: int, *, hinglish: bool) -> str:
    label = f"Hint {level} / 4" if hinglish else f"Hint {level} of 4"
    dots = "".join(f'<i class="{"filled" if index <= level else ""}"></i>' for index in range(1, 5))
    return f'<div class="ruko-hints"><span>{label}</span><span aria-hidden="true">{dots}</span></div>'


def star_chips(events: list[str], *, hinglish: bool) -> str:
    stars = [
        f'<li><span aria-hidden="true">★</span> {escape(_PRAISE[event][int(hinglish)])}</li>'
        for event in events if event in _PRAISE
    ]
    return '<ul class="ruko-stars" aria-label="Stars earned">' + "".join(stars) + "</ul>" if stars else ""


def notebook(note: MistakeNote, events: list[str], *, hinglish: bool) -> tuple[str, str]:
    labels = ("Kya hua", "Kyun", "Meri aadat") if hinglish else ("What happened", "Why", "My habit")
    fields = list(zip(labels, (note.what, note.why, note.habit)))
    entries = "".join(f"<dt>{label}</dt><dd>{escape(value)}</dd>" for label, value in fields)
    stars = star_chips(events, hinglish=hinglish)
    card = f'<article class="ruko-notebook"><dl>{entries}</dl>{stars}</article>'
    download = "\n\n".join(f"{label}\n{value}" for label, value in fields)
    earned = [_PRAISE[event][int(hinglish)] for event in events if event in _PRAISE]
    if earned:
        heading = "Mile hue stars" if hinglish else "Stars earned"
        download += f"\n\n{heading}\n" + "\n".join(f"★ {label}" for label in earned)
    return card, "Mistake Notebook\n\n" + download + "\n"
