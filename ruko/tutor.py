"""Offline tutoring transitions for one student's independent session."""

import hashlib
import re

from sympy import FiniteSet, Poly, S, Set, solveset

from ruko.checker import (
    _expression, _PARSE_ERRORS, auxiliary_text, auxiliary_values, diagnose,
    parse_problem, same_values, step_values,
)
from ruko.leak_guard import contains_answer_leak
from ruko.misconceptions import get_twin, load_library
from ruko.models import MAX_CONFUSION, Language, MistakeNote, Step, Transcription, TutorState
from ruko.notation import normalise

_LIBRARY = load_library()
_UNSURE = (
    "i don't know", "i do not know", "idk", "no idea", "not sure", "pata nahi", "nahi pata",
    "pata nahin", "nahi maloom", "samajh nahi", "पता नहीं", "नहीं पता", "समझ नहीं", "मालूम नहीं",
)
_HINT = re.compile(r"\b(?:hint|madad|help)\b|संकेत|मदद", re.IGNORECASE)
_SAFE = ("Check this line and write your next step.", "Yeh line check karo aur agla step likho.")
_GENERIC_SUBPROBLEM = (
    {"English": "What is 4 + 5?", "Hinglish": "4 + 5 kya hai?"}, "9", None,
)


def _language(state: TutorState) -> str:
    return "Hinglish" if state.language == "Hinglish" else "English"


def _text(state: TutorState, english: str, hinglish: str) -> str:
    return hinglish if _language(state) == "Hinglish" else english


def _entry(state: TutorState):
    return _LIBRARY.get(state.misconception_tag, _LIBRARY["unknown"])


def notebook_note(state: TutorState) -> MistakeNote:
    """Use the current language for library text and keep the student's own reflection."""
    entry = _entry(state)
    language = _language(state)
    wording = {"what": entry["root_cause"][language], "habit": entry["habit"][language]}
    if state.mistake_notebook:
        return state.mistake_notebook[0].model_copy(update=wording)
    return MistakeNote(**wording, why=state.reflection)


def _roots(problem: Poly) -> Set:
    return solveset(problem.as_expr(), problem.gen, domain=S.Reals)


def _number(text: str):
    if len(text) > 200:
        raise ValueError("Reply is too long to check")
    return _expression(normalise(text), {})


def _answer(text: str, problem: Poly, *, roots_only: bool = False) -> Set | None:
    if text.casefold() in {"no real roots", "no real solution", "koi real root nahi"}:
        return S.EmptySet
    if roots_only:
        # A copied problem equation has the same solution set but is not an answer.
        for part in re.split(r",|\s+(?:or|and|aur)\s+", text.strip("{}")):
            if "=" in part:
                label, _, value = part.partition("=")
                if label.strip() != str(problem.gen) or re.search(rf"\b{re.escape(str(problem.gen))}\b", value):
                    return None
        text = re.sub(r"\s+(?:and|aur)\s+", " or ", text)
    try:
        return step_values(Step(idx=1, raw_text=text, sympy_text=text, kind="answer"), problem.gen)
    except _PARSE_ERRORS:
        return None


def _coefficients(problem: Poly) -> dict:
    return dict(zip("abc", problem.all_coeffs())) if problem.degree() == 2 else {}


def _expected_auxiliary(problem: Poly) -> dict:
    coefficients = _coefficients(problem)
    if not coefficients:
        return {}
    a, b, c = (coefficients[name] for name in "abc")
    return {**coefficients, "D": b**2 - 4*a*c}


def _same_number(first, second) -> bool:
    return same_values(FiniteSet(first), FiniteSet(second))


def _signature(reply: str, values: Set | None = None) -> str:
    # The serialized session needs to recognize repeats without storing computed answer sets.
    key = str(values) if values is not None else re.sub(r"\s+", "", normalise(reply))
    return hashlib.sha256(key.encode()).hexdigest()


def _adjust(state: TutorState, delta: int) -> None:
    state.confusion_score = min(MAX_CONFUSION, max(0, state.confusion_score + delta))


def _praise(state: TutorState, event: str, english: str, hinglish: str) -> list[str]:
    if event in state.praise_log:
        return []
    state.praise_log.append(event)
    return [_text(state, english, hinglish)]


