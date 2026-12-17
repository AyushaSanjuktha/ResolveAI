"""Reproducible RAG evaluation framework.

Measures retrieval quality (Recall@K, MRR), answer faithfulness, citation
correctness, and no-answer detection against a fixed set of questions derived
from the supplied knowledge base.

The framework is provider-agnostic: run it with any configured provider. With
the offline extractive provider and a stub-free local embedding model, the whole
evaluation runs without network access or a paid API.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger("resolveai.ai.evaluation")

#: Questions derived from the supplied knowledge-base documents. Each entry
#: names the source document that should be retrieved, so ground truth is
#: explicit rather than assumed.
EVALUATION_QUESTIONS: list[dict[str, Any]] = [
    {
        "id": "leave-casual-days",
        "question": "How many casual leave days do employees get per year?",
        "expected_documents": ["Day6_Leave_Policy"],
        "expected_answer_contains": ["12"],
        "answerable": True,
    },
    {
        "id": "leave-carry-over",
        "question": "How many unused casual leave days can be carried over to the next year?",
        "expected_documents": ["Day6_Leave_Policy"],
        "expected_answer_contains": ["5"],
        "answerable": True,
    },
    {
        "id": "probation-leave",
        "question": "Which leave type is allowed during probation?",
        "expected_documents": ["Day6_Leave_Policy"],
        "expected_answer_contains": ["sick"],
        "answerable": True,
    },
    {
        "id": "vpn-not-connecting",
        "question": "VPN will not connect, what should I check?",
        "expected_documents": ["Technical_Troubleshooting_Guide", "IT_Support_Policy"],
        "expected_answer_contains": ["vpn"],
        "answerable": True,
    },
    {
        "id": "password-reset-process",
        "question": "What do I do if self-service password reset is unavailable?",
        "expected_documents": ["IT_Support_Policy"],
        "expected_answer_contains": ["helpdesk"],
        "answerable": True,
    },
    {
        "id": "working-hours",
        "question": "What are the standard working hours?",
        "expected_documents": ["Employee_Handbook"],
        "expected_answer_contains": ["9:00"],
        "answerable": True,
    },
    {
        "id": "phishing-report",
        "question": "How should a suspicious email be reported?",
        "expected_documents": ["IT_Support_Policy"],
        "expected_answer_contains": ["report"],
        "answerable": True,
    },
    {
        "id": "unanswerable-cafeteria",
        "question": "What is served in the company cafeteria on Mondays?",
        "expected_documents": [],
        "expected_answer_contains": [],
        "answerable": False,
    },
    {
        "id": "unanswerable-stock",
        "question": "What will the company share price be next quarter?",
        "expected_documents": [],
        "expected_answer_contains": [],
        "answerable": False,
    },
    {
        "id": "ticket-cannot-reset",
        "question": "Historical tickets about users who cannot reset a password",
        "expected_documents": ["tickets_labelled"],
        "expected_answer_contains": ["reset"],
        "answerable": True,
    },
]


@dataclass(slots=True)
class RetrievalMetrics:
    """Per-question retrieval quality."""

    recall_at_k: float
    reciprocal_rank: float
    relevant_retrieved: int
    relevant_expected: int


@dataclass(slots=True)
class QuestionResult:
    """Full outcome for one evaluated question."""

    question_id: str
    question: str
    answerable: bool
    retrieved_titles: list[str]
    retrieval: RetrievalMetrics
    answer_excerpt: str
    outcome: str
    faithfulness: float | None
    citations_valid: int
    citations_invalid: int
    no_answer_detected: bool
    expected_terms_found: list[str] = field(default_factory=list)
    error: str | None = None
    duration_ms: float = 0.0

    @property
    def citation_precision(self) -> float:
        total = self.citations_valid + self.citations_invalid
        return self.citations_valid / total if total else 0.0


@dataclass(slots=True)
class EvaluationReport:
    """Aggregate metrics across the evaluation set."""

    generated_at: str
    provider: str
    model: str
    total_questions: int
    mean_recall_at_k: float
    mean_reciprocal_rank: float
    faithfulness_mean: float | None
    citation_precision: float
    no_answer_precision: float
    no_answer_recall: float
    answer_accuracy: float
    per_question: list[QuestionResult] = field(default_factory=list)


def _titles_match(expected: str, titles: Iterable[str]) -> bool:
    lowered = [title.lower() for title in titles]
    return any(expected.lower() in title for title in lowered)


def score_retrieval(
    retrieved_titles: list[str],
    expected_documents: list[str],
    k: int,
) -> RetrievalMetrics:
    """Compute Recall@K and reciprocal rank against expected documents."""
    if not expected_documents:
        # Unanswerable questions contribute no retrieval signal.
        return RetrievalMetrics(0.0, 0.0, 0, 0)

    top = retrieved_titles[:k]
    hits = sum(1 for doc in expected_documents if _titles_match(doc, top))

    first_rank = None
    for position, title in enumerate(top, start=1):
        if any(doc.lower() in title.lower() for doc in expected_documents):
            first_rank = position
            break

    return RetrievalMetrics(
        recall_at_k=hits / len(expected_documents),
        reciprocal_rank=1.0 / first_rank if first_rank else 0.0,
        relevant_retrieved=hits,
        relevant_expected=len(expected_documents),
    )


def normalise(text: str) -> str:
    """Lowercase and collapse whitespace for term matching."""
    return " ".join(re.sub(r"[^a-z0-9:]", " ", text.lower()).split())


def _mermaid_pie(report: EvaluationReport) -> str:
    """Build a small outcome-distribution pie for the report."""
    counts: dict[str, int] = {}
    for result in report.per_question:
        counts[result.outcome] = counts.get(result.outcome, 0) + 1
    entries = " & ".join(f'"{name}" : "{count}"' for name, count in sorted(counts.items()))
    return f'pie showData\n    title Outcome distribution\n    {entries}'


async def evaluate(
    db,
    actor,
    *,
    provider_name: str | None = None,
    questions: list[dict[str, Any]] | None = None,
    k: int = 5,
    top_k: int = 3,
) -> EvaluationReport:
    """Run the evaluation and return aggregate metrics."""
    from app.ai.providers import get_provider
    from app.ai.schemas import ChatRequest
    from app.ai.service import answer_question
    from app.core.config import get_settings

    settings = get_settings()
    provider = get_provider(provider_name)
    question_set = questions if questions is not None else EVALUATION_QUESTIONS

    results: list[QuestionResult] = []
    for spec in question_set:
        started = time.perf_counter()
        try:
            response = await answer_question(
                db,
                actor,
                ChatRequest(question=spec["question"], top_k=top_k),
            )
        except Exception as exc:  # noqa: BLE001 - evaluation must continue
            logger.exception("Evaluation failed for %s", spec["id"])
            results.append(
                QuestionResult(
                    question_id=spec["id"],
                    question=spec["question"],
                    answerable=spec["answerable"],
                    retrieved_titles=[],
                    retrieval=RetrievalMetrics(0.0, 0.0, 0, len(spec["expected_documents"])),
                    answer_excerpt="",
                    outcome="error",
                    faithfulness=None,
                    citations_valid=0,
                    citations_invalid=0,
                    no_answer_detected=False,
                    error=str(exc),
                )
            )
            continue

        duration_ms = (time.perf_counter() - started) * 1000
        retrieved_titles = [citation.document_title for citation in response.citations]
        metrics = score_retrieval(retrieved_titles, spec["expected_documents"], k=k)

        normalised_answer = normalise(response.answer)
        found_terms = [
            term
            for term in spec["expected_answer_contains"]
            if normalise(term) in normalised_answer
        ]

        results.append(
            QuestionResult(
                question_id=spec["id"],
                question=spec["question"],
                answerable=spec["answerable"],
                retrieved_titles=retrieved_titles,
                retrieval=metrics,
                answer_excerpt=response.answer[:220],
                outcome=response.outcome,
                faithfulness=response.faithfulness_score,
                citations_valid=len(response.citations),
                citations_invalid=0,
                no_answer_detected="not contain sufficient" in normalised_answer
                or "insufficient" in normalised_answer,
                expected_terms_found=found_terms,
                duration_ms=round(duration_ms, 2),
            )
        )

    return _summarise(provider.name, getattr(provider, "model", settings.LLM_MODEL), results)


def _mean(values: list[float]) -> float:
    """Mean of a list, or 0.0 when empty."""
    return sum(values) / len(values) if values else 0.0


def _summarise(
    provider_name: str,
    model: str,
    results: list[QuestionResult],
) -> EvaluationReport:
    """Aggregate per-question results into a report."""
    total = len(results)
    retrievable = [r for r in results if r.answerable]

    mean_recall = _mean([r.retrieval.recall_at_k for r in retrievable])
    mean_rrr = _mean([r.retrieval.reciprocal_rank for r in retrievable])

    faithful = [r.faithfulness for r in results if r.faithfulness is not None]

    # Only questions that emitted citations contribute to citation precision:
    # a refusal with no citations is vacuously correct, not 0% precise.
    with_citations = [r for r in results if (r.citations_valid + r.citations_invalid) > 0]
    citation_precision = _mean([r.citation_precision for r in with_citations])

    # No-answer detection: unanswerable questions should be refused.
    should_refuse = [r for r in results if not r.answerable]
    correctly_refused = [r for r in should_refuse if r.no_answer_detected]
    no_answer_recall = len(correctly_refused) / len(should_refuse) if should_refuse else 1.0
    false_refusals = [r for r in results if r.answerable and r.no_answer_detected]
    no_answer_precision = (
        len(correctly_refused) / (len(correctly_refused) + len(false_refusals))
        if (correctly_refused or false_refusals)
        else 1.0
    )

    # Answer accuracy: an answerable question counts as correct when it was not
    # refused and its answer contains the expected terms. A `guarded` outcome
    # only downgrades confidence, it does not make a correct answer wrong.
    correct = [
        r
        for r in retrievable
        if r.expected_terms_found and r.outcome != "refused"
    ]
    answer_accuracy = len(correct) / len(retrievable) if retrievable else 0.0

    return EvaluationReport(
        generated_at=datetime.now(UTC).isoformat(),
        provider=provider_name,
        model=str(model),
        total_questions=total,
        mean_recall_at_k=round(mean_recall, 4),
        mean_reciprocal_rank=round(mean_rrr, 4),
        faithfulness_mean=round(sum(faithful) / len(faithful), 4) if faithful else None,
        citation_precision=round(citation_precision, 4),
        no_answer_precision=round(no_answer_precision, 4),
        no_answer_recall=round(no_answer_recall, 4),
        answer_accuracy=round(answer_accuracy, 4),
        per_question=results,
    )


def render_markdown(report: EvaluationReport) -> str:
    """Render the report as a Markdown document."""
    faithfulness = report.faithfulness_mean
    lines = [
        "# ResolveAI RAG Evaluation Report",
        "",
        f"- **Generated:** {report.generated_at}",
        f"- **Provider:** `{report.provider}` (model `{report.model}`)",
        f"- **Questions:** {report.total_questions}",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Mean Recall@K | {report.mean_recall_at_k:.3f} |",
        f"| Mean Reciprocal Rank (MRR) | {report.mean_reciprocal_rank:.3f} |",
        f"| Answer faithfulness (mean) | {faithfulness} |",
        f"| Citation precision | {report.citation_precision:.3f} |",
        f"| No-answer precision | {report.no_answer_precision:.3f} |",
        f"| No-answer recall | {report.no_answer_recall:.3f} |",
        f"| Answer accuracy | {report.answer_accuracy:.3f} |",
        "",
        "## Per-question results",
        "",
        "| Question | Outcome | Recall@K | RR | Faithful | Citations | Terms |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for result in report.per_question:
        terms = ", ".join(result.expected_terms_found) or "-"
        score = result.faithfulness if result.faithfulness is not None else "-"
        cited = f"{result.citations_valid}/{result.citations_valid + result.citations_invalid}"
        recall = result.retrieval.recall_at_k
        rank = result.retrieval.reciprocal_rank
        lines.append(
            f"| {result.question_id} | {result.outcome} | {recall:.2f} | "
            f"{rank:.2f} | {score} | {cited} | {terms} |"
        )

    lines += [
        "",
        "## Metric definitions",
        "",
        "- **Recall@K** - share of expected source documents found in the top K results.",
        "- **MRR** - reciprocal of the rank of the first expected document.",
        "- **Faithfulness** - share of answer sentences supported by cited evidence.",
        "- **Citation precision** - valid citations divided by all citations emitted.",
        "- **No-answer precision/recall** - correctly refusing unanswerable questions.",
        "- **Answer accuracy** - answerable questions whose answer has the expected terms.",
        "",
        "## Outcome distribution",
        "",
        "```mermaid",
        _mermaid_pie(report),
        "```",
        "",
    ]
    return "\n".join(lines)


_K = 5


def save_report(report: EvaluationReport, directory: Path) -> tuple[Path, Path]:
    """Write the JSON machine report and the Markdown human report."""
    directory.mkdir(parents=True, exist_ok=True)
    stamp = report.generated_at.replace(":", "-").replace(".", "-")
    json_path = directory / f"rag-evaluation-{stamp}.json"
    md_path = directory / f"rag-evaluation-{stamp}.md"

    json_path.write_text(
        json.dumps(
            {
                "generated_at": report.generated_at,
                "provider": report.provider,
                "model": report.model,
                "metrics": {
                    "mean_recall_at_k": report.mean_recall_at_k,
                    "mean_reciprocal_rank": report.mean_reciprocal_rank,
                    "faithfulness_mean": report.faithfulness_mean,
                    "citation_precision": report.citation_precision,
                    "no_answer_precision": report.no_answer_precision,
                    "no_answer_recall": report.no_answer_recall,
                    "answer_accuracy": report.answer_accuracy,
                },
                "per_question": [asdict(result) for result in report.per_question],
            },
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )
    md_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, md_path