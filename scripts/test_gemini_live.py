"""Make two live Gemini requests and print their validated JSON responses.

Run this from the project root after setting GEMINI_API_KEY and GEMINI_MODEL in
the normal runtime configuration. The script deliberately forces mock=False so
an accidental RUKO_MOCK=1 setting cannot make this look like a live test.
"""

import json
import sys
from pathlib import Path

from pydantic import BaseModel, Field

# Running ``python scripts/test_gemini_live.py`` puts scripts/ first on sys.path.
# Add the project root so this script uses the package already used by the app.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from ruko.config import Settings, load_settings  # noqa: E402
from ruko.llm import LLMError, generate_json  # noqa: E402
from ruko.models import Transcription  # noqa: E402


class SmokeResponse(BaseModel):
    answer: str = Field(description="A concise answer to the user's prompt")
    note: str = Field(description="A short supporting note")


def _live_settings() -> Settings:
    settings = load_settings()
    # Preserve the configured model and key while explicitly bypassing fixtures.
    return Settings(
        mock=False,
        gemini_model=settings.gemini_model,
        gemini_api_key=settings.gemini_api_key,
    )


def _print_json(label: str, model: BaseModel) -> None:
    # model_dump_json proves the SDK response matched the Pydantic schema. A
    # second json.loads check makes the JSON requirement explicit for this test.
    text = model.model_dump_json(indent=2)
    json.loads(text)
    print(f"\n{label}\n{text}")


def _friendly_error(error: LLMError) -> str:
    message = str(error)
    if "HTTP 401" in message or "HTTP 403" in message:
        return "Authentication failed. Check GEMINI_API_KEY in the normal runtime configuration."
    if "HTTP 404" in message:
        return "The configured Gemini model was not found. Check GEMINI_MODEL."
    if "HTTP 429" in message:
        return "Gemini rate limit reached. Wait and try again."
    return message


def main() -> int:
    settings = _live_settings()
    if not settings.gemini_model or not settings.gemini_api_key:
        print("Live test needs GEMINI_API_KEY and GEMINI_MODEL in the runtime configuration.")
        return 2

    try:
        simple = generate_json(
            "Return a JSON response saying hello to a Class 10 maths student.",
            SmokeResponse,
            settings=settings,
        )
        _print_json("Simple structured response", simple)

        image_path = PROJECT_ROOT / "sample_handwriting.jpg"
        if not image_path.is_file():
            print(f"Image not found: {image_path}")
            return 2
        transcription = generate_json(
            """Transcribe this student's handwritten mathematics in reading order.
Return the problem and each written step as structured data. Preserve every
mathematical mistake, sign, missing symbol, and intermediate expression
exactly as written. Do not correct, simplify, solve, or add steps. Use ** for
powers and sqrt() in sympy_text, while raw_text stays faithful to the image.""",
            Transcription,
            image=image_path.read_bytes(),
            mime_type="image/jpeg",
            settings=settings,
        )
        _print_json("Handwriting transcription", transcription)
    except (LLMError, json.JSONDecodeError) as error:
        print(f"Gemini smoke test failed gracefully: {_friendly_error(error) if isinstance(error, LLMError) else error}")
        return 1
    except OSError as error:
        print(f"Gemini smoke test could not read the image: {error}")
        return 1

    print("\nBoth live responses were valid JSON.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
