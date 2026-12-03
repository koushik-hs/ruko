"""Check student-facing text for common direct disclosures of real roots."""

import re

from sympy import FiniteSet, Set, Symbol

from ruko.checker import _PARSE_ERRORS, same_values, step_values
from ruko.models import Step

# Keep the arithmetic candidate small and let the checker's restricted parser verify it.
_ARITHMETIC = r"(?:sqrt(?=\s*\()|[\d.()+*/^±∓−√²×÷ \t-])+"
_NUMBER = r"[+−-]?(?:\d+(?:\.\d+)?|\.\d+)(?:\s*/\s*[+−-]?\d+(?:\.\d+)?)?"
_SOLUTION = r"(?:roots?|solutions?|answers?|zeros?|jawaa?b|uttar|hal)"


def contains_answer_leak(
    message: str, variable: Symbol, roots: Set, *, allowed_setup: str | None = None,
) -> bool:
    if not isinstance(roots, FiniteSet):
        return False

    def contains_root(candidate: str) -> bool:
        candidate = candidate.strip().rstrip(".,")
        try:
            step = Step(idx=1, raw_text=candidate, sympy_text=candidate, kind="answer")
            values = step_values(step, variable)
        except _PARSE_ERRORS:
            return False
        return isinstance(values, FiniteSet) and any(
            same_values(FiniteSet(value), FiniteSet(root)) for value in values for root in roots
        )

    for line in message.splitlines():
        # Only a whole line chosen by the tutor may be the L4 setup.
        if allowed_setup is not None and line == allowed_setup:
            continue
        name = re.escape(variable.name)
        assignments = re.findall(
            rf"(?<!\w){name}(?:\s*(?:=|≈)\s*|\s+(?:is|equals|(?:ke\s+)?barabar|ki\s+value(?:\s+hai)?)\s+)"
            rf"[\[{{]?({_ARITHMETIC})(?!\w)", line, re.IGNORECASE,
        )
        statements = re.findall(
            rf"\b{_SOLUTION}\s*(?:(?:of\s+{name}\s+)?(?:are|is|hain?|he|hoga)\s*|[:=]\s*)?"
            rf"\s*[\[{{]?({_ARITHMETIC})", line, re.IGNORECASE,
        )
        reversed_statements = re.findall(
            rf"(?<![\w.])({_NUMBER})\s+(?:(?:is|are|ek)\s+)*(?:one\s+|a\s+|the\s+)?{_SOLUTION}\b",
            line, re.IGNORECASE,
        )
        if any(contains_root(value) for value in assignments + statements + reversed_statements):
            return True
        for left, right in re.findall(
            rf"(?<![\w.])({_NUMBER})\s*(?:,|\band\b|\bor\b|\baur\b|\bya\b|&)\s*({_NUMBER})(?!\w|\.\d)",
            line, re.IGNORECASE,
        ):
            if contains_root(left) and contains_root(right):
                return True
        if re.fullmatch(rf"\s*{_NUMBER}\s*[.!]?\s*", line) and contains_root(line.rstrip("! ")):
            return True
    return False
