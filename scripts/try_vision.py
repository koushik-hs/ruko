"""Print a photo's transcription and deterministic diagnosis for inspection."""

import argparse
import json
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ruko.checker import diagnose
from ruko.config import load_settings
from ruko.llm import LLMError
from ruko.vision import transcribe


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photo", type=Path)
    args = parser.parse_args()
    settings = load_settings()
    try:
        transcription = transcribe(args.photo.read_bytes(), settings=settings)
    except (OSError, Image.DecompressionBombError, ValueError, LLMError) as error:
        parser.exit(1, f"Could not transcribe {args.photo.name}: {error}\n")

    # diagnose() already runs detection on the earliest confirmed wrong step.
    report = {
        "mode": "mock" if settings.mock else "live",
        "transcription": transcription.model_dump(),
        "diagnosis": diagnose(transcription).model_dump(),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