def _finish(
    state: TutorState, messages: list[str], problem: Poly | None = None, *, setup: str | None = None,
) -> tuple[list[str], TutorState]:
    if state.stage in {"TWIN", "DONE"} and state.twin_problem is not None:
        problem = parse_problem(state.twin_problem.problem_sympy)
    roots = _roots(problem) if problem is not None else None
    fallback = _text(state, *_SAFE)
    guarded = [
        fallback if (
            len(line) > 100 or len(line.splitlines()) != 1 or
            (problem is not None and roots is not None
             and contains_answer_leak(line, problem.gen, roots, allowed_setup=setup))
        ) else line
        for line in messages
    ]
    return guarded, state


def _review(state: TutorState) -> str:
    if state.focus_line is not None:
        return _text(state, f"Please re-check line {state.focus_line} against the photo.",
                     f"Line {state.focus_line} ko photo se dobara check karo.")
    return _text(state, "Please re-check the transcription against the photo.",
                 "Transcription ko photo se dobara check karo.")


def _subproblem(state: TutorState, problem: Poly) -> tuple[str, str, str | None]:
    item = _entry(state)["subproblems"][0]
    question, answer = item["question"], item["accepted_answer"]
    label = {"sign_of_b_dropped": "b", "wrong_discriminant": "4ac"}.get(state.misconception_tag)
    if any(contains_answer_leak(text, problem.gen, _roots(problem)) for text in question.values()):
        question, answer, label = _GENERIC_SUBPROBLEM
    return question[_language(state)], answer, label


def _setup(state: TutorState, problem: Poly) -> str | None:
    if state.misconception_tag == "unknown" or problem.degree() != 2:
        return None
    coefficients = _expected_auxiliary(problem)
    a, b, c, d = (coefficients[name] for name in ("a", "b", "c", "D"))
    if state.correction_variables == ["D"]:
        return f"D = ({b})**2 - 4*({a})*({c})"
    if state.correction_variables or d.is_negative is not False:
        return None
    return f"{problem.gen} = (-({b}) ± sqrt({d}))/{2*a}"


def _hint(state: TutorState, problem: Poly) -> tuple[list[str], str | None]:
    entry = _entry(state)
    language = _language(state)
    match state.hint_level:
        case 0:
            return [_text(state, "Look at this line again.", "Yeh line dobara dekho.")], None
        case 1:
            return [entry["guiding_question"][language]], None
        case 2:
            return [
                entry["selfcheck_prompt"][language],
                _text(state, "Write it as check value -> result.", "check value -> result format mein likho."),
            ], None
        case 3:
            return [_subproblem(state, problem)[0]], None
        case 4:
            setup = _setup(state, problem)
            if setup is None:
                return [_text(state, "Write the operation you intended on this line.",
                              "Is line par jo operation karna tha, woh likho.")], None
            return [
                _text(state, "Try this setup.", "Yeh setup try karo."),
                setup,
                _text(state, "Now simplify it yourself.", "Ab khud simplify karo."),
            ], setup
    raise ValueError("Invalid hint level")


def start(transcription: Transcription, *, language: Language = "English") -> tuple[list[str], TutorState]:
    """Start from a confirmed or edited transcription and run a fresh diagnosis."""
    state = TutorState(stage="HINTING", problem_sympy=transcription.problem_sympy, language=language)
    diagnosis = diagnose(transcription)
    if not transcription.steps or "unverified" in diagnosis.step_verdicts:
        state.stage = "CONFIRM_TRANSCRIPTION"
        state.focus_line = diagnosis.first_unverified_idx
        return _finish(state, [_review(state)])

    problem = parse_problem(transcription.problem_sympy)
    if diagnosis.first_wrong_idx is None:
        state.stage = "DONE"
        return _finish(state, [_text(state, "Your written steps check out.", "Tumhari likhi hui steps sahi hain.")], problem)

    wrong = transcription.steps[diagnosis.correct_prefix_count]
    state.focus_line, state.focus_bbox = wrong.idx, wrong.bbox
    state.misconception_tag = diagnosis.misconception_tag
    auxiliary = auxiliary_text(wrong, problem.gen)
    if auxiliary is not None:
        expected = _expected_auxiliary(problem)
        claims = auxiliary_values(auxiliary, _coefficients(problem))
        state.correction_variables = sorted({name for name, value in claims if not _same_number(value, expected[name])})
        state.last_wrong_signature = _signature(auxiliary)
    else:
        state.expects_root_step = bool(re.match(rf"\s*{re.escape(str(problem.gen))}\s*=", wrong.sympy_text))
        state.last_wrong_signature = _signature(wrong.sympy_text, step_values(wrong, problem.gen))
    return _finish(state, _hint(state, problem)[0], problem)


