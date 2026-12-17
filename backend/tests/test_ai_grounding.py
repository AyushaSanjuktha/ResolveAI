"""Unit tests for grounding: citation extraction, validation, sufficiency."""

import uuid

import pytest

from app.ai import grounding
from app.ai.grounding import Evidence


def make_evidence(index: int, content: str, score: float = 1.0, **meta) -> Evidence:
    return Evidence(
        index=index,
        chunk_id=str(uuid.uuid4()),
        document_id=str(uuid.uuid4()),
        document_title=meta.get("document_title", "Policy.txt"),
        source_ref=meta.get("source_ref", "Policy.txt"),
        content=content,
        score=score,
        rank=index,
        metadata=meta,
    )


def test_evidence_location_label_variants() -> None:
    assert make_evidence(1, "x", page_number=3).location_label == "page 3"
    assert make_evidence(1, "x", row_number=214).location_label == "row 214"
    labelled = make_evidence(1, "x", section_title="VPN access")
    assert labelled.location_label == "section 'VPN access'"
    assert make_evidence(1, "x", chunk_index=7).location_label == "chunk 7"


def test_extract_citation_markers_in_order() -> None:
    markers = grounding.extract_citation_markers("Get 12 days [1] and 8 [2].")
    assert markers == [1, 2]
    assert grounding.extract_citation_markers("Dupe [1] twice [1].") == [1, 1]
    assert grounding.extract_citation_markers("No citations here.") == []


def test_context_block_round_trips_through_parser() -> None:
    evidence = [
        make_evidence(1, "Twelve casual leave days.", page_number=2),
        make_evidence(2, "VPN must be approved.", row_number=5),
    ]
    block = grounding.build_context_block(evidence)
    parsed = grounding.parse_evidence_blocks(block)

    assert len(parsed) == 2
    assert parsed[0][0] == 1
    assert "Twelve casual leave days." in parsed[0][1]
    assert parsed[1][0] == 2
    assert "VPN must be approved." in parsed[1][1]


def test_parse_evidence_blocks_ignores_malformed_content() -> None:
    malformed = (
        f"{grounding.SOURCE_OPEN}1>\nreal block\n{grounding.SOURCE_CLOSE}\n"
        "text with no tags"
    )
    parsed = grounding.parse_evidence_blocks(malformed)
    assert len(parsed) == 1
    assert parsed[0][0] == 1


def test_detect_no_answer_phrases() -> None:
    refusal = "The knowledge base does not contain sufficient information."
    assert grounding.detect_no_answer(refusal)
    cannot = "I cannot answer this from the provided context."
    assert grounding.detect_no_answer(cannot)
    assert not grounding.detect_no_answer("Employees receive 12 days of casual leave [1].")


def test_assess_sufficiency_rejects_empty_evidence() -> None:
    sufficient, reason = grounding.assess_sufficiency([])
    assert sufficient is False
    assert reason == "no_relevant_sources"


def test_assess_sufficiency_rejects_thin_content() -> None:
    sufficient, reason = grounding.assess_sufficiency([make_evidence(1, "Too short.")])
    assert sufficient is False
    assert reason == "insufficient_content"


def test_assess_sufficiency_rejects_zero_score() -> None:
    substantial = " ".join(f"word{i}" for i in range(20))
    sufficient, reason = grounding.assess_sufficiency([make_evidence(1, substantial, score=0.0)])
    assert sufficient is False
    assert reason == "no_retrieval_signal"


def test_assess_sufficiency_accepts_good_evidence() -> None:
    substantial = "Employees get twelve days of casual leave per calendar year."
    sufficient, reason = grounding.assess_sufficiency([make_evidence(1, substantial, score=3.5)])
    assert sufficient is True
    assert reason == "sufficient"


def test_assess_sufficiency_honours_score_threshold() -> None:
    substantial = "Employees get twelve days of casual leave per calendar year."
    sufficient, reason = grounding.assess_sufficiency(
        [make_evidence(1, substantial, score=1.0)], min_score=2.0
    )
    assert sufficient is False
    assert reason == "below_score_threshold"


def test_sentence_groundedness_flags_unsupported_sentences() -> None:
    sources = ["Employees receive twelve days of casual leave per calendar year."]
    answer = (
        "Employees receive twelve days of casual leave per calendar year. "
        "The cafeteria serves sushi on Fridays and parking costs one hundred rupees."
    )
    ratio, ungrounded = grounding.sentence_groundedness(answer, sources)
    assert 0.0 < ratio < 1.0
    assert len(ungrounded) == 1
    assert "cafeteria" in ungrounded[0].lower()


def test_sentence_groundedness_all_grounded() -> None:
    sources = ["Employees receive twelve days of casual leave per calendar year."]
    answer = "Employees receive twelve days of casual leave per calendar year."
    ratio, ungrounded = grounding.sentence_groundedness(answer, sources)
    assert ratio == pytest.approx(1.0)
    assert ungrounded == []


def test_sentence_groundedness_empty_answer() -> None:
    assert grounding.sentence_groundedness("   ", ["source text"]) == (0.0, [])


def test_overlap_ratio_edges() -> None:
    assert grounding.overlap_ratio("", []) == 0.0
    assert grounding.overlap_ratio("completely unrelated claims here", ["leave policy"]) == 0.0
    assert grounding.overlap_ratio("leave policy applies", ["leave policy"]) > 0.0


def test_evidence_from_search_numbers_and_orders_by_rank() -> None:
    from types import SimpleNamespace

    results = [
        SimpleNamespace(
            chunk_id=str(uuid.uuid4()),
            document_id=str(uuid.uuid4()),
            content="second",
            score=1.0,
            rank=2,
            metadata={"original_filename": "B.txt"},
        ),
        SimpleNamespace(
            chunk_id=str(uuid.uuid4()),
            document_id=str(uuid.uuid4()),
            content="first",
            score=2.0,
            rank=1,
            metadata={"original_filename": "A.txt"},
        ),
    ]
    evidence = grounding.evidence_from_search(results)
    assert [item.index for item in evidence] == [1, 2]
    assert evidence[0].document_title == "A.txt"
    assert evidence[1].document_title == "B.txt"


def test_evidence_from_search_missing_metadata_fallback() -> None:
    from types import SimpleNamespace

    results = [
        SimpleNamespace(
            chunk_id=str(uuid.uuid4()),
            document_id=str(uuid.uuid4()),
            content="missing metadata",
            score=0.9,
            rank=1,
            metadata=None,
        ),
    ]
    evidence = grounding.evidence_from_search(results)
    assert len(evidence) == 1
    assert evidence[0].document_title == "Unknown document"
    assert evidence[0].location_label == "chunk ?"
