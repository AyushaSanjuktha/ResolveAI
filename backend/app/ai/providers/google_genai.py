"""Google Gemini provider using the official Google Gen AI SDK.

Gemini is usable without payment through the Google AI Studio free tier, so no
paid service is required. The provider is selected with ``LLM_PROVIDER=google_genai``
and needs ``GOOGLE_API_KEY`` in the environment. Any other deployment should use
``LLM_PROVIDER=extractive``, which needs no credentials at all.
"""

import logging
from typing import TYPE_CHECKING

from app.ai.providers.base import GenerationResult, LLMProvider

if TYPE_CHECKING:
    from google import genai

logger = logging.getLogger("resolveai.ai.google_genai")


class GoogleGenAIProvider(LLMProvider):
    """Answer generation backed by the Google Gen AI SDK."""

    name = "google_genai"
    model = "gemini-3.5-flash-lite"

    def __init__(self) -> None:
        self._client: genai.Client | None = None
        self._import_error: str | None = None

    def _get_client(self) -> "genai.Client":
        """Lazily construct and cache an SDK client."""
        if self._client is not None:
            return self._client
        if self._import_error is not None:
            raise RuntimeError(self._import_error)

        from app.core.config import get_settings

        settings = get_settings()
        if not settings.GOOGLE_API_KEY:
            raise RuntimeError(
                "GOOGLE_API_KEY is not configured. Set it to use the Google Gen AI "
                "provider, or switch LLM_PROVIDER=extractive for offline operation."
            )

        try:
            from google import genai
        except ImportError as exc:  # pragma: no cover - dependency is declared
            self._import_error = f"google-genai is not installed: {exc}"
            raise RuntimeError(self._import_error) from exc

        self._client = genai.Client(api_key=settings.GOOGLE_API_KEY)
        return self._client

    def is_available(self) -> bool:
        from app.core.config import get_settings

        return bool(get_settings().GOOGLE_API_KEY)

    def generate(
        self,
        *,
        system_prompt: str,
        context: str,
        question: str,
        history: list[dict[str, str]] | None = None,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
    ) -> GenerationResult:
        """Call Gemini with system instructions separated from retrieved content."""
        from app.core.config import get_settings

        settings = get_settings()
        client = self._get_client()

        # Build the single user turn. The system instruction is passed through
        # the SDK's dedicated parameter so it is never confused with untrusted
        # retrieved content.
        parts: list[str] = []
        for message in history or []:
            role = "assistant" if message.get("role") == "assistant" else "user"
            content = str(message.get("content", ""))[:AI_HISTORY_TRIM]
            parts.append(f"<conversation role=\"{role}\">\n{content}\n</conversation>")

        parts.append(
            "<retrieved_context>\n"
            f"{context}\n"
            "</retrieved_context>\n\n"
            "<user_question>\n"
            f"{question}\n"
            "</user_question>\n\n"
            "Answer using only the retrieved context, citing sources as [n]."
        )
        user_turn = "\n\n".join(parts)

        try:
            from google.genai import types

            config = types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=settings.LLM_TEMPERATURE if temperature is None else temperature,
                max_output_tokens=max_output_tokens or settings.LLM_MAX_OUTPUT_TOKENS,
            )
            response = client.models.generate_content(
                model=settings.LLM_MODEL,
                contents=user_turn,
                config=config,
            )
        except Exception as exc:  # noqa: BLE001 - provider errors are surfaced uniformly
            logger.exception("Google Gen AI generation failed")
            raise RuntimeError(f"Google Gen AI generation failed: {exc}") from exc

        text = (getattr(response, "text", None) or "").strip()
        usage = getattr(response, "usage_metadata", None)
        finish_reason = None
        candidates = getattr(response, "candidates", None) or []
        if candidates:
            finish_reason = getattr(candidates[0], "finish_reason", None)
            if finish_reason is not None:
                finish_reason = str(finish_reason)

        return GenerationResult(
            text=text,
            model=settings.LLM_MODEL,
            provider=self.name,
            finish_reason=finish_reason,
            prompt_tokens=getattr(usage, "prompt_token_count", None),
            completion_tokens=getattr(usage, "candidates_token_count", None),
            raw={"history_messages": len(history or [])},
        )


AI_HISTORY_TRIM = 4000