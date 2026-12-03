from pathlib import Path
from typing import Literal

import pytest

from ruko.checker import diagnose
from ruko.config import DEMO_DIR
from ruko.models import Step, Transcription


def step(idx: int, text: str, kind: Literal["equation", "expression", "answer"] = "equation") -> Step:
    return Step(idx=idx, raw_text=text, sympy_text=text, kind=kind)


def attempt(*steps: Step, problem: str = "x² − 5x + 6 = 0") -> Transcription:
    return Transcription(problem_text=problem, problem_sympy=problem, steps=list(steps), confidence=1)


def test_aarav_first_wrong_step_and_private_roots() -> None:
    path = DEMO_DIR / "sign_of_b_dropped.json"
    result = diagnose(Transcription.model_validate_json(path.read_bytes()))

    assert result.first_wrong_idx == 2
    assert result.correct_prefix_count == 1
    assert result.step_verdicts == ["ok", "wrong"]
    assert set(result.final_answers) == {"2", "3"}
    assert "final_answers" not in result.model_dump()
    assert "final_answers" not in repr(result)


def test_correct_factorization_formula_and_reordered_answers() -> None:
    result = diagnose(attempt(
        step(1, "(x - 2)(x - 3) = 0"),
        step(2, "x = (5 ± sqrt(1))/2"),
        step(3, "(5 ∓ 1)/2", "expression"),
        step(4, "x = 3 or x = 2", "answer"),
    ))

    assert result.first_wrong_idx is None
    assert result.correct_prefix_count == 4
    assert result.step_verdicts == ["ok", "ok", "ok", "ok"]


@pytest.mark.parametrize("formula", ["x = (5 ± sqrt(9))/2", "x = (5 + sqrt(1))/2"])
def test_wrong_discriminant_or_missing_root(formula: str) -> None:
    result = diagnose(attempt(step(1, "x² − 5x + 6 = 0"), step(8, formula, "answer")))

    assert result.first_wrong_idx == 8
    assert result.correct_prefix_count == 1
    assert result.step_verdicts == ["ok", "wrong"]


@pytest.mark.parametrize("unreadable", ["x = (5 ± sqrt(?)", "{2, 3"])
def test_unparseable_step_gets_its_own_verdict(unreadable: str) -> None:
    result = diagnose(attempt(
        step(1, "(x - 2)(x - 3) = 0"),
        step(2, unreadable, "answer"),
        step(3, "{3, 2}", "answer"),
    ))

    assert result.first_wrong_idx is None
    assert result.correct_prefix_count == 1
    assert result.step_verdicts == ["ok", "unverified", "ok"]


def test_linear_solution_uses_exact_decimals() -> None:
    result = diagnose(attempt(step(1, "y = 1/2"), step(2, "0.5", "answer"), problem="2y = 1"))

    assert result.first_wrong_idx is None
    assert result.step_verdicts == ["ok", "ok"]


def test_correct_final_answer_keeps_the_earlier_wrong_step() -> None:
    result = diagnose(attempt(step(1, "x = 2"), step(2, "x = 2, 3", "answer")))

    assert result.first_wrong_idx == 1
    assert result.correct_prefix_count == 0
    assert result.step_verdicts == ["wrong", "ok"]


@pytest.mark.parametrize("text", ["x**3 = 8", "x/x = 1", "x = unknown(2)", "x = 1/0"])
def test_unsupported_steps_are_unverified(text: str) -> None:
    result = diagnose(attempt(step(1, text)))

    assert result.step_verdicts == ["unverified"]
    assert result.first_wrong_idx is None


def test_unparseable_original_leaves_all_steps_unverified() -> None:
    result = diagnose(attempt(step(1, "x = 2"), step(2, "3", "answer"), problem="unreadable"))

    assert result.step_verdicts == ["unverified", "unverified"]
    assert result.final_answers == []


def test_two_empty_sets_do_not_recover_the_original_roots() -> None:
    result = diagnose(attempt(
        step(1, "x² - 5x + 6 = 0"),
        step(2, "x² + 1 = 0"),
        step(3, "x² + 4 = 0"),
    ))

    assert result.step_verdicts == ["ok", "wrong", "wrong"]
    assert result.local_equivalence == [True, False, True]
    assert result.first_wrong_idx == 2
    assert result.correct_prefix_count == 1


def test_equivalent_steps_with_no_real_roots_are_valid() -> None:
    result = diagnose(attempt(
        step(1, "x² = -1"),
        step(2, "2x² + 2 = 0"),
        problem="x² + 1 = 0",
    ))

    assert result.step_verdicts == ["ok", "ok"]
    assert result.local_equivalence == [True, True]
    assert result.first_wrong_idx is None
    assert result.correct_prefix_count == 2


