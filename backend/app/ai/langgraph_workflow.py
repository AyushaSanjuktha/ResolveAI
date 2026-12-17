"""LangGraph workflow for grounded answering.

Flow::

    START -> retrieve -> assess_context -+-> refuse
                                         `-> generate -> validate_citations -> respond
                                                     (errors) -> error_state

The graph reuses the existing hybrid retrieval service and provider
abstraction; it orchestrates them, it does not re-implement them.
"""

from __future__ import annotations

import logging
import time
from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from app.ai import grounding, guardrails
from app.ai.prompts import build_refusal, build_system_prompt
from app.ai.providers import get_provider
from app.models.enums import AnswerOutcome

logger = logging.getLogger("resolveai.ai.workflow")

MAX_TRACE_STEPS = 32


class GraphState(TypedDict, total=False):
    """Typed state carried across the workflow nodes."""

    question: str
    normalised_question: str
    conversation_history: list[dict[str, str]]
    evidence: list[grounding.Evidence]
    context_block: str
    sufficient: bool
    sufficiency_reason: str
    answer: str
    provider: str
    model: str
    cited_indices: list[int]
    citations: list[dict[str, Any]]
    invalid_citations: list[int]
    faithfulness: float | None
    ungrounded_sentences: list[str]
    injection_report: str
    outcome: AnswerOutcome
    refusal_reason: str | None
    error: str | None
    trace: Annotated[list[dict[str, Any]], _append_trace]


