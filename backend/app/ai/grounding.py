"""Grounding primitives: evidence blocks, citation extraction and validation.

Retrieved document text is untrusted data. Everything here treats it as data:
it is parsed, numbered, and quoted, but never interpreted as instructions.
"""

import logging
import re
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("resolveai.ai.grounding")

#: Markers the model or provider may emit to reference a numbered source.
CITATION_PATTERN = re.compile(r"\[(\d{1,2})\]")

#: Phrases that indicate the provider could not answer from the evidence.
NO_ANSWER_MARKERS: tuple[str, ...] = (
    "does not contain sufficient information",
    "insufficient information",
    "i cannot answer",
    "cannot be answered",
    "not enough information",
    "the provided context does not",
    "context does not contain",
    "no information available",
    "i don't have enough information",
    "not found in the provided",
)

SOURCE_OPEN = '<source id="'
SOURCE_CLOSE = "</source>"
_BLOCK_PATTERN = re.compile(
    re.escape(SOURCE_OPEN) + r'"?(\d{1,2})"?\s*>(.*?)' + re.escape(SOURCE_CLOSE),
    re.DOTALL,
)

_WORD_RE = re.compile(r"[a-z0-9']+")
_STOPWORDS = frozenset(
    """a an the of to in on for with and or is are be was were do does did how what when where
    which who can could should would will shall may might must i you we they it this that these
    those there here as at by from not no""".split()
)


@dataclass(slots=True)
class Evidence:
    """One retrieved chunk prepared for prompting and citation."""

    index: int
    chunk_id: str
    document_id: str
    document_title: str
    source_ref: str
    content: str
    score: float
    rank: int
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def location_label(self) -> str:
        """Human-readable location, e.g. 'page 3', 'row 214', or 'section X'."""
        if self.metadata.get("page_number") is not None:
            return f"page {self.metadata['page_number']}"
        if self.metadata.get("row_number") is not None:
            return f"row {self.metadata['row_number']}"
        if self.metadata.get("section_title"):
            return f"section '{self.metadata['section_title']}'"
        return f"chunk {self.metadata.get('chunk_index', '?')}"


def evidence_from_search(
    results: list[Any],
) -> list[Evidence]:
    """Convert retrieval results into numbered, ordered evidence items."""
    ordered = sorted(results, key=lambda item: getattr(item, "rank", 0) or 0)
    evidence: list[Evidence] = []
    for position, result in enumerate(ordered, start=1):
        metadata = dict(getattr(result, "metadata", None) or {})
        document_title = str(
            metadata.get("original_filename")
            or metadata.get("document_title")
            or getattr(result, "document_title", None)
            or "Unknown document"
        )
        evidence.append(
            Evidence(
                index=position,
                chunk_id=str(result.chunk_id),
                document_id=str(result.document_id),
                document_title=document_title,
                source_ref=metadata.get("source", ""),
                content=str(result.content),
                score=float(getattr(result, "score", 0.0) or 0.0),
                rank=int(getattr(result, "rank", position) or position),
                metadata=metadata,
            )
        )
    return evidence


def build_context_block(evidence: list[Evidence]) -> str:
    """Render evidence as clearly delimited, numbered untrusted source blocks.

    Each chunk's text is sanitised individually so a document cannot close the
    untrusted block early, while the wrapper tags emitted here stay intact so
    providers can still parse source numbers.
    """
    blocks = []
    for item in evidence:
        body = item.content.replace("\x00", "")
        body = body.replace(SOURCE_CLOSE, "[removed_tag]").replace(
            "</retrieved_context>", "[removed_tag]"
        )
        blocks.append(
            f'{SOURCE_OPEN}{item.index}>\n'
            f"document: {item.document_title}\n"
            f"location: {item.location_label}\n"
            f"{body}\n"
            f"{SOURCE_CLOSE}"
        )
    return "\n\n".join(blocks)


def parse_evidence_blocks(context: str) -> list[tuple[int, str]]:
    """Parse a context block back into ``(index, body)`` pairs."""
    return [
        (int(match.group(1)), match.group(2).strip())
        for match in _BLOCK_PATTERN.finditer(context)
    ]


def extract_citation_markers(answer: str) -> list[int]:
    """Return every ``[n]`` marker index found in an answer, in order."""
    return [int(match.group(1)) for match in CITATION_PATTERN.finditer(answer)]


def keywords(text: str) -> set[str]:
    return {
        token
        for token in _WORD_RE.findall(text.lower())
        if token not in _STOPWORDS and len(token) > 2
    }


def overlap_ratio(answer: str, sources: list[str]) -> float:
    """Fraction of answer content keywords present in the cited sources."""
    answer_words = keywords(answer)
    if not answer_words:
        return 0.0
    source_words: set[str] = set()
    for source in sources:
        source_words |= keywords(source)
    if not source_words:
        return 0.0
    return len(answer_words & source_words) / len(answer_words)


def sentence_groundedness(answer: str, sources: list[str]) -> tuple[float, list[str]]:
    """Score how well each answer sentence is supported by the sources.

    Returns ``(ratio, ungrounded_sentences)``. A sentence counts as grounded
    when a reasonable share of its content words appear in the sources.
    """
    sentences = [
        sentence.strip()
        for sentence in re.split(r"(?<=[.!?])\s+", answer.strip())
        if sentence.strip()
    ]
    if not sentences:
        return 0.0, []

    grounded = 0
    ungrounded: list[str] = []
    for sentence in sentences:
        words = keywords(sentence)
        if not words:
            grounded += 1
            continue
        source_words = set()
        for source in sources:
            source_words |= keywords(source)
        contained = len(words & source_words) / len(words)
        if contained >= 0.5:
            grounded += 1
        else:
            ungrounded.append(sentence)

    return grounded / len(sentences), ungrounded


def detect_no_answer(answer: str) -> bool:
    """Detect an explicit 'insufficient information' style response."""
    lowered = answer.lower()
    return any(marker in lowered for marker in NO_ANSWER_MARKERS)


def assess_sufficiency(
    evidence: list[Evidence],
    min_score: float = 0.0,
    question: str | None = None,
) -> tuple[bool, str]:
    """Decide whether retrieved evidence is enough to answer from.

    ``question`` enables a model-agnostic check: if none of the question's
    content terms occur anywhere in the evidence, the chunks are not actually
    about the question and must not be used as grounds for an answer. This
    keeps out-of-scope questions refused regardless of embedding scale.
    """
    if not evidence:
        return False, "no_relevant_sources"

    best = max(item.score for item in evidence)
    usable = [item for item in evidence if item.score >= min_score]
    if not usable:
        return False, "below_score_threshold"

    total_chars = sum(len(item.content) for item in usable)
    if total_chars < 40:
        return False, "insufficient_content"

    if best <= 0 and min_score <= 0:
        # Zero scores mean neither retriever found anything meaningful.
        return False, "no_retrieval_signal"

    if question and question.strip():
        question_words = keywords(question)
        evidence_words: set[str] = set()
        for item in usable:
            evidence_words |= keywords(item.content)
        # A single generic shared word (e.g. "company") is not evidence that a
        # passage is about the question, so require at least two content words.
        if len(question_words & evidence_words) < 2:
            return False, "no_term_overlap"

    return True, "sufficient"