def test_coefficients_and_discriminant_chains_use_the_original_equation() -> None:
    result = diagnose(attempt(
        step(1, "a = 1, b = -5, c = 6"),
        step(2, "D = b² - 4ac"),
        step(3, "D = 25 - 24 = 1"),
        step(4, "D = b² - 4ac = 25 - 24"),
        step(5, "x = 2 or x = 3", "answer"),
    ))

    assert result.step_verdicts == ["ok"] * 5
    assert result.local_equivalence == [None, None, None, None, True]
    assert result.first_wrong_idx is None
    assert result.correct_prefix_count == 5


def test_space_separated_coefficient_assignments_preserve_the_real_first_error() -> None:
    result = diagnose(attempt(
        step(1, "a = 1, b = -5 c = 6"),
        step(2, "D = 25 - 24 = 1"),
        step(3, "x = (5 + 1) / 2", "answer"),
    ))
    assert result.step_verdicts == ["ok", "ok", "wrong"]
    assert result.first_wrong_idx == 3
    assert result.misconception_tag == "forgot_plus_minus"


def test_raw_text_exposes_wrong_link_omitted_from_normalized_chain() -> None:
    calculation = Step(
        idx=2, kind="equation", raw_text="D = b² - 4ac = 25 - 20 = 1",
        sympy_text="D = 1",
    )
    result = diagnose(attempt(step(1, "a = 1, b = -5, c = 6"), calculation))

    assert result.step_verdicts == ["ok", "wrong"]
    assert result.first_wrong_idx == 2


def test_wrong_coefficient_is_caught_and_does_not_change_discriminant_context() -> None:
    result = diagnose(attempt(step(1, "a = 1, b = 5, c = 6"), step(2, "D = b² - 4ac")))

    assert result.step_verdicts == ["wrong", "ok"]
    assert result.first_wrong_idx == 1


def test_wrong_discriminant_formula_is_caught() -> None:
    result = diagnose(attempt(step(1, "D = b² + 4ac")))

    assert result.step_verdicts == ["wrong"]
    assert result.first_wrong_idx == 1


def test_unsupported_auxiliary_expression_is_not_silently_dropped() -> None:
    calculation = Step(
        idx=1, kind="equation", raw_text="D = 25 - ? = 1", sympy_text="D = 1",
    )
    result = diagnose(attempt(calculation, step(2, "x = 3 or x = 2", "answer")))

    assert result.step_verdicts == ["unverified", "ok"]
    assert result.needs_transcription_confirmation


@pytest.mark.parametrize("unreadable", ["x = (5 ± sqrt(?)", "x = (5+1) | 2"])
def test_unreadable_step_may_hide_an_earlier_error_than_wrong_final_answer(unreadable: str) -> None:
    result = diagnose(attempt(
        step(1, "(x - 2)(x - 3) = 0"),
        step(4, unreadable),
        step(7, "x = 4", "answer"),
    ))

    assert result.step_verdicts == ["ok", "unverified", "wrong"]
    assert result.local_equivalence == [True, None, None]
    assert result.first_unverified_idx == 4
    assert result.first_wrong_idx == 7
    assert result.correct_prefix_count == 1
    assert result.needs_transcription_confirmation
    assert result.misconception_tag == "unknown"


def test_unreadable_line_after_a_known_error_preserves_the_first_error() -> None:
    result = diagnose(attempt(step(1, "x = 4"), step(2, "x = ?")))

    assert result.step_verdicts == ["wrong", "unverified"]
    assert result.first_wrong_idx == 1
    assert result.first_unverified_idx == 2
    assert not result.needs_transcription_confirmation


def test_rearranged_equation_and_repeated_root() -> None:
    result = diagnose(attempt(
        step(1, "4x = x² + 4"),
        step(2, "(x - 2)² = 0"),
        step(3, "x = 2", "answer"),
        problem="x² - 4x + 4 = 0",
    ))

    assert result.step_verdicts == ["ok", "ok", "ok"]
    assert result.final_answers == ["2"]


def test_one_of_two_distinct_roots_is_incomplete() -> None:
    result = diagnose(attempt(step(1, "x = 2", "answer")))

    assert result.step_verdicts == ["wrong"]
    assert result.first_wrong_idx == 1


@pytest.mark.parametrize(
    ("problem", "changed"), [("x = 2", "x² = 4"), ("x(x - 2) = 0", "x - 2 = 0")],
)
def test_supported_equations_that_add_or_lose_roots_are_wrong(problem: str, changed: str) -> None:
    result = diagnose(attempt(step(1, changed), problem=problem))

    assert result.step_verdicts == ["wrong"]


def test_transcribed_code_is_never_executed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    marker = tmp_path / "executed.txt"
    payload = "x = open('executed.txt', 'w')"

    assert diagnose(attempt(step(1, payload))).step_verdicts == ["unverified"]
    assert not marker.exists()


@pytest.mark.parametrize("text", ["x = 1" + "+1" * 150, "x = 2**1000000", "D = 1 + (lambda: 0)()"])
def test_oversized_or_unsupported_input_returns_a_verdict(text: str) -> None:
    assert diagnose(attempt(step(1, text))).step_verdicts == ["unverified"]
