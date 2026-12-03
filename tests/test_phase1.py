import json
from pathlib import Path

import httpx
import pytest
from google import genai
from google.genai import types
from pydantic import ValidationError

from ruko import config, llm
from ruko.config import Settings
from ruko.models import Diagnosis, Step, Transcription, TutorState

FIXTURE = "sign_of_b_dropped"
LIVE_SETTINGS = Settings(gemini_model="test-model", gemini_api_key="dummy-test-value")


def test_live_default_even_after_upgrading_from_old_example(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("RUKO_MOCK", raising=False)
    assert not config.load_settings().mock
    (tmp_path / ".env").write_text("RUKO_MOCK=1\n", encoding="utf-8")
    assert not config.load_settings().mock


def test_config_reads_dotenv_and_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("RUKO_MOCK", "1")
    (tmp_path / ".env").write_text("RUKO_MOCK=0\nGEMINI_MODEL=from-dotenv\n", encoding="utf-8")

    assert config.load_settings() == Settings(mock=True, gemini_model="from-dotenv")


def test_mock_works_without_key_or_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RUKO_MOCK", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GEMINI_MODEL", "")

    def unexpected_request(*args: object, **kwargs: object) -> None:
        pytest.fail("Mock mode must not initialize the SDK client.")

    monkeypatch.setattr(genai, "Client", unexpected_request)
    result = llm.generate_json("Transcribe the attempt", Transcription, mock_fixture=FIXTURE)

    assert result.steps[1].sympy_text == "x = (-5 ± sqrt(1))/2"


def test_mock_fixture_still_requires_valid_schema() -> None:
    with pytest.raises(llm.LLMError, match="valid mock fixture"):
        llm.generate_json("demo", Step, mock_fixture=FIXTURE, settings=Settings(mock=True))


def test_cache_reuses_valid_response_and_refreshes_invalid_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path)
    fixture = (config.DEMO_DIR / f"{FIXTURE}.json").read_text(encoding="utf-8")
    requested_images: list[bytes | None] = []

    def fake_request(
        prompt: str, schema: type[Transcription], image: bytes | None,
        mime_type: str | None, settings: Settings, temperature: float,
    ) -> str:
        requested_images.append(image)
        return fixture

    monkeypatch.setattr(llm, "_request_json", fake_request)

    def transcribe(image: bytes) -> Transcription:
        return llm.generate_json(
            "Transcribe", Transcription, image=image, mime_type="image/jpeg",
            cache=True, settings=LIVE_SETTINGS,
        )

    result = transcribe(b"first image")
    assert transcribe(b"first image") == result
    assert requested_images == [b"first image"]

    cache_file, = tmp_path.glob("*.json")
    cache_file.write_text("invalid JSON", encoding="utf-8")
    assert transcribe(b"first image") == result
    assert transcribe(b"another image") == result
    assert requested_images == [b"first image", b"first image", b"another image"]
    assert len(list(tmp_path.glob("*.json"))) == 2


@pytest.mark.parametrize("failure", ["unavailable", "timeout"])
def test_gemini_request_retries_and_sends_schema_and_image(
    failure: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixture = (config.DEMO_DIR / f"{FIXTURE}.json").read_text(encoding="utf-8")
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            if failure == "timeout":
                raise httpx.ReadTimeout("Timeout", request=request)
            return httpx.Response(503, json={"error": {"code": 503, "message": "Try again"}})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": fixture}]}}]})

    real_client = genai.Client

    def client_with_test_transport(
        *, vertexai: bool, api_key: str, http_options: types.HttpOptions
    ) -> genai.Client:
        # Exercise the real SDK, including its retry policy, without making a network call.
        http_options.client_args = {"transport": httpx.MockTransport(respond)}
        return real_client(vertexai=vertexai, api_key=api_key, http_options=http_options)

    monkeypatch.setattr(genai, "Client", client_with_test_transport)
    result = llm.generate_json(
        "Transcribe", Transcription, image=b"test photo", mime_type="image/jpeg",
        settings=LIVE_SETTINGS, temperature=0,
    )

    assert result.confidence == 0.98
    assert len(requests) == 2
    assert requests[-1].url.path.endswith("/test-model:generateContent")
    body = json.loads(requests[-1].content)
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["temperature"] == 0
    assert "steps" in body["generationConfig"]["responseSchema"]["properties"]
    assert body["contents"][0]["parts"][1]["inlineData"]["mimeType"] == "image/jpeg"


def test_malformed_live_response_is_not_cached(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def malformed_json(*args: object) -> str:
        return '{"unexpected": true}'

    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(llm, "_request_json", malformed_json)

    with pytest.raises(llm.LLMError, match="did not match the schema"):
        llm.generate_json("Transcribe", Transcription, cache=True, settings=LIVE_SETTINGS)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(("failure", "message", "expected_attempts"), [
    (401, "HTTP 401", 1), (429, "HTTP 429", 3), ("timeout", "Could not connect", 3),
])
def test_terminal_api_failure_is_safe_and_not_cached(
    failure, message: str, expected_attempts: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = []

    def respond(request: httpx.Request) -> httpx.Response:
        attempts.append(request)
        if failure == "timeout":
            raise httpx.ReadTimeout("Remote error details", request=request)
        return httpx.Response(failure, json={"error": {"code": failure, "message": "Remote error details"}})

    real_client = genai.Client

    def client_with_test_transport(*, vertexai, api_key, http_options):
        http_options.client_args = {"transport": httpx.MockTransport(respond)}
        http_options.retry_options.max_delay = 0.001
        return real_client(vertexai=vertexai, api_key=api_key, http_options=http_options)

    monkeypatch.setattr(genai, "Client", client_with_test_transport)
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path)
    with pytest.raises(llm.LLMError, match=message) as error:
        llm.generate_json("Transcribe", Transcription, cache=True, settings=LIVE_SETTINGS)
    assert "Remote error details" not in str(error.value)
    assert len(attempts) == expected_attempts
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("bbox", [[0, 1, 2], [-1, 5, 20, 25], [50, 5, 20, 25]])
def test_step_rejects_invalid_bbox(bbox: list[int]) -> None:
    with pytest.raises(ValidationError, match="bbox"):
        Step(idx=1, raw_text="2x = 4", sympy_text="2*x = 4", kind="equation", bbox=bbox)


def test_diagnosis_serialization_omits_internal_answers() -> None:
    diagnosis = Diagnosis(final_answers=["2", "3"], expected_step_text="Internal worked step")

    assert diagnosis.final_answers == ["2", "3"]
    assert "final_answers" not in diagnosis.model_dump()
    assert "expected_step_text" not in diagnosis.model_dump()


def test_tutor_sessions_have_independent_logs() -> None:
    session = TutorState()
    session.praise_log.append("corrected_step")

    assert TutorState().praise_log == []
