import time
import httpx
from backend.core.adapters.base import (
    LLMAdapter,
    AdapterConfig,
    GenerateResult,
    ConnectionTestResult,
    AdapterConnectionError,
    AdapterTimeoutError,
    AdapterModelNotFoundError,
    AdapterParseError,
    AdapterServerError,
    register_adapter,
)


@register_adapter
class OllamaAdapter(LLMAdapter):
    """Adapter for Ollama local REST API (POST /api/generate)."""

    def get_provider_name(self) -> str:
        return "ollama"

    def generate(self, prompt: str, config: AdapterConfig) -> GenerateResult:
        payload = {
            "model": config.model_name,
            "prompt": prompt[:4000],  # guard against very long prompts
            "stream": False,
            "options": {
                "temperature": config.temperature,
                "num_predict": config.max_tokens,
            },
        }
        url = f"{config.base_url.rstrip('/')}/api/generate"
        t0 = time.perf_counter()

        try:
            with httpx.Client(timeout=config.timeout_seconds) as client:
                response = client.post(url, json=payload)
        except httpx.ConnectError as exc:
            raise AdapterConnectionError(
                f"Could not connect to Ollama at {config.base_url}. "
                "Is `ollama serve` running?"
            ) from exc
        except httpx.TimeoutException as exc:
            raise AdapterTimeoutError(
                f"Ollama did not respond within {config.timeout_ms}ms"
            ) from exc

        latency_ms = int((time.perf_counter() - t0) * 1000)

        if response.status_code == 404:
            raise AdapterModelNotFoundError(
                f"Model '{config.model_name}' not found. "
                f"Run: ollama pull {config.model_name}"
            )
        if response.status_code >= 500:
            raise AdapterServerError(
                f"Ollama returned HTTP {response.status_code}: {response.text[:200]}"
            )

        try:
            data = response.json()
            response_text = data["response"]
        except (KeyError, ValueError) as exc:
            raise AdapterParseError(
                f"Unexpected Ollama response format: {response.text[:200]}"
            ) from exc

        return GenerateResult(
            response_text=response_text,
            latency_ms=latency_ms,
            tokens_used=data.get("eval_count"),
            prompt_tokens=data.get("prompt_eval_count"),
        )

    def test_connection(self, config: AdapterConfig) -> ConnectionTestResult:
        """Always returns a result object — never raises."""
        probe_config = AdapterConfig(
            base_url=config.base_url,
            model_name=config.model_name,
            temperature=0.0,
            max_tokens=10,
            timeout_ms=15_000,
        )
        try:
            result = self.generate("Reply with one word: OK", probe_config)
            return ConnectionTestResult(
                ok=True,
                latency_ms=result.latency_ms,
                message="Connection successful",
                model=config.model_name,
            )
        except AdapterModelNotFoundError as exc:
            return ConnectionTestResult(ok=False, message=str(exc), error="model_not_found")
        except AdapterConnectionError as exc:
            return ConnectionTestResult(ok=False, message=str(exc), error="connection_refused")
        except AdapterTimeoutError as exc:
            return ConnectionTestResult(ok=False, message=str(exc), error="timeout")
        except Exception as exc:
            return ConnectionTestResult(ok=False, message=str(exc), error="unknown")
