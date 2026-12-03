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


def _normalize(text: str) -> str:
    # Accept common handwritten notation as well as the transcription's explicit stars.
    text = text.strip().translate(str.maketrans({"−": "-", "×": "*", "÷": "/"}))
    text = text.replace("²", "**2").replace("^", "**").replace("+/-", "±")
    return re.sub(r"(?<=[\d)])(?=[A-Za-z(])|(?<=\b[A-Za-z])(?=\()", "*", text)


def _expression(text: str, variable: Symbol) -> Expr:
    text = text.strip()
    # Bound input and repeated squaring before doing exact arithmetic on uploaded text.
    if len(text) > 200 or text.count("**") > 5:
        raise ValueError("Expression exceeds the checker scope")

    def read(node: ast.expr) -> Expr:
        # Interpret an allowlist of math nodes so a transcription cannot execute Python.
        match node:
            case ast.Constant(value=value) if type(value) in (int, float):
                literal = ast.get_source_segment(text, node)
                if literal is not None and re.fullmatch(r"\d*\.?\d+|\d+\.", literal):
                    # Exact decimals keep 0.5 and 1/2 equal when comparing roots.
                    return Rational(literal)
            case ast.Name(id=name) if name == variable.name:
                return variable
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

    return read(ast.parse(text, mode="eval").body)


def _equation(text: str, variable: Symbol) -> Expr:
    left, right = text.split("=")
    difference = _expression(left, variable) - _expression(right, variable)
    if Poly(difference, variable).degree() > 2:
        raise ValueError("Only linear and quadratic equations are supported")
    return difference


def _step_values(step: Step, variable: Symbol) -> Set:
    if len(step.sympy_text) > 200:
        raise ValueError("Step exceeds the checker scope")
    text = _normalize(step.sympy_text)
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
                candidate = _expression(branch, variable)
                # A bare formula value can stand for a root. A bare x-expression has no stated relation.
                if candidate.free_symbols or step.kind == "equation":
                    raise ValueError("Expected an equation or a numeric value")
                values = values.union(FiniteSet(candidate))
    return values


def _same_values(first: Set, second: Set) -> bool:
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
    problem = _normalize(transcription.problem_sympy)
    variables = set(re.findall(r"\b[A-Za-z]\b", problem))
    try:
        # A single original unknown anchors comparisons throughout the attempt.
        name, = variables
        variable = Symbol(name, real=True)
        original = _equation(problem, variable)
        roots = solveset(original, variable, domain=S.Reals)
    except _PARSE_ERRORS:
        diagnosis.step_verdicts = ["unverified"] * len(transcription.steps)
        return diagnosis

    if isinstance(roots, FiniteSet):
        diagnosis.final_answers = [str(root) for root in roots]

    previous = roots
    for position, step in enumerate(transcription.steps):
        verdict: StepVerdict = "unverified"
        try:
            values = _step_values(step, variable)
            if position == len(transcription.steps) - 1 and step.kind == "answer":
                # Check the complete final set against the original, even after an unreadable line.
                correct = _same_values(values, roots)
                if correct and isinstance(values, FiniteSet):
                    correct = all(simplify(original.subs(variable, value)) == 0 for value in values)
            else:
                correct = _same_values(values, previous)
            verdict = "ok" if correct else "wrong"
            previous = values
        except _PARSE_ERRORS:
            # An unreadable line leaves the last parseable comparison available.
            pass

        if verdict == "wrong" and diagnosis.first_wrong_idx is None:
            diagnosis.first_wrong_idx = step.idx
        if verdict == "ok" and diagnosis.correct_prefix_count == position:
            diagnosis.correct_prefix_count += 1
        diagnosis.step_verdicts.append(verdict)
    return diagnosis
