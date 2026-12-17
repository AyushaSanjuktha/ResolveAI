"""LLM provider implementations selected by ``LLM_PROVIDER``."""

from app.ai.providers.base import GenerationResult, LLMProvider
from app.ai.providers.extractive import ExtractiveProvider
from app.ai.providers.google_genai import GoogleGenAIProvider

__all__ = [
    "ExtractiveProvider",
    "GenerationResult",
    "GoogleGenAIProvider",
    "LLMProvider",
    "get_provider",
]

_PROVIDERS: dict[str, type[LLMProvider]] = {
    "google_genai": GoogleGenAIProvider,
    "extractive": ExtractiveProvider,
}


def get_provider(name: str | None = None) -> LLMProvider:
    """Return a configured provider instance for the requested name.

    Raises ``ValueError`` for unknown providers so misconfiguration fails
    loudly at startup rather than silently degrading answer quality.
    """
    from app.core.config import get_settings

    settings = get_settings()
    provider_name = (name or settings.LLM_PROVIDER).strip().lower()
    provider_cls = _PROVIDERS.get(provider_name)
    if provider_cls is None:
        supported = ", ".join(sorted(_PROVIDERS))
        raise ValueError(f"Unknown LLM_PROVIDER '{provider_name}'. Supported: {supported}.")
    return provider_cls()