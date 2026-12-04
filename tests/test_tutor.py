import pytest
from sympy import S, solveset

from ruko.checker import parse_problem
from ruko.config import DEMO_DIR
from ruko.leak_guard import contains_answer_leak
from ruko.models import MAX_CONFUSION, Step, Transcription, TutorState
from ruko import tutor
from ruko.tutor import handle, start


@pytest.fixture
def attempt() -> Transcription:
    path = DEMO_DIR / "sign_of_b_dropped.json"
    return Transcription.model_validate_json(path.read_bytes())


def inspect_messages(messages: list[str], state: TutorState) -> None:
    assert messages and len(messages) <= 3
    assert all(line and "\n" not in line and len(line) <= 100 for line in messages)
    problem = parse_problem(state.problem_sympy)
    roots = solveset(problem.as_expr(), problem.gen, domain=S.Reals)
    assert all(not contains_answer_leak(line, problem.gen, roots) for line in messages)
    assert "final_answers" not in state.model_dump_json()


def test_two_journeys_share_the_problem_but_get_different_support(attempt: Transcription) -> None:
    def turn(state: TutorState, reply: str) -> tuple[list[str], TutorState]:
        messages, updated = handle(state, reply)
        inspect_messages(messages, updated)
        return messages, updated

    opening, aarav = start(attempt)
    inspect_messages(opening, aarav)
    assert aarav.focus_line == 2
    _, aarav = turn(aarav, "hint")
    assert aarav.hint_level == 1
    messages, aarav = turn(aarav, "x = (5 ± sqrt(1))/2")
    assert aarav.stage == "ASK_WHY"
    assert aarav.confusion_score == 0 and aarav.praise_log == ["correction"]
    assert messages[-1] == "Why do you think this happened?"
    _, aarav = turn(aarav, "I forgot the minus before b.")
    assert aarav.stage == "TWIN"
    _, aarav = turn(aarav, "7 and 5")
    assert aarav.stage == "DONE"
    assert len(aarav.mistake_notebook) == 1
    assert aarav.mistake_notebook[0].why == "I forgot the minus before b."

    opening, meena = start(attempt, language="Hinglish")
    inspect_messages(opening, meena)
    l1, meena = turn(meena, "hint")
    l2, meena = turn(meena, "pata nahi")
    assert (meena.hint_level, meena.confusion_score) == (2, 3)
    l3, meena = turn(meena, "check -2 -> 0")
    assert (meena.hint_level, meena.confusion_score) == (3, 4)
    assert ["dobara" in opening[0], "-b" in l1[0], "original equation" in l2[0], "b kya hai" in l3[0]] == [True] * 4
    assert len(set([opening[0], l1[0], l2[0], l3[0]])) == 4
    _, meena = turn(meena, "b = -5")
    assert meena.hint_level == 3 and meena.confusion_score == 2
    assert meena.praise_log == ["subproblem"]
    _, meena = turn(meena, "x = (5 ± 1)/2")
    _, meena = turn(meena, "Minus sign chhoot gaya.")
    _, meena = turn(meena, "x = 5 aur x = 7")
    assert meena.stage == "DONE"
    assert meena.misconception_tag == aarav.misconception_tag == "sign_of_b_dropped"
    assert meena.problem_sympy == aarav.problem_sympy
    assert (aarav.hint_level, meena.hint_level) == (1, 3)


def test_scores_stay_bounded_and_l4_preserves_the_setup(attempt: Transcription) -> None:
    _, state = start(attempt)
    seen = []
    for reply in ["मुझे नहीं पता", "idk", "x = 8", "x = 16/2"]:
        notes, state = handle(state, reply)
        seen.append((state.hint_level, state.confusion_score))
    assert seen == [(1, 2), (2, 4), (3, 5), (4, 7)]
    setup = "x = (-(-5) ± sqrt(1))/2"
    assert notes == ["Try this setup.", setup, "Now simplify it yourself."]
    notes, state = handle(state, setup)
    assert state.stage == "HINTING" and "correction" not in state.praise_log
    assert setup not in notes
    for _ in range(4):
        _, state = handle(state, "I don't know")
    assert (state.hint_level, state.confusion_score) == (4, MAX_CONFUSION)
    _, state = handle(state, "2, 3")
    assert state.stage == "ASK_WHY" and state.confusion_score == MAX_CONFUSION - 2


def test_verified_sign_and_substitution_stop_escalation(attempt: Transcription) -> None:
    _, state = start(attempt)
    _, state = handle(state, "hint")
    messages, state = handle(state, "b = -5")
    assert "sign" in messages[0]
    assert (state.hint_level, state.confusion_score) == (1, 0)
    _, state = handle(state, "I don't know")
    assert state.hint_level == 2
    _, state = handle(state, "check -2 -> 20")
    assert (state.hint_level, state.confusion_score) == (2, 0)
    assert state.praise_log == ["found_sign", "substitution"]


