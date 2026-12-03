"""Translate handwritten notation without evaluating or repairing the math."""

import re

NORMALISATION_VERSION = 3  # Increment when changes affect transcription normalization.


def normalise(text: str) -> str:
    text = text.strip().translate(str.maketrans({"−": "-", "×": "*", "÷": "/", "²": "**2", "^": "**"}))
    if re.match(r"[abc]\s*=", text):
        # A fresh coefficient label and equals sign can separate assignments without a comma.
        text = re.sub(r"(?<=[\d)])\s+(?=[abc]\s*=)", ", ", text)
    # The checker expands this marker into two ordinary SymPy expressions.
    text = text.replace("+/-", "±")
    text = re.sub(r"\\pm\b", "±", text)
    text = re.sub(r"\\mp\b", "∓", text)
    text = re.sub(r"\\sqrt\b", "√", text)
    # Keep a variable beside a radical from merging into a name such as xsqrt.
    text = re.sub(r"(?<=[a-zA-Z])\s*(?=√)", "*", text)
    text = re.sub(r"√\s*(?=\()", "sqrt", text)
    atom = r"(?:\d+(?:\.\d+)?|\.\d+|[a-zA-Z](?![a-zA-Z_]))"
    text = re.sub(rf"√\s*([+-]?{atom}(?:\s*\*\*\s*\d+)?)", r"sqrt(\1)", text)

    # Split familiar variable products like 4ac, leaving words such as sqrt and or intact.
    text = re.sub(r"(?<![a-zA-Z_])[abcxyz]{2,}(?![a-zA-Z_])", lambda m: "*".join(m[0]), text)
    factor = r"(?=sqrt\s*\(|[a-zA-Z](?![a-zA-Z_])|\()"
    text = re.sub(r"(?<=[\d)])\s*" + factor, "*", text)
    return re.sub(r"(?<=\b[a-zA-Z])\b\s*" + factor, "*", text)
