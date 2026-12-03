"""Print a photo's transcription and deterministic diagnosis for inspection."""

import argparse
import json
import sys
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ruko.checker import diagnose
from ruko.config import CACHE_DIR, load_settings
from ruko.llm import LLMError
from ruko.vision import UNUSABLE_MESSAGE, draw_circle, prepare_image, transcribe_prepared, usable_attempt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photo", type=Path)
    parser.add_argument("--no-cache", action="store_true", help="Request a fresh Gemini transcription")
    parser.add_argument("--rotate", type=int, choices=(0, 90, 180, 270), default=0,
                        help="Clockwise rotation after applying EXIF orientation")
    parser.add_argument("--expect", help="Expected misconception for a live validation")
    args = parser.parse_args()
    settings = load_settings()
    if args.expect and settings.mock:
        parser.error("Set RUKO_MOCK=0 to compare a live result against --expect.")
    try:
        prepared = prepare_image(args.photo.read_bytes(), clockwise=args.rotate)
        transcription = transcribe_prepared(prepared, settings=settings, cache=not args.no_cache)
        if not usable_attempt(transcription):
            print(json.dumps({"review_transcription": True, "message": UNUSABLE_MESSAGE}))
            return 2
        diagnosis = diagnose(transcription)
        wrong_line = next(
            (step for step, verdict in zip(transcription.steps, diagnosis.step_verdicts)
             if verdict == "wrong"),
            None,
        )
        # Mock boxes belong to the fixture rather than the supplied photograph.
        box = wrong_line.bbox if wrong_line is not None and not settings.mock else None
        output_dir = CACHE_DIR / "vision"
        output_dir.mkdir(parents=True, exist_ok=True)
        with Image.open(BytesIO(prepared)) as image:
            annotated = draw_circle(image, box)
            with NamedTemporaryFile(dir=output_dir, prefix=f"{args.photo.stem}-",
                                    suffix=".png", delete=False) as output:
                annotated.save(output, format="PNG")
                annotated_path = Path(output.name)
    except (OSError, Image.DecompressionBombError, ValueError, LLMError) as error:
        parser.exit(1, f"Could not transcribe {args.photo.name}: {error}\n")

    # diagnose() already runs detection on the earliest confirmed wrong step.
    report = {
        "mode": "mock" if settings.mock else "live",
        "transcription": transcription.model_dump(),
        "diagnosis": diagnosis.model_dump(),
        "annotated_image": str(annotated_path),
        "ellipse_drawn": box is not None,
        "review_transcription": transcription.confidence < 0.8 or "unverified" in diagnosis.step_verdicts,
    }
    if args.expect:
        report["expected_misconception"] = args.expect
        report["matches_expectation"] = args.expect == diagnosis.misconception_tag
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if args.expect and not report["matches_expectation"] else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
