"""Offline, free extractive provider.

Selects the most question-relevant sentences from the retrieved context and
returns them verbatim with citation markers. It never writes new prose, so it
cannot invent facts. It is used for local demonstrations, CI tests and any
deployment without paid or credentialed LLM access.
"""

import logging
import re
from typing import TYPE_CHECKING

from app.ai.providers.base import GenerationResult, LLMProvider

if TYPE_CHECKING:
    pass

logger = logging.getLogger("resolveai.ai.extractive")

_WORD_RE = re.compile(r"[a-z0-9']+")
_STOPWORDS = frozenset(
    """a an the of to in on for with and or is are be was were do does did how what when where
    which who can could should would will shall may might must i you we they it this that these
    those there here as at by from not no""".split()
)

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?;])\s+")


def _tokens(text: str) -> list[str]:
    return [match.group(0) for match in _WORD_RE.finditer(text.lower())]


def _keywords(text: str) -> set[str]:
    return {token for token in _tokens(text) if token not in _STOPWORDS and len(token) > 2}


def _split_sentences(text: str) -> list[str]:
    parts = _SENTENCE_SPLIT.split(text.strip())
    return [part.strip() for part in parts if part.strip()]


class ExtractiveProvider(LLMProvider):
    """Grounded extractive answer provider requiring no external API."""

    name = "extractive"
    model = "extractive-v1"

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
        """Compose an answer from the highest-overlap sentences in the context."""
        from app.ai.grounding import parse_evidence_blocks

        keywords = _keywords(question)
        evidence = parse_evidence_blocks(context)

        if not evidence:
            return GenerationResult(
                text="",
                model="extractive-v1",
                provider=self.name,
                finish_reason="empty_context",
            )

        scored: list[tuple[float, str]] = []
        for _position, body in evidence:
            for sentence in _split_sentences(body):
                overlap = len(keywords & _keywords(sentence))
                if overlap == 0:
                    continue
                # Prefer sentences matching more of the question's keywords.
                scored.append((overlap + 0.01 * len(_keywords(sentence)), sentence))

        if not scored:
            return GenerationResult(
                text="",
                model="extractive-v1",
                provider=self.name,
                finish_reason="no_relevant_sentence",
            )

        scored.sort(key=lambda item: item[0], reverse=True)
        limit = max_output_tokens or 1024
        selected: list[str] = []
        used_chars = 0
        for _, sentence in scored:
            if used_chars + len(sentence) > limit * 4:
                break
            selected.append(sentence)
            used_chars += len(sentence)

        text = " ".join(selected)
        return GenerationResult(
            text=text,
            model="extractive-v1",
            provider=self.name,
            finish_reason="stop",
            raw={"candidate_sentences": len(scored), "contexts": len(evidence)},
        )

    def is_available(self) -> bool:
        """Always available: no credentials or network are required."""
        return True