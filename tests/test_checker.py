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
