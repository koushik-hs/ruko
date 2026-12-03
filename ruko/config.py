"""Load local settings without requiring credentials in mock mode."""

from dataclasses import dataclass, field
from os import environ
from pathlib import Path

from dotenv import dotenv_values

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEMO_DIR = PROJECT_ROOT / "demo_data"
CACHE_DIR = PROJECT_ROOT / ".cache"


@dataclass(frozen=True)
class Settings:
    mock: bool = False
    gemini_model: str | None = None
    gemini_api_key: str | None = field(default=None, repr=False)


def load_settings() -> Settings:
    # Environment variables take precedence, so a test can force mock mode.
    values = {**dotenv_values(PROJECT_ROOT / ".env"), **environ}
    return Settings(
        # A process-level test switch keeps old development .env files from masking live failures.
        mock=environ.get("RUKO_MOCK") == "1",
        gemini_model=values.get("GEMINI_MODEL") or None,
        gemini_api_key=values.get("GEMINI_API_KEY") or None,
    )
