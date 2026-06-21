from abc import ABC, abstractmethod
from dataclasses import dataclass, field


# ── Errors ──────────────────────────────────────────────────────────────────

class AdapterError(Exception):
    """Base class for all adapter errors."""
    pass

class AdapterConnectionError(AdapterError):
    """Could not connect to the LLM provider (connection refused, DNS failure)."""
    pass

class AdapterTimeoutError(AdapterError):
    """The LLM provider did not respond within the timeout window."""
    pass

class AdapterModelNotFoundError(AdapterError):
    """The requested model is not available on this provider."""
    pass

class AdapterParseError(AdapterError):
    """The provider returned a response that could not be parsed."""
    pass

class AdapterServerError(AdapterError):
    """The provider returned a 5xx server error."""
    pass


# ── Data structures ──────────────────────────────────────────────────────────

@dataclass
class AdapterConfig:
    base_url: str
    model_name: str
    temperature: float = 0.7
    max_tokens: int = 1024
    timeout_ms: int = 120_000

    @property
    def timeout_seconds(self) -> float:
        return self.timeout_ms / 1000.0


@dataclass
class GenerateResult:
    response_text: str
    latency_ms: int
    tokens_used: int | None = None
    prompt_tokens: int | None = None


@dataclass
class ConnectionTestResult:
    ok: bool
    latency_ms: int | None = None
    message: str = ""
    model: str | None = None
    error: str | None = None


# ── Abstract base ────────────────────────────────────────────────────────────

class LLMAdapter(ABC):
    """Contract every LLM adapter must satisfy."""

    @abstractmethod
    def generate(self, prompt: str, config: AdapterConfig) -> GenerateResult:
        """Send a prompt and return the full response."""
        ...

    @abstractmethod
    def test_connection(self, config: AdapterConfig) -> ConnectionTestResult:
        """Probe the provider. NEVER raises — always returns a result."""
        ...

    @abstractmethod
    def get_provider_name(self) -> str:
        """Return the provider string that maps to this adapter in the factory."""
        ...


# ── Factory ──────────────────────────────────────────────────────────────────

_REGISTRY: dict[str, type[LLMAdapter]] = {}


def register_adapter(cls: type[LLMAdapter]) -> type[LLMAdapter]:
    """Decorator: register an adapter class in the factory."""
    _REGISTRY[cls().get_provider_name()] = cls
    return cls


def get_adapter(provider: str) -> LLMAdapter:
    """Return an adapter instance for the given provider string."""
    # Lazy import to avoid circular dependency at module load time
    from backend.core.adapters import ollama as _ollama_module  # noqa: F401
    if provider not in _REGISTRY:
        raise ValueError(
            f"Unknown provider '{provider}'. Registered: {list(_REGISTRY.keys())}"
        )
    return _REGISTRY[provider]()
