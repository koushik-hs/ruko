from typing import Literal

import pytest

from ruko.checker import diagnose, parse_problem
from ruko.config import DEMO_DIR
from ruko.misconceptions import get_twin, load_library
from ruko.models import Step, Transcription

PROBLEM = "x² - 5x + 6 = 0"
TAGS = (
    "sign_of_b_dropped", "wrong_discriminant", "forgot_plus_minus",
    "divide_only_part_of_numerator", "unknown",
)


def attempt(
    previous: str, wrong: str, *, problem: str = PROBLEM,
    kind: Literal["equation", "answer"] = "answer",
) -> Transcription:
    return Transcription(problem_text=problem, problem_sympy=problem, confidence=1, steps=[
        Step(idx=1, raw_text=previous, sympy_text=previous, kind="equation"),
        Step(idx=2, raw_text=wrong, sympy_text=wrong, kind=kind),
    ])


def test_shared_aarav_meena_demo_preserves_transcription_and_targets_the_same_mistake() -> None:
    fixture_path = DEMO_DIR / "sign_of_b_dropped.json"
    fixture = fixture_path.read_bytes()
    transcription = Transcription.model_validate_json(fixture)
    original = transcription.model_copy(deep=True)

    result = diagnose(transcription)
    assert result.first_wrong_idx == 2
    assert result.step_verdicts == ["ok", "wrong"]
    assert result.correct_prefix_count == 1
    assert result.misconception_tag != "unknown"
    assert result.misconception_tag == "sign_of_b_dropped"

    twin = get_twin(result.misconception_tag, transcription.problem_sympy)
    polynomial = parse_problem(twin.problem_sympy)
    a, b, c = polynomial.all_coeffs()
    assert b < 0
    assert all(str(root) not in result.final_answers for root in polynomial.real_roots())

    # Repeating the same mistake on the twin should reproduce the diagnosis.
    wrong_twin_step = f"{polynomial.gen} = ({b} ± sqrt({b**2 - 4*a*c}))/({2*a})"
    twin_attempt = attempt(twin.problem_sympy, wrong_twin_step, problem=twin.problem_sympy)
    assert diagnose(twin_attempt).misconception_tag == result.misconception_tag
    assert transcription == original
    assert fixture_path.read_bytes() == fixture


@pytest.mark.parametrize(("wrong", "tag"), [
    ("x = (5 ± sqrt(9))/2", "wrong_discriminant"),
    ("x = (5 + sqrt(1))/2", "forgot_plus_minus"),
    ("x = 5 ± sqrt(1)/2", "divide_only_part_of_numerator"),
    ("x = -12", "unknown"),
])
def test_canned_wrong_solutions(wrong: str, tag: str) -> None:
    result = diagnose(attempt(PROBLEM, wrong))

    assert result.step_verdicts == ["ok", "wrong"]
    assert result.misconception_tag == tag


def test_discriminant_assignment_uses_all_written_links() -> None:
    transcription = attempt("a = 1, b = -5, c = 6", "D = b² + 4ac = 49", kind="equation")
    transcription.steps[-1].sympy_text = "D = 49"

    assert diagnose(transcription).misconception_tag == "wrong_discriminant"


def test_prediction_uses_the_previous_quadratic_scale() -> None:
    result = diagnose(attempt("2x² - 10x + 12 = 0", "x = 10 ± sqrt(4)/4"))

    assert result.misconception_tag == "divide_only_part_of_numerator"


@pytest.mark.parametrize(("previous", "wrong", "problem"), [
    ("unreadable", "x = (-5 ± sqrt(1))/2", PROBLEM),
    (PROBLEM, "x² + 5x + 6 = 0", PROBLEM),
    (PROBLEM, "x² + 1 = 0", PROBLEM),
    # Both a missing division and an incorrect discriminant predict these same two values.
    ("x² - 10x + 15 = 0", "x = 5 ± sqrt(40)", "x² - 10x + 15 = 0"),
])
def test_limited_or_ambiguous_evidence_stays_unknown(previous: str, wrong: str, problem: str) -> None:
    result = diagnose(attempt(previous, wrong, problem=problem))

    assert result.first_wrong_idx == 2
    assert result.misconception_tag == "unknown"


@pytest.mark.parametrize("tag", TAGS)
def test_twins_have_two_different_integer_roots(tag: str) -> None:
    original = parse_problem(PROBLEM)
    twin = get_twin(tag, PROBLEM)
    polynomial = parse_problem(twin.problem_sympy)
    roots = polynomial.real_roots()

    assert polynomial.degree() == 2
    assert len(set(roots)) == 2
    assert all(root.is_Integer and original.eval(root) != 0 for root in roots)
    assert parse_problem(twin.problem_text) == polynomial
    assert get_twin(tag, PROBLEM) == twin
    if tag == "sign_of_b_dropped":
        assert polynomial.all_coeffs()[1] < 0
    if tag in {"wrong_discriminant", "divide_only_part_of_numerator"}:
        assert polynomial.LC() > 1


def test_twin_search_avoids_roots_in_both_first_pairs() -> None:
    original = "y² - 7y + 10 = 0"
    twin = parse_problem(get_twin("sign_of_b_dropped", original).problem_sympy)

    assert {str(root) for root in twin.real_roots()} == {"8", "10"}
    assert twin.gen.name == "y"


def test_library_has_short_bilingual_copy_and_answers() -> None:
    library = load_library()

    assert set(library) == set(TAGS)
    for tag, entry in library.items():
        assert entry["tag"] == tag
        localized = [entry[field] for field in ("title", "root_cause", "habit", "guiding_question", "selfcheck_prompt")]
        assert entry["subproblems"]
        for subproblem in entry["subproblems"]:
            assert subproblem["accepted_answer"]
            localized.append(subproblem["question"])
        for text in localized:
            assert set(text) == {"English", "Hinglish"}
            assert all(value.strip() and len(value.splitlines()) <= 2 for value in text.values())