def _corrected(state: TutorState, reply: str, problem: Poly, values: Set | None) -> bool | None:
    if not state.correction_variables:
        return None if values is None else same_values(values, _roots(problem))
    expected = _expected_auxiliary(problem)
    try:
        claims = auxiliary_values(reply, _coefficients(problem))
    except _PARSE_ERRORS:
        return None
    return set(state.correction_variables) <= {name for name, _ in claims} and all(
        _same_number(value, expected[name]) for name, value in claims
    )


def _why_prompt(state: TutorState) -> str:
    return _text(state, "Why do you think this happened?", "Tumhe kya lagta hai, yeh kyun hua?")


def _found_sign(state: TutorState, reply: str, problem: Poly) -> bool | None:
    if state.hint_level > 1 or state.misconception_tag != "sign_of_b_dropped":
        return None
    match = re.fullmatch(r"(-?b)\s*=\s*(.+)", reply)
    if match is None:
        return None
    label, value = match.groups()
    b = _coefficients(problem)["b"]
    try:
        return _same_number(_number(value), -b if label == "-b" else b)
    except _PARSE_ERRORS:
        return None


def _advance_hint(state: TutorState, problem: Poly, delta: int):
    _adjust(state, delta)
    score = state.confusion_score
    target = 1 if score < 2 else 2 if score < 4 else 3 if score < 6 else 4
    if state.hint_level < target:
        state.hint_level += 1
        messages, setup = _hint(state, problem)
        return _finish(state, messages, problem, setup=setup)
    prompt = _text(state, "Show me the next calculation you can try.",
                   "Jo agla calculation try kar sakte ho, woh dikhao.")
    return _finish(state, [prompt], problem)


def _unexpected(state: TutorState, problem: Poly, previous_count: int, message: str):
    state.unexpected_reply_count = (previous_count + 1) % 3
    if state.unexpected_reply_count == 0:
        if state.stage == "HINTING":
            return _advance_hint(state, problem, 1)
        _adjust(state, 1)
    return _finish(state, [message], problem)


def _hinting(state: TutorState, reply: str, problem: Poly) -> tuple[list[str], TutorState]:
    previous_count = state.unexpected_reply_count
    state.unexpected_reply_count = 0
    if not reply:
        return _unexpected(state, problem, previous_count, _text(state, *_SAFE))
    words = " ".join(reply.casefold().replace("’", "'").split())
    if any(phrase in words for phrase in _UNSURE):
        return _advance_hint(state, problem, 2)
    if _HINT.search(words):
        return _advance_hint(state, problem, 1)
    found_sign = _found_sign(state, reply, problem)
    understood = found_sign is not None
    if found_sign:
        _adjust(state, -2)
        praise = _praise(state, "found_sign", "You checked the sign of the coefficient.",
                         "Tumne coefficient ka sign check kiya.")
        return _finish(state, praise + [_text(state, "Use that to correct the line.",
                                              "Us sign se line correct karo.")], problem)

    check = re.fullmatch(r"check\s+(.+?)\s*(?:->|→)\s*(.+)", reply, re.IGNORECASE)
    if check:
        try:
            value, result = map(_number, check.groups())
            understood = True
            valid = value.is_real is True and _same_number(problem.eval(value), result)
        except _PARSE_ERRORS:
            valid = False
        if valid:
            _adjust(state, -2)
            praise = _praise(state, "substitution", "You checked a value in the original equation.",
                             "Tumne original equation mein value rakhkar check ki.")
            return _finish(state, praise + [_text(state, "Now write your corrected line.",
                                                  "Ab apni corrected line likho.")], problem)

    if state.hint_level == 3 and not state.subproblem_solved:
        _, expected, label = _subproblem(state, problem)
        answer = reply
        if label and "=" in reply:
            head, answer = reply.split("=", 1)
            if normalise(head) != normalise(label):
                answer = ""
        try:
            answer_value = _number(answer)
            understood = True
            valid = _same_number(answer_value, _number(expected))
        except _PARSE_ERRORS:
            valid = False
        if valid:
            _adjust(state, -2)
            state.subproblem_solved = True
            praise = _praise(
                state, "subproblem",
                "You identified b with its sign." if label == "b" else "You got the small calculation right.",
                "Tumne b ko uske sign ke saath pehchana." if label == "b" else "Tumne chhoti calculation sahi ki.",
            )
            return _finish(state, praise + [_text(state, "Use that in your corrected line.",
                                                  "Us value ko corrected line mein use karo.")], problem)

    setup = _setup(state, problem) if state.hint_level == 4 else None
    if setup and re.sub(r"\s+", "", normalise(reply)) == re.sub(r"\s+", "", normalise(setup)):
        return _finish(state, [_text(state, "Simplify the setup into your own answer.",
                                     "Setup simplify karke apna answer likho.")], problem)
    values = _answer(reply, problem, roots_only=state.expects_root_step)
    corrected = _corrected(state, reply, problem, values)
    if corrected:
        _adjust(state, -2)
        state.stage = "FIXED"
        early = state.hint_level <= 1
        praise = _praise(
            state, "correction",
            "You found the slip and fixed the highlighted line." if early else "Your corrected line checks out.",
            "Tumne slip pakdi aur highlighted line sahi ki." if early else "Tumhari corrected line sahi hai.",
        )
        state.stage = "ASK_WHY"
        return _finish(state, praise + [_why_prompt(state)], problem)

    if corrected is None and values is None and not understood:
        return _unexpected(state, problem, previous_count, _text(
            state, "Write a calculation or ask for a hint.", "Ek calculation likho ya hint maango."
        ))
    state.wrong_reply_count += 1
    signature = _signature(reply, values)
    delta = 2 if signature == state.last_wrong_signature else 1
    state.last_wrong_signature = signature
    return _advance_hint(state, problem, delta)


