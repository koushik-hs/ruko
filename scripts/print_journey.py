"""Print both shared-fixture tutoring journeys in English and Hinglish."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ruko.config import DEMO_DIR
from ruko.models import Transcription
from ruko.tutor import handle, start


def main() -> None:
    fixture = Transcription.model_validate_json((DEMO_DIR / "sign_of_b_dropped.json").read_bytes())
    for language in ("English", "Hinglish"):
        reflection = "I forgot the minus before b." if language == "English" else "Minus sign chhoot gaya."
        unsure = "I don't know" if language == "English" else "Pata nahi"
        for name, replies in (
            ("Aarav", ("hint", "x = (5 ± sqrt(1))/2", reflection, "5, 7")),
            ("Meena", ("hint", unsure, "check -2 -> 0", "b = -5", "x = (5 ± 1)/2", reflection, "5, 7")),
        ):
            print(f"\n{name} · {language}")
            messages, state = start(fixture, language=language)
            for line in messages:
                print(f"Ruko> {line}")
            for reply in replies:
                print(f"Student> {reply}")
                messages, state = handle(state, reply)
                for line in messages:
                    print(f"Ruko> {line}")
            print(f"{state.stage} · L{state.hint_level}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
