"""Compare the real solution sets of handwritten linear and quadratic steps."""

import ast
import re

from sympy import (
    Expr, FiniteSet, Poly, PolynomialError, Rational, S, Set, Symbol, simplify, solveset, sqrt,
)

from ruko.models import Diagnosis, Step, StepVerdict, Transcription

_PARSE_ERRORS = (
    SyntaxError, ValueError, TypeError, ArithmeticError, PolynomialError,
    NotImplementedError, RecursionError,
)
_AUXILIARY_ASSIGNMENT = re.compile(r"\s*([abcD])\s*=")


def _normalize(text: str) -> str:
    if len(text) > 200:
        raise ValueError("Line exceeds the checker scope")
    # Accept common handwritten notation as well as the transcription's explicit stars.
    text = text.strip().translate(str.maketrans({"−": "-", "×": "*", "÷": "/"}))
    text = text.replace("²", "**2").replace("^", "**").replace("+/-", "±")
    return re.sub(r"(?<=[\d)])(?=[A-Za-z(])|(?<=\b[A-Za-z])(?=\()", "*", text)


def _expression(text: str, names: dict[str, Expr]) -> Expr:
    text = text.strip()
    # Bound input and repeated squaring before doing exact arithmetic on uploaded text.
    if text.count("**") > 5 or "#" in text:
        raise ValueError("Expression exceeds the checker scope")

    def read(node: ast.expr) -> Expr:
        # Interpret an allowlist of math nodes so a transcription cannot execute Python.
        match node:
            case ast.Constant(value=value) if type(value) in (int, float):
                literal = ast.get_source_segment(text, node)
                if literal is not None and re.fullmatch(r"\d*\.?\d+|\d+\.", literal):
                    # Exact decimals keep 0.5 and 1/2 equal when comparing roots.
                    return Rational(literal)
            case ast.Name(id=name) if name in names:
                return names[name]
            case ast.UnaryOp(op=ast.UAdd(), operand=operand):
                return read(operand)
            case ast.UnaryOp(op=ast.USub(), operand=operand):
                return -read(operand)
            case ast.Call(func=ast.Name(id="sqrt"), args=[argument], keywords=[]):
                value = read(argument)
                if not value.free_symbols:
                    return sqrt(value)
            case ast.BinOp(left=left, op=operation, right=right):
                a, b = read(left), read(right)
                if isinstance(operation, ast.Add):
                    return a + b
                if isinstance(operation, ast.Sub):
                    return a - b
                if isinstance(operation, ast.Mult):
                    return a * b
                # Variable denominators can cancel and hide excluded values.
                if isinstance(operation, ast.Div) and not b.free_symbols and b != 0:
                    return a / b
                if isinstance(operation, ast.Pow) and b in (0, 1, 2):
                    return a**b
        raise ValueError("Unsupported mathematical expression")

    tree = ast.parse(text, mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 64:
        raise ValueError("Expression exceeds the checker scope")
    return read(tree.body)


def _equation(text: str, variable: Symbol) -> Expr:
    left, right = text.split("=")
    names = {variable.name: variable}
    difference = _expression(left, names) - _expression(right, names)
    if Poly(difference, variable).degree() > 2:
        raise ValueError("Only linear and quadratic equations are supported")
    return difference


def parse_problem(text: str) -> Poly:
    problem = _normalize(text)
    # A single original unknown anchors comparisons throughout the attempt.
    name, = set(re.findall(r"\b[A-Za-z]\b", problem))
    variable = Symbol(name, real=True)
    polynomial = Poly(_equation(problem, variable), variable)
    if polynomial.degree() not in (1, 2) or not all(
        term.is_real is True for term in polynomial.all_coeffs()
    ):
        raise ValueError("Expected a linear or quadratic equation with real coefficients")
    return polynomial


def step_values(step: Step, variable: Symbol) -> Set:
    # Prefer a fuller equality chain so normalization cannot hide a written claim.
    raw_has_more_equalities = step.raw_text.count("=") > step.sympy_text.count("=")
    text = _normalize(step.raw_text if raw_has_more_equalities else step.sympy_text)
    # Written answer lists and ± both represent alternatives, so take their union.
    if text.startswith("{") and text.endswith("}"):
        text = text[1:-1]
    values = S.EmptySet
    for part in re.split(r",|\s+or\s+", text):
        branches = [part]
        if "±" in part or "∓" in part:
            branches = [
                part.replace("±", "+").replace("∓", "-"),
                part.replace("±", "-").replace("∓", "+"),
            ]
        for branch in branches:
            if "=" in branch:
                values = values.union(solveset(_equation(branch, variable), variable, domain=S.Reals))
            else:
                candidate = _expression(branch, {variable.name: variable})
                # A bare formula value can stand for a root. A bare x-expression has no stated relation.
                if candidate.free_symbols or step.kind == "equation":
                    raise ValueError("Expected an equation or a numeric value")
                values = values.union(FiniteSet(candidate))
    return values


def auxiliary_text(step: Step, variable: Symbol) -> str | None:
    raw = _AUXILIARY_ASSIGNMENT.match(step.raw_text)
    if raw and raw[1] != variable.name:
        return step.raw_text
    normalized = _AUXILIARY_ASSIGNMENT.match(step.sympy_text)
    if normalized and normalized[1] != variable.name:
        if step.raw_text.count("=") > step.sympy_text.count("="):
            return step.raw_text
        return step.sympy_text
    return None


def auxiliary_values(text: str, coefficients: dict[str, Expr]) -> list[tuple[str, Expr]]:
    values = []
    text = re.sub(r"(?<=[abc])(?=[abc])", "*", _normalize(text))
    for assignment in text.split(","):
        name, *links = (part.strip() for part in assignment.split("="))
        if name not in {"a", "b", "c", "D"} or not links:
            raise ValueError("Expected a coefficient or discriminant assignment")
        # Compare every link, and exclude the target so a line such as D = D proves nothing.
        known = {key: value for key, value in coefficients.items() if key != name}
        for link in links:
            values.append((name, _expression(link, known)))
    return values


def _auxiliary_verdict(text: str, coefficients: dict[str, Expr]) -> StepVerdict:
    if not coefficients:
        return "unverified"
    # Use the original coefficients so a mistaken assignment cannot redefine the problem.
    a, b, c = (coefficients[name] for name in "abc")
    expected = {**coefficients, "D": b**2 - 4*a*c}
    correct = all(simplify(value - expected[name]) == 0 for name, value in auxiliary_values(text, coefficients))
    return "ok" if correct else "wrong"


def same_values(first: Set, second: Set) -> bool:
    if first == second:
        return True
    if isinstance(first, FiniteSet) and isinstance(second, FiniteSet):
        # Equivalent exact radicals may have different written forms.
        return len(first) == len(second) and all(
            any(simplify(a - b) == 0 for b in second) for a in first
        )
    return False


def diagnose(transcription: Transcription) -> Diagnosis:
    diagnosis = Diagnosis()
    try:
        polynomial = parse_problem(transcription.problem_sympy)
        variable = polynomial.gen
        original = polynomial.as_expr()
        terms = polynomial.all_coeffs()
        roots = solveset(original, variable, domain=S.Reals)
    except _PARSE_ERRORS:
        diagnosis.step_verdicts = ["unverified"] * len(transcription.steps)
        diagnosis.local_equivalence = [None] * len(transcription.steps)
        if transcription.steps:
            diagnosis.first_unverified_idx = transcription.steps[0].idx
        diagnosis.needs_transcription_confirmation = True
        return diagnosis

    if isinstance(roots, FiniteSet):
        diagnosis.final_answers = [str(root) for root in roots]

    coefficients = dict(zip("abc", terms)) if len(terms) == 3 else {}
    previous: Set | None = roots
    for position, step in enumerate(transcription.steps):
        verdict: StepVerdict = "unverified"
        local_equivalence = None
        try:
            auxiliary = auxiliary_text(step, variable)
            if auxiliary is not None:
                verdict = _auxiliary_verdict(auxiliary, coefficients)
            else:
                values = step_values(step, variable)
                # Adjacent equations can agree after an error. Use the original for the verdict.
                if previous is not None:
                    local_equivalence = same_values(values, previous)
                correct = same_values(values, roots)
                is_final_answer = position == len(transcription.steps) - 1 and step.kind == "answer"
                if correct and is_final_answer and isinstance(values, FiniteSet):
                    # Substitution also verifies each member of a complete final set.
                    correct = all(simplify(original.subs(variable, value)) == 0 for value in values)
                verdict = "ok" if correct else "wrong"
                previous = values
        except _PARSE_ERRORS:
            pass

        if verdict == "unverified":
            # Resume checking against the original, but do not infer equivalence across a gap.
            previous = None
            local_equivalence = None
            if diagnosis.first_unverified_idx is None:
                diagnosis.first_unverified_idx = step.idx
                diagnosis.needs_transcription_confirmation = diagnosis.first_wrong_idx is None
        elif verdict == "wrong" and diagnosis.first_wrong_idx is None:
            diagnosis.first_wrong_idx = step.idx
        if verdict == "ok" and diagnosis.correct_prefix_count == position:
            diagnosis.correct_prefix_count += 1
        diagnosis.step_verdicts.append(verdict)
        diagnosis.local_equivalence.append(local_equivalence)

    if diagnosis.first_wrong_idx is not None and not diagnosis.needs_transcription_confirmation:
        # The classifier reuses the checker, so import it after all verdicts are decided.
        from ruko.misconceptions import detect

        position = diagnosis.correct_prefix_count
        previous_step = transcription.steps[position - 1] if position else None
        diagnosis.misconception_tag = detect(polynomial, previous_step, transcription.steps[position])
    return diagnosis
