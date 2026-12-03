import pytest
from sympy import FiniteSet, Symbol

from ruko.leak_guard import contains_answer_leak

X = Symbol("x", real=True)
ROOTS = FiniteSet(2, 3)
SETUP = "x = (-(-5) ± sqrt(1))/2"


@pytest.mark.parametrize("message", [
    "x = 2", "x = 3", "2, 3", "3, 2.", "roots are 3 and 2",
    "x = 2 is one root", "Jawaab 3 hai", "Roots 3 aur 2 hain",
    "3 ek root hai", "One root is 6/2", "x = 2.0", "x = √4", "x = (4/2)", "x ≈ 3.0", "x = {2}",
    "x equals 3.", "x ki value 2 hai",
    "Guide: check your work. Extra solution: x = 3.",
    f"{SETUP}\nx = 2 and x = 3",
    f"{SETUP} and x = 3",
])
def test_blocks_answer_disclosure(message: str) -> None:
    assert contains_answer_leak(message, X, ROOTS, allowed_setup=SETUP)


@pytest.mark.parametrize("message", [
    "b = -5", "D = 1", "Use the denominator 2.", "Check line 3 again.",
    "b = 2 and D = 3.", "b ka sign check karo.", "What is 4 + 5?",
    "Solve x² - 5x + 6 = 0.", "x = 2²", "Compare x = 2x + 1 with your line.", SETUP,
])
def test_allows_intermediates_and_the_approved_l4_setup(message: str) -> None:
    assert not contains_answer_leak(message, X, ROOTS, allowed_setup=SETUP)
