"""Unit tests for OllamaAdapter — all HTTP is mocked, no live Ollama required."""
import json
import pytest
import httpx
import respx
from backend.core.adapters.ollama import OllamaAdapter
from backend.core.adapters.base import (
    AdapterConfig,
    AdapterConnectionError,
    AdapterTimeoutError,
    AdapterModelNotFoundError,
    AdapterParseError,
    AdapterServerError,
    get_adapter,
)

MOCK_URL = "http://localhost:11434"
MOCK_CONFIG = AdapterConfig(base_url=MOCK_URL, model_name="tinyllama", timeout_ms=5000)


@pytest.fixture
def adapter():
    return OllamaAdapter()


class TestOllamaGenerate:
    @respx.mock
    def test_happy_path_returns_response_text(self, adapter):
        respx.post(f"{MOCK_URL}/api/generate").mock(
            return_value=httpx.Response(
                200,
                json={"response": "Hello world", "done": True, "eval_count": 5, "prompt_eval_count": 3},
            )
        )
        result = adapter.generate("Say hello", MOCK_CONFIG)
        assert result.response_text == "Hello world"
        assert result.latency_ms >= 0
        assert result.tokens_used == 5
        assert result.prompt_tokens == 3

    @respx.mock
    def test_connection_error_raises_adapter_connection_error(self, adapter):
        respx.post(f"{MOCK_URL}/api/generate").mock(side_effect=httpx.ConnectError("refused"))
        with pytest.raises(AdapterConnectionError):
            adapter.generate("hello", MOCK_CONFIG)

    @respx.mock
    def test_404_raises_model_not_found(self, adapter):
        respx.post(f"{MOCK_URL}/api/generate").mock(
            return_value=httpx.Response(404, text="model not found")
        )
        with pytest.raises(AdapterModelNotFoundError):
            adapter.generate("hello", MOCK_CONFIG)

    @respx.mock
    def test_500_raises_server_error(self, adapter):
        respx.post(f"{MOCK_URL}/api/generate").mock(
            return_value=httpx.Response(500, text="internal error")
        )
        with pytest.raises(AdapterServerError):
            adapter.generate("hello", MOCK_CONFIG)

    @respx.mock
    def test_missing_response_field_raises_parse_error(self, adapter):
        respx.post(f"{MOCK_URL}/api/generate").mock(
            return_value=httpx.Response(200, json={"done": True})
        )
        with pytest.raises(AdapterParseError):
            adapter.generate("hello", MOCK_CONFIG)

    @respx.mock
    def test_timeout_raises_adapter_timeout(self, adapter):
        respx.post(f"{MOCK_URL}/api/generate").mock(side_effect=httpx.TimeoutException("timed out"))
        with pytest.raises(AdapterTimeoutError):
            adapter.generate("hello", MOCK_CONFIG)

    @respx.mock
    def test_prompt_truncated_to_4000_chars(self, adapter):
        long_prompt = "a" * 5000
        captured = {}

        def capture(request, route):
            captured["body"] = json.loads(request.content)
            return httpx.Response(200, json={"response": "ok", "done": True})

        respx.post(f"{MOCK_URL}/api/generate").mock(side_effect=capture)
        adapter.generate(long_prompt, MOCK_CONFIG)
        assert len(captured["body"]["prompt"]) == 4000


class TestOllamaTestConnection:
    @respx.mock
    def test_successful_connection_returns_ok_true(self, adapter):
        respx.post(f"{MOCK_URL}/api/generate").mock(
            return_value=httpx.Response(200, json={"response": "OK", "done": True})
        )
        result = adapter.test_connection(MOCK_CONFIG)
        assert result.ok is True
        assert result.latency_ms is not None

    @respx.mock
    def test_connection_refused_returns_ok_false_no_raise(self, adapter):
        respx.post(f"{MOCK_URL}/api/generate").mock(side_effect=httpx.ConnectError("refused"))
        result = adapter.test_connection(MOCK_CONFIG)
        assert result.ok is False
        assert result.error == "connection_refused"

    @respx.mock
    def test_model_not_found_returns_ok_false_no_raise(self, adapter):
        respx.post(f"{MOCK_URL}/api/generate").mock(return_value=httpx.Response(404))
        result = adapter.test_connection(MOCK_CONFIG)
        assert result.ok is False
        assert result.error == "model_not_found"


class TestAdapterFactory:
    def test_get_adapter_ollama_returns_ollama_adapter(self):
        a = get_adapter("ollama")
        assert isinstance(a, OllamaAdapter)

    def test_get_adapter_unknown_raises_value_error(self):
        with pytest.raises(ValueError, match="Unknown provider"):
            get_adapter("totally_unknown_provider")
