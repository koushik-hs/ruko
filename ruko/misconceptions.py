"""Match known quadratic mistakes and generate practice problems offline."""

import json
import re
from pathlib import Path
from typing import TypedDict

from sympy import Expr, FiniteSet, Integer, Poly, S, simplify, sqrt

from ruko.checker import (
    _PARSE_ERRORS, auxiliary_text, auxiliary_values, parse_problem, same_values, step_values,
)
from ruko.models import Step, TwinProblem


class Subproblem(TypedDict):
    question: dict[str, str]
    accepted_answer: str


class Misconception(TypedDict):
    tag: str
    title: dict[str, str]
    root_cause: dict[str, str]
    habit: dict[str, str]
    guiding_question: dict[str, str]
    selfcheck_prompt: dict[str, str]
    subproblems: list[Subproblem]


def load_library() -> dict[str, Misconception]:
    entries: list[Misconception] = json.loads(
        Path(__file__).with_name("misconceptions.json").read_text(encoding="utf-8")
    )
    return {entry["tag"]: entry for entry in entries}


def _sign_of_b_dropped(a: Expr, b: Expr, radical: Expr) -> FiniteSet:
    return FiniteSet((b + radical) / (2*a), (b - radical) / (2*a))


def _wrong_discriminants(a: Expr, b: Expr, c: Expr) -> tuple[Expr, ...]:
    # These variants add 4ac or omit a from the second term.
    return b**2 + 4*a*c, b**2 - 4*c


def _wrong_discriminant(a: Expr, b: Expr, c: Expr, text: str) -> list[FiniteSet]:
    candidates = list(_wrong_discriminants(a, b, c))
    # A written radical gives evidence of an arithmetic slip even when the wrong radicand
    # is not a standard formula error. The numerator and denominator still come from a, b, c.
    for radicand in re.findall(r"\bsqrt\s*\(\s*(-?[0-9]{1,8})\s*\)", text):
        candidates.append(Integer(radicand))
    correct = b**2 - 4*a*c
    return [
        FiniteSet((-b + sqrt(d)) / (2*a), (-b - sqrt(d)) / (2*a))
        for d in candidates if d.is_nonnegative is True and simplify(d - correct) != 0
    ]


def _forgot_plus_minus(a: Expr, b: Expr, radical: Expr) -> tuple[FiniteSet, FiniteSet]:
    return FiniteSet((-b + radical) / (2*a)), FiniteSet((-b - radical) / (2*a))


def _divide_only_part_of_numerator(a: Expr, b: Expr, radical: Expr) -> tuple[FiniteSet, FiniteSet]:
    return (
        FiniteSet(-b + radical / (2*a), -b - radical / (2*a)),
        FiniteSet(-b / (2*a) + radical, -b / (2*a) - radical),
    )


def detect(original: Poly, previous_step: Step | None, wrong_step: Step) -> str:
    """Classify the first verifiably wrong step when exactly one pattern fits."""
    if original.degree() != 2:
        return "unknown"
    a, b, c = original.all_coeffs()
    try:
        auxiliary = auxiliary_text(wrong_step, original.gen)
        if auxiliary is not None:
            claims = auxiliary_values(auxiliary, {"a": a, "b": b, "c": c})
            # Coefficient mistakes and conflicting discriminant values are separate cases.
            if any(name != "D" for name, _ in claims):
                return "unknown"
            correct = FiniteSet(b**2 - 4*a*c)
            wrong_values = FiniteSet(*(value for _, value in claims if not same_values(FiniteSet(value), correct)))
            if any(same_values(wrong_values, FiniteSet(d)) for d in _wrong_discriminants(a, b, c)):
                return "wrong_discriminant"
            return "unknown"

        # Predict formula mistakes only on a root-answer line, not on an arbitrary rearrangement.
        text = wrong_step.sympy_text.strip()
        if "=" in text and not re.match(fr"{re.escape(original.gen.name)}\s*=", text):
            return "unknown"
        actual = step_values(wrong_step, original.gen)
    except _PARSE_ERRORS:
        return "unknown"
    if not isinstance(actual, FiniteSet) or any(root.is_real is not True for root in actual):
        return "unknown"

    if previous_step is not None:
        try:
            previous = parse_problem(previous_step.sympy_text)
            # A verified rescaling can change the arithmetic of the formula without changing the roots.
            if previous.monic() == original.monic():
                a, b, c = previous.all_coeffs()
        except _PARSE_ERRORS:
            pass  # An auxiliary line may leave the original as the usable quadratic.

    discriminant = b**2 - 4*a*c
    if discriminant.is_positive is not True:
        return "unknown"  # These root patterns need two distinct real branches.
    radical = sqrt(discriminant)
    candidates = {
        "sign_of_b_dropped": (_sign_of_b_dropped(a, b, radical),),
        "wrong_discriminant": _wrong_discriminant(a, b, c, text),
        "forgot_plus_minus": _forgot_plus_minus(a, b, radical),
        "divide_only_part_of_numerator": _divide_only_part_of_numerator(a, b, radical),
    }
    matches = [tag for tag, sets in candidates.items() if any(same_values(actual, roots) for roots in sets)]
    return matches[0] if len(matches) == 1 else "unknown"


def get_twin(tag: str, original_problem: str) -> TwinProblem:
    """Generate a similar quadratic from small, distinct integer roots."""
    original = parse_problem(original_problem)
    # Positive roots give negative b; a > 1 makes omitting a or dividing only one term visible.
    scale, low, high = {
        "sign_of_b_dropped": (1, 2, 4),
        "wrong_discriminant": (2, 2, 3),
        "forgot_plus_minus": (1, 3, 5),
        "divide_only_part_of_numerator": (2, 3, 4),
    }.get(tag, (1, 1, 2))
    # Three disjoint pairs ensure at least one pair avoids both original roots.
    shift = next(i for i in (0, 3, 6) if original.eval(low + i) != 0 and original.eval(high + i) != 0)
    variable = original.gen
    equation = f"{(scale * (variable - low - shift) * (variable - high - shift)).expand()} = 0"
    return TwinProblem(problem_text=equation.replace("**2", "²").replace("*", ""), problem_sympy=equation)
