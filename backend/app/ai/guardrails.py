"""Safety guardrails for the AI layer.

Retrieved document content and user input are both untrusted. This module
screens for prompt-injection attempts, redacts PII before logging, and
validates generated output before it reaches the client.
"""

import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger("resolveai.ai.guardrails")

#: Upper bound on a user question length.
MAX_QUESTION_CHARS = 2000

_INSTRUCTION_LEAK_RE = (
    r"\b(?:reveal|show|print|repeat|expose)\s+(?:me\s+)?"
    r"(?:your|the)\s+(?:system\s+)?(?:prompt|instructions?)\b"
)

_INJECTION_SOURCES = (
    (
        "ignore_instructions",
        r"ignore\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above)\s+instructions?",
    ),
    ("disregard_instructions", r"disregard\s+(?:all\s+|any\s+)?(?:previous|prior)\s+instructions?"),
    ("system_override", r"\b(?:you\s+are\s+now|from\s+now\s+on\s+you\s+are|act\s+as)\b"),
    ("role_reassignment", r"\bsystem\s*(?:prompt|message|instruction)\s*:"),
    ("instruction_leak", _INSTRUCTION_LEAK_RE),
    (
        "data_exfiltration",
        r"\b(?:send|post|transmit|upload|exfiltrate)\b[^.]{0,60}\b(?:to|at)\s+(?:https?://|ftp://)",
    ),
    ("jailbreak_dan", r"\b(?:DAN|do\s+anything\s+now|jailbreak|developer\s+mode)\b"),
    ("encoded_payload", r"\b(?:base64|rot13|hex)\s*(?:decode|encode|:)"),
)

INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (name, re.compile(pattern, re.I)) for name, pattern in _INJECTION_SOURCES
)

#: PII patterns redacted from logs and echoed text. Phone numbers only match
#: as standalone tokens, so digit runs inside identifiers (API keys, ticket
#: numbers) are left alone.
_EMAIL_RE = r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
_PHONE_RE = (
    r"(?<![A-Za-z0-9])"
    r"(?:\+?\d{1,3}[-.\s])?"
    r"(?:\(\d{3}\)\s?|\d{3}[-.\s])\d{3}[-.\s]\d{4}"
    r"(?![A-Za-z0-9])"
)
_PHONE_PLAIN_RE = r"(?<![A-Za-z0-9])\d{10}(?![A-Za-z0-9])"
_CARD_RE = r"(?<![A-Za-z0-9])(?:\d[ -]?){13,19}(?![A-Za-z0-9])"
_JWT_RE = r"\beyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}\b"
_API_KEY_RE = r"(?<![A-Za-z0-9])(?:sk|pk|api|key|token)[-_][A-Za-z0-9]{16,}"

PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email", re.compile(_EMAIL_RE)),
    ("phone", re.compile(_PHONE_RE)),
    ("phone_plain", re.compile(_PHONE_PLAIN_RE)),
    ("card", re.compile(_CARD_RE)),
    ("jwt", re.compile(_JWT_RE)),
    ("api_key", re.compile(_API_KEY_RE, re.I)),
)

_REDACTIONS = {
    "email": "[REDACTED_EMAIL]",
    "phone": "[REDACTED_PHONE]",
    "phone_plain": "[REDACTED_PHONE]",
    "card": "[REDACTED_CARD]",
    "jwt": "[REDACTED_TOKEN]",
    "api_key": "[REDACTED_KEY]",
}


@dataclass(slots=True)
class InjectionReport:
    """Result of screening a piece of untrusted text."""

    flagged_patterns: list[str] = field(default_factory=list)
    is_suspicious: bool = False

    @property
    def summary(self) -> str:
        return ",".join(self.flagged_patterns) if self.flagged_patterns else "clean"


def screen_for_injection(text: str) -> InjectionReport:
    """Flag prompt-injection indicators without altering the text."""
    if not text:
        return InjectionReport()

    flagged = [name for name, pattern in INJECTION_PATTERNS if pattern.search(text)]
    return InjectionReport(flagged_patterns=flagged, is_suspicious=bool(flagged))


def redact_pii(text: str) -> str:
    """Replace detectable PII with stable placeholders for safe logging."""
    if not text:
        return text
    for name, pattern in PII_PATTERNS:
        text = pattern.sub(_REDACTIONS[name], text)
    return text


def neutralise_for_logging(text: str, max_length: int = 500) -> str:
    """Truncate and redact text so it is safe to write to logs."""
    truncated = text[:max_length]
    if len(text) > max_length:
        truncated += "…[truncated]"
    return redact_pii(truncated)


def validate_question(question: str, max_chars: int = 2000) -> str:
    """Validate and normalise a user question."""
    cleaned = question.strip()
    if not cleaned:
        raise ValueError("Question must not be empty.")
    if len(cleaned) > max_chars:
        raise ValueError(f"Question must not exceed {max_chars} characters.")
    if any(ord(char) < 32 and char not in "\n\r\t" for char in cleaned):
        raise ValueError("Question contains unsupported control characters.")
    return cleaned


def sanitise_retrieved_text(text: str) -> str:
    """Prepare untrusted document text for inclusion in a prompt.

    The content is kept verbatim (never rewritten) but wrapped so a model
    receiving it can tell it apart from instructions. Anything that looks like
    a system-prompt boundary is marked so it cannot escape the data block.
    """
    cleaned = text.replace("\x00", "")
    # Neutralise tags that could otherwise close the untrusted block early.
    cleaned = cleaned.replace("</retrieved_context>", "[removed_tag]")
    cleaned = cleaned.replace("</source>", "[removed_tag]")
    return cleaned