def handle(state: TutorState, student_reply: str) -> tuple[list[str], TutorState]:
    """Process one reply without mutating the caller's session."""
    state = state.model_copy(deep=True)
    reply = student_reply.strip()
    if state.stage == "CONFIRM_TRANSCRIPTION":
        return _finish(state, [_review(state)])
    if state.problem_sympy is None:
        return _finish(state, [_text(state, "Start with a checked transcription.",
                                     "Pehle transcription check karo.")])
    problem = parse_problem(state.problem_sympy)
    if state.stage == "HINTING":
        return _hinting(state, reply, problem)
    if state.stage in {"FIXED", "ASK_WHY"}:
        state.stage = "ASK_WHY"
        if not reply:
            return _finish(state, [_why_prompt(state)], problem)
        state.reflection = student_reply
        state.stage = "EXPLAIN_AND_HABIT"
    if state.stage == "EXPLAIN_AND_HABIT":
        if not state.mistake_notebook:
            state.mistake_notebook.append(notebook_note(state))
        state.twin_problem = get_twin(state.misconception_tag, state.problem_sympy)
        state.stage = "TWIN"
        entry = _entry(state)
        language = _language(state)
        return _finish(state, [
            entry["root_cause"][language],
            entry["habit"][language],
            _text(state, "Try this next.", "Ab yeh try karo.") + " " + state.twin_problem.problem_text,
        ], problem)
    if state.stage == "TWIN" and state.twin_problem is not None:
        twin = parse_problem(state.twin_problem.problem_sympy)
        values = _answer(reply, twin, roots_only=True)
        prompt = _text(state, "Check every answer in the practice equation.",
                       "Practice equation mein har answer check karo.")
        if values is None:
            return _unexpected(state, problem, state.unexpected_reply_count, prompt)
        state.unexpected_reply_count = 0
        if not same_values(values, _roots(twin)):
            _adjust(state, 1)
            return _finish(state, [prompt], problem)
        _adjust(state, -2)
        if not state.mistake_notebook:  # Sessions saved by older versions can already be at TWIN.
            state.mistake_notebook.append(notebook_note(state))
        state.mistake_notebook[0].practice_solved = True
        state.stage = "DONE"
        return _finish(state, _praise(state, "twin", "You solved the practice equation.",
                                      "Tumne practice equation solve kar li."), problem)
    return _finish(state, [_text(state, "This session is complete.", "Yeh session complete hai.")], problem)
