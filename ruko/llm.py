"""Read mock fixtures or request and validate structured Gemini output."""

import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from ruko.config import CACHE_DIR, DEMO_DIR, Settings, load_settings

Response = TypeVar("Response", bound=BaseModel)
TEMPERATURE = 0.2


class LLMError(RuntimeError):
    """The model or fixture did not provide a usable response."""


def generate_json(
    prompt: str,
    schema: type[Response],
    *,
    image: bytes | None = None,
    mime_type: str | None = None,
    mock_fixture: str | None = None,
    cache: bool = False,
    cache_version: int = 1,
    settings: Settings | None = None,
    temperature: float = TEMPERATURE,
) -> Response:
    """Validate every response against the caller's Pydantic model."""
    settings = settings or load_settings()
    if settings.mock:
        # Explicit fixture names keep different mock requests reproducible.
        if not mock_fixture or not mock_fixture.isidentifier():
            raise LLMError("Mock mode needs a fixture name from demo_data.")
        try:
            data = (DEMO_DIR / f"{mock_fixture}.json").read_bytes()
            return schema.model_validate_json(data)
        except (OSError, ValidationError):
            raise LLMError(f"Could not load a valid mock fixture: {mock_fixture}.") from None

    if not settings.gemini_model or not settings.gemini_api_key:
        raise LLMError("Set GEMINI_MODEL and GEMINI_API_KEY in .env.")
    if image is not None and not mime_type:
        raise LLMError("An image request needs a MIME type.")

    cache_path = None
    if cache:
        # An edit to the prompt or schema must not reuse an older transcription.
        request = {
            "cache_version": cache_version,
            "model": settings.gemini_model,
            "temperature": temperature,
            "prompt": prompt,
            "schema": schema.model_json_schema(),
            "image_hash": hashlib.sha256(image).hexdigest() if image is not None else None,
            "mime_type": mime_type,
        }
        digest = hashlib.sha256(json.dumps(request, sort_keys=True).encode("utf-8")).hexdigest()
        cache_path = CACHE_DIR / f"{digest}.json"
        try:
            return schema.model_validate_json(cache_path.read_bytes(), context={"from_cache": True})
        except (OSError, ValidationError):
            pass  # A missing or damaged cache entry can be refreshed from Gemini.

    text = _request_json(prompt, schema, image, mime_type, settings, temperature)
    try:
        result = schema.model_validate_json(text)
    except ValidationError:
        raise LLMError("Gemini returned a response that did not match the schema.") from None
    if cache_path is not None:
        _save_cache(cache_path, text)
    return result


def _request_json(
    prompt: str,
    schema: type[BaseModel],
    image: bytes | None,
    mime_type: str | None,
    settings: Settings,
    temperature: float,
) -> str:
    # Import and initialize the SDK only for an actual Gemini request.
    from google import genai
    from google.genai import errors, types
    from httpx import TransportError

    contents: list[str | types.Part] = [prompt]
    if image is not None and mime_type is not None:
        contents.append(types.Part.from_bytes(data=image, mime_type=mime_type))

    # Let the SDK back off on transient HTTP errors. Bad credentials should fail fast.
    http_options = types.HttpOptions(
        timeout=20_000,
        retry_options=types.HttpRetryOptions(attempts=3, initial_delay=0.5, max_delay=2),
    )
    try:
        with genai.Client(
            vertexai=False, api_key=settings.gemini_api_key, http_options=http_options
        ) as client:
            response = client.models.generate_content(
                model=settings.gemini_model,
                contents=contents,
                config=types.GenerateContentConfig(
                    temperature=temperature,
                    response_mime_type="application/json",
                    response_schema=schema,
                ),
            )
    except errors.APIError as error:
        raise LLMError(f"Gemini request failed (HTTP {error.code}).") from None
    except TransportError:
        raise LLMError("Could not connect to Gemini. Try again in a moment.") from None
    return response.text or ""


def _save_cache(path: Path, text: str) -> None:
    temporary_path = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Rename a complete file so a second request never reads half a response.
        with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(text.encode("utf-8"))
        temporary_path.replace(path)
        temporary_path = None
    except OSError:
        pass  # A read-only cache directory should not cost the student their result.
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