def test_session_isolation_and_language_switch(attempt: Transcription) -> None:
    _, original = start(attempt)
    _, first = handle(original, "hint")
    _, second = handle(original, "x = 2 or x = 3")
    switched = first.model_copy(update={"language": "Hinglish"})
    messages, switched = handle(switched, "hint")
    assert "original equation" in messages[0]
    assert (switched.hint_level, switched.confusion_score) == (2, 2)
    assert switched.language == "Hinglish"
    assert first.language == "English" and first.hint_level == 1
    assert original.stage == "HINTING" and original.praise_log == []
    assert second.stage == "ASK_WHY" and second.praise_log == ["correction"]


def test_unverified_transcription_and_generic_hint(attempt: Transcription) -> None:
    attempt.steps.append(Step(idx=3, raw_text="x = ?", sympy_text="x = ?", kind="answer"))
    messages, state = start(attempt)
    assert state.stage == "CONFIRM_TRANSCRIPTION" and state.focus_line == 3
    assert messages == ["Please re-check line 3 against the photo."]
    _, state = handle(state, "x = 2 or x = 3")
    assert state.stage == "CONFIRM_TRANSCRIPTION" and not state.praise_log

    attempt.steps.pop()
    attempt.steps[1].sympy_text = "x = 99"
    _, state = start(attempt)
    notes, state = handle(state, "hint")
    assert state.misconception_tag == "unknown"
    assert notes == ["What changed between these two lines?"]
    notes, updated = handle(state, "My pen ran out")
    assert "calculation" in notes[0] and updated.confusion_score == state.confusion_score


def test_twin_requires_the_complete_answer_to_the_twin(attempt: Transcription) -> None:
    _, state = start(attempt)
    _, state = handle(state, "x = 2 or x = 3")
    _, state = handle(state, " ")
    assert state.stage == "ASK_WHY"
    _, state = handle(state, "A student reflection with x = 2 is accepted as written.")
    for reply in [state.twin_problem.problem_sympy, "2, 3", "5", "5 and 8"]:
        messages, state = handle(state, reply)
        inspect_messages(messages, state)
        note, = state.mistake_notebook
        assert state.stage == "TWIN" and not note.practice_solved
    _, state = handle(state, "x = 14/2 or x = sqrt(25)")
    assert state.stage == "DONE" and state.praise_log[-1] == "twin"
    assert state.mistake_notebook == [note.model_copy(update={"practice_solved": True})]
    assert "final_answers" not in state.model_dump()
    assert TutorState.model_validate_json(state.model_dump_json()) == state


def test_twin_messages_protect_twin_roots_and_allow_original_roots(attempt: Transcription, monkeypatch) -> None:
    _, state = start(attempt)
    _, state = handle(state, "2, 3")
    entry = tutor._LIBRARY["sign_of_b_dropped"]
    monkeypatch.setitem(entry["root_cause"], "English", "You already found x = 2 and x = 3.")
    monkeypatch.setitem(entry["habit"], "English", "The practice answer is x = 5.")
    messages, state = handle(state, "I forgot the sign.")
    assert state.stage == "TWIN"
    assert messages[0] == "You already found x = 2 and x = 3."
    assert messages[1] == "Check this line and write your next step."
    assert all("x = 5" not in message for message in messages)


def test_three_unexpected_replies_raise_the_score_and_recognized_reply_resets_streak(
    attempt: Transcription,
) -> None:
    _, state = start(attempt)
    _, state = handle(state, "My pen ran out")
    assert state.unexpected_reply_count == 1
    _, state = handle(state, "hint")
    assert state.unexpected_reply_count == 0
    for count, reply in enumerate(("Is this question 3?", "x = ?"), start=1):
        _, state = handle(state, reply)
        assert state.unexpected_reply_count == count and state.confusion_score == 1
    _, state = handle(state, "Still looking")
    assert (state.unexpected_reply_count, state.confusion_score, state.hint_level) == (0, 2, 2)


def test_auxiliary_mistake_requires_correcting_the_actual_claim(attempt: Transcription) -> None:
    attempt.steps[1] = Step(idx=2, raw_text="D = 49", sympy_text="D = 49", kind="equation")
    _, state = start(attempt)
    assert state.correction_variables == ["D"]
    _, state = handle(state, "x = 2, 3")
    assert state.stage == "HINTING"
    _, state = handle(state, "D = 25 - 24 = 1")
    assert state.stage == "ASK_WHY"


def test_leaking_template_is_replaced_with_safe_guidance(
    attempt: Transcription, monkeypatch: pytest.MonkeyPatch,
) -> None:
    hint = tutor._LIBRARY["sign_of_b_dropped"]["guiding_question"]
    monkeypatch.setitem(hint, "Hinglish", "Pehle x = 2. Phir x = 3.")
    _, state = start(attempt, language="Hinglish")
    messages, state = handle(state, "hint")
    assert messages == ["Yeh line check karo aur agla step likho."]
    inspect_messages(messages, state)