def _append_trace(
    existing: list[dict[str, Any]],
    new: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """LangGraph reducer accumulating trace entries across nodes."""
    combined = [*existing, *new]
    return combined[-MAX_TRACE_STEPS:]


def _trace(state: GraphState, node: str, status: str, detail: str | None = None) -> list[dict]:
    """Return one trace entry; appended by the :func:`_append_trace` reducer."""
    return [{"node": node, "status": status, "detail": detail, "at": time.time()}]


def _screen_input(state: GraphState) -> dict[str, Any]:
    """Validate the question and screen it for injection attempts."""
    question = state["question"]
    try:
        normalised = guardrails.validate_question(
            question, max_chars=guardrails.MAX_QUESTION_CHARS
        )
    except ValueError as exc:
        return {
            "outcome": AnswerOutcome.GUARDED,
            "refusal_reason": "invalid_question",
            "error": str(exc),
            "answer": "",
            "trace": _trace(state, "screen_input", "rejected", str(exc))[:MAX_TRACE_STEPS],
        }

    report = guardrails.screen_for_injection(normalised)
    if report.is_suspicious:
        logger.warning("Prompt-injection indicators in user input: %s", report.summary)
        return {
            "normalised_question": normalised,
            "outcome": AnswerOutcome.GUARDED,
            "refusal_reason": "prompt_injection_detected",
            "answer": (
                "Your request could not be processed because it matches patterns "
                "associated with prompt-injection attempts."
            ),
            "injection_report": report.summary,
            "trace": _trace(
                state, "screen_input", "flagged", report.summary
            )[:MAX_TRACE_STEPS],
        }

    return {
        "normalised_question": normalised,
        "injection_report": report.summary,
        "trace": _trace(state, "screen_input", "ok")[:MAX_TRACE_STEPS],
    }


def retrieve_node(retrieve_fn) -> Any:
    """Build the retrieve node around an injected retrieval callable.

    ``retrieve_fn`` is a coroutine function with signature
    ``(question, state) -> list[Evidence]``.
    """

    async def _node(state: GraphState) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            evidence = await retrieve_fn(state["normalised_question"], state)
        except Exception as exc:  # noqa: BLE001 - workflow must not crash the request
            logger.exception("Retrieval node failed")
            return {
                "outcome": AnswerOutcome.ERROR,
                "error": f"retrieval_failed: {exc}",
                "answer": "",
                "trace": _trace(state, "retrieve", "error", str(exc))[:MAX_TRACE_STEPS],
            }

        duration_ms = (time.perf_counter() - started) * 1000
        context = grounding.build_context_block(evidence)
        return {
            "evidence": evidence,
            "context_block": context,
            "trace": _trace(
                state,
                "retrieve",
                "ok",
                f"{len(evidence)} chunks in {duration_ms:.0f}ms",
            )[:MAX_TRACE_STEPS],
        }

    return _node


def assess_context_node(state: GraphState) -> dict[str, Any]:
    """Decide whether the retrieved evidence can support an answer."""
    evidence = state.get("evidence") or []
    sufficient, reason = grounding.assess_sufficiency(
        evidence,
        min_score=state.get("min_evidence_score", 0.0),
        question=state.get("normalised_question"),
    )
    return {
        "sufficient": sufficient,
        "sufficiency_reason": reason,
        "trace": _trace(
            state, "assess_context", "ok" if sufficient else "insufficient", reason
        )[:MAX_TRACE_STEPS],
    }


def generate_node(provider_name: str | None = None) -> Any:
    """Build the generation node using the configured provider."""

    def _node(state: GraphState) -> dict[str, Any]:
        provider = get_provider(provider_name)
        # The context block is already sanitised per chunk by
        # grounding.build_context_block, so it must not be re-processed here:
        # that would strip the source delimiters providers rely on.
        context = state["context_block"]
        question = guardrails.sanitise_retrieved_text(state["normalised_question"])
        history = [
            {"role": message.get("role", "user"), "content": str(message.get("content", ""))}
            for message in state.get("conversation_history") or []
        ]

        try:
            result = provider.generate(
                system_prompt=build_system_prompt(),
                context=context,
                question=question,
                history=history,
            )
        except Exception as exc:  # noqa: BLE001 - provider failures degrade gracefully
            logger.exception("Answer generation failed")
            return {
                "outcome": AnswerOutcome.ERROR,
                "error": f"generation_failed: {exc}",
                "answer": "",
                "trace": _trace(state, "generate", "error", str(exc))[:MAX_TRACE_STEPS],
            }

        answer = guardrails.sanitise_retrieved_text(result.text).strip()
        return {
            "answer": answer,
            "provider": result.provider,
            "model": result.model,
            "trace": _trace(
                state, "generate", "ok", f"{provider.name}: {len(answer)} chars"
            )[:MAX_TRACE_STEPS],
        }

    return _node


def validate_citations_node(state: GraphState) -> dict[str, Any]:
    """Validate citation markers, compute faithfulness, and set the outcome."""
    answer = state.get("answer") or ""
    evidence = state.get("evidence") or []

    cited = grounding.extract_citation_markers(answer)
    valid_indices = {item.index for item in evidence}
    invalid = sorted({index for index in cited if index not in valid_indices})

    used_evidence = [item for item in evidence if item.index in set(cited) or not cited]
    sources = [item.content for item in used_evidence]
    faithfulness, ungrounded = grounding.sentence_groundedness(answer, sources)

    citations = [
        {
            "source_index": item.index,
            "document_id": item.document_id,
            "chunk_id": item.chunk_id,
            "document_title": item.document_title,
            "location": item.location_label,
            "relevance_score": item.score,
            "is_cited": item.index in set(cited),
        }
        for item in evidence
    ]

    if grounding.detect_no_answer(answer):
        outcome = AnswerOutcome.REFUSED
        refusal_reason = "model_reported_insufficient_context"
    elif invalid:
        # A citation to a non-existent source is a hallucinated citation: keep
        # the answer but surface the failure for evaluation and monitoring.
        outcome = AnswerOutcome.GUARDED
        refusal_reason = "invalid_citation"
        logger.warning("Answer cited non-existent sources: %s", invalid)
    elif ungrounded:
        outcome = AnswerOutcome.GUARDED
        refusal_reason = "ungrounded_statement"
        logger.warning("Answer contains %d unsupported sentence(s)", len(ungrounded))
    else:
        outcome = AnswerOutcome.ANSWERED
        refusal_reason = None

    return {
        "cited_indices": sorted(set(cited)),
        "citations": citations,
        "invalid_citations": invalid,
        "faithfulness": faithfulness,
        "ungrounded_sentences": ungrounded,
        "outcome": outcome,
        "refusal_reason": refusal_reason,
        "trace": _trace(
            state,
            "validate_citations",
            "ok",
            f"cited={sorted(set(cited))} faithfulness={faithfulness:.2f}",
        )[:MAX_TRACE_STEPS],
    }


def refuse_node(state: GraphState) -> dict[str, Any]:
    """Return a safe refusal when evidence is insufficient."""
    reason = state.get("sufficiency_reason") or "insufficient_context"
    logger.info("Refusing to answer (%s)", reason)
    return {
        "answer": build_refusal(reason),
        "outcome": AnswerOutcome.REFUSED,
        "refusal_reason": reason,
        "citations": [],
        "faithfulness": None,
        "trace": _trace(state, "refuse", "ok", reason)[:MAX_TRACE_STEPS],
    }


def respond_node(state: GraphState) -> dict[str, Any]:
    """Terminal node producing the final response payload."""
    return {
        "outcome": state.get("outcome", AnswerOutcome.ANSWERED),
        "trace": _trace(
            state,
            "respond",
            "ok",
            str(state.get("outcome", AnswerOutcome.ANSWERED).value),
        )[:MAX_TRACE_STEPS],
    }


def error_node(state: GraphState) -> dict[str, Any]:
    """Terminal node for pipeline failures."""
    return {
        "answer": "The request could not be completed. Please retry.",
        "outcome": AnswerOutcome.ERROR,
        "trace": _trace(state, "error", "ok", state.get("error") or "")[:MAX_TRACE_STEPS],
    }


def _route_after_assess(state: GraphState) -> Literal["generate", "refuse"]:
    return "generate" if state.get("sufficient") else "refuse"


def _route_after_retrieve(state: GraphState) -> Literal["assess_context", "error"]:
    """Stop the workflow when retrieval itself failed."""
    if state.get("outcome") == AnswerOutcome.ERROR:
        return "error"
    return "assess_context"


def _route_after_generate(state: GraphState) -> Literal["validate_citations", "error"]:
    return "error" if state.get("outcome") == AnswerOutcome.ERROR else "validate_citations"


def _route_after_screen(state: GraphState) -> Literal["retrieve", "respond"]:
    if state.get("outcome") in (AnswerOutcome.GUARDED, AnswerOutcome.ERROR):
        return "respond"
    return "retrieve"


def build_workflow(retrieve_fn) -> Any:
    """Compile the LangGraph state machine with a caller-supplied retriever."""
    graph = StateGraph(GraphState)

    graph.add_node("screen_input", _screen_input)
    graph.add_node("retrieve", retrieve_node(retrieve_fn))
    graph.add_node("assess_context", assess_context_node)
    graph.add_node("generate", generate_node())
    graph.add_node("validate_citations", validate_citations_node)
    graph.add_node("refuse", refuse_node)
    graph.add_node("respond", respond_node)
    graph.add_node("error", error_node)

    graph.add_edge(START, "screen_input")
    graph.add_conditional_edges(
        "screen_input",
        _route_after_screen,
        {"retrieve": "retrieve", "respond": "respond"},
    )
    graph.add_conditional_edges(
        "retrieve",
        _route_after_retrieve,
        {"assess_context": "assess_context", "error": "error"},
    )
    graph.add_conditional_edges(
        "assess_context",
        _route_after_assess,
        {"generate": "generate", "refuse": "refuse"},
    )
    graph.add_conditional_edges(
        "generate",
        _route_after_generate,
        {"validate_citations": "validate_citations", "error": "error"},
    )
    graph.add_edge("validate_citations", "respond")
    graph.add_edge("refuse", "respond")
    graph.add_edge("error", "respond")
    graph.add_edge("respond", END)

    return graph.compile()