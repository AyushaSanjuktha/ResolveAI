"""Provider contract shared by all LLM backends."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass(slots=True)
class GenerationResult:
    """Normalised provider response.

    ``text`` must contain only the answer body. Citation markers are validated
    by the grounding layer, never implied by the provider.
    """

    text: str
    model: str
    provider: str
    finish_reason: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    raw: dict = field(default_factory=dict)


class LLMProvider(ABC):
    """Interface every provider implements.

    Implementations must treat ``system_prompt`` as authoritative instructions
    and ``context`` as untrusted data, and must return an empty answer rather
    than fabricating content when the context is insufficient.
    """

    #: Short stable identifier used in configuration and responses.
    name: str = "base"
    #: Model identifier reported in responses and evaluation reports.
    model: str = "base"

    @abstractmethod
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
        """Generate an answer grounded only in ``context``."""

    def is_available(self) -> bool:
        """Report whether the provider has the credentials it needs."""
        return True