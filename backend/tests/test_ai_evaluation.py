"""Tests for the evaluation framework, and the Google provider with a stub SDK."""

import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.evaluation import (
    EvaluationReport,
    QuestionResult,
    RetrievalMetrics,
    _mean,
    _summarise,
    evaluate,
    normalise,
    render_markdown,
    save_report,
    score_retrieval,
)
from app.core.config import get_settings
from app.models.enums import UserRole
from app.models.knowledge import DocumentChunk, KnowledgeDocument

LEAVE_TEXT = (
    "Every employee gets 12 days of casual leave and 8 days of sick leave per "
    "calendar year. Casual leave must be applied for at least 2 working days "
    "in advance and may be carried over up to 5 days."
)
VPN_TEXT = (
    "Employees who need remote access should use the company-approved VPN "
    "client. If the VPN fails, record the error message and contact IT support."
)


async def ingest_document(
    db: AsyncSession, title: str, contents: list[str], category: str = "general"
) -> KnowledgeDocument:
    import hashlib

    doc = KnowledgeDocument(
        title=title,
        original_filename=f"{title}.txt",
        stored_filename=uuid.uuid4().hex,
        file_type="txt",
        category=category,
        source=f"{title}.txt",
        file_size_bytes=400,
        content_hash=hashlib.md5(title.encode()).hexdigest(),
        status="completed",
        chunk_count=len(contents),
    )
    db.add(doc)
    await db.flush()
    for index, content in enumerate(contents):
        db.add(
            DocumentChunk(
                document_id=doc.id,
                chunk_index=index,
                category=category,
                content=content,
                content_hash=hashlib.md5(content.encode()).hexdigest(),
                token_count=len(content.split()),
                source=f"{title}.txt",
                metadata_json={
                    "original_filename": f"{title}.txt",
                    "source": f"{title}.txt",
                    "chunk_index": index,
                },
                embedding=[0.1] * 384,
            )
        )
    await db.commit()
    await db.refresh(doc)
    return doc


@pytest.fixture
def fake_models(monkeypatch: pytest.MonkeyPatch):
    import app.rag.embeddings as embeddings_module

    def fake_embed(texts):
        for text in texts:
            seed = sum(ord(c) for c in text)
            yield [((seed + i) % 97) / 97.0 for i in range(384)]

    def fake_rerank(query, documents):
        # Stand in for a cross-encoder: passages sharing content words with the
        # question score high, unrelated passages score below zero.
        from app.ai.grounding import keywords

        question_words = keywords(query)
        for document in documents:
            if len(question_words & keywords(document)) >= 2:
                yield 3.0
            else:
                yield -6.0

    monkeypatch.setattr(
        embeddings_module, "_EMBEDDING_MODEL", SimpleNamespace(embed=fake_embed)
    )
    monkeypatch.setattr(
        embeddings_module, "_RERANKER_MODEL", SimpleNamespace(rerank=fake_rerank)
    )


@pytest.fixture(autouse=True)
def offline_provider(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LLM_PROVIDER", "extractive")
    monkeypatch.setenv("APP_ENV", "testing")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class TestPureMetricFunctions:
    def test_normalise(self) -> None:
        assert normalise("Hello, World! 123") == "hello world 123"

    def test_mean_empty_and_values(self) -> None:
        assert _mean([]) == 0.0
        assert _mean([1.0, 2.0, 3.0]) == pytest.approx(2.0)

    def test_score_retrieval_full_recall_and_rank_one(self) -> None:
        metrics = score_retrieval(["Day6_Leave_Policy.txt"], ["Day6_Leave_Policy"], k=5)
        assert metrics.recall_at_k == 1.0
        assert metrics.reciprocal_rank == 1.0
        assert metrics.relevant_retrieved == 1

    def test_score_retrieval_partial_recall(self) -> None:
        titles = ["IT_Support_Policy.txt", "Unrelated.txt"]
        metrics = score_retrieval(
            titles,
            ["IT_Support_Policy", "Day6_Leave_Policy"],
            k=5,
        )
        assert metrics.recall_at_k == 0.5
        assert metrics.reciprocal_rank == 1.0

    def test_score_retrieval_no_match_gives_zero(self) -> None:
        metrics = score_retrieval(["Unrelated.txt"], ["Day6_Leave_Policy"], k=5)
        assert metrics.recall_at_k == 0.0
        assert metrics.reciprocal_rank == 0.0

    def test_score_retrieval_respects_k_cutoff(self) -> None:
        titles = ["A.txt", "Day6_Leave_Policy.txt"]
        metrics = score_retrieval(titles, ["Day6_Leave_Policy"], k=1)
        assert metrics.recall_at_k == 0.0
        assert metrics.reciprocal_rank == 0.0

    def test_unanswerable_question_contributes_no_signal(self) -> None:
        metrics = score_retrieval(["Anything.txt"], [], k=5)
        assert metrics.recall_at_k == 0.0
        assert metrics.relevant_expected == 0


class TestSummarise:
    def _result(self, qid, answerable, recall, rrr, outcome, terms, refused=False):
        return QuestionResult(
            question_id=qid,
            question=f"question {qid}",
            answerable=answerable,
            retrieved_titles=["X.txt"] if answerable else [],
            retrieval=RetrievalMetrics(recall, rrr, 1 if recall else 0, 1),
            answer_excerpt="answer",
            outcome=outcome,
            faithfulness=0.8,
            citations_valid=3,
            citations_invalid=1,
            no_answer_detected=refused,
            expected_terms_found=terms,
        )

    def test_aggregates_are_computed_over_answerable_questions(self) -> None:
        results = [
            self._result("a", True, 1.0, 1.0, "answered", ["12"]),
            self._result("b", True, 0.0, 0.0, "answered", []),
        ]
        report = _summarise("extractive", "model", results)
        assert report.mean_recall_at_k == pytest.approx(0.5)
        assert report.mean_reciprocal_rank == pytest.approx(0.5)
        # Only the two questions that emitted citations count
        assert report.citation_precision == pytest.approx(0.75)
        # q1 has the expected term and was not refused; q2 does not
        assert report.answer_accuracy == pytest.approx(0.5)

    def test_no_answer_metrics_distinguish_refusal_correctness(self) -> None:
        results = [
            self._result("u1", False, 0.0, 0.0, "refused", [], refused=True),
            self._result("u2", False, 0.0, 0.0, "refused", [], refused=True),
            self._result("a1", True, 1.0, 1.0, "answered", ["x"], refused=False),
        ]
        report = _summarise("extractive", "model", results)
        assert report.no_answer_recall == 1.0
        assert report.no_answer_precision == 1.0

    def test_false_positive_refusal_lowers_precision(self) -> None:
        results = [
            self._result("u1", False, 0.0, 0.0, "refused", [], refused=True),
            self._result("a1", True, 1.0, 1.0, "answered", ["x"], refused=True),
        ]
        report = _summarise("extractive", "model", results)
        assert report.no_answer_precision == pytest.approx(0.5)
        assert report.no_answer_recall == 1.0

    def test_empty_results_do_not_divide_by_zero(self) -> None:
        report = _summarise("extractive", "model", [])
        assert report.mean_recall_at_k == 0.0
        assert report.citation_precision == 0.0
        assert report.faithfulness_mean is None
        assert report.no_answer_precision == 1.0


class TestReportRendering:
    def _report(self) -> EvaluationReport:
        return EvaluationReport(
            generated_at="2026-12-16T00:00:00+00:00",
            provider="extractive",
            model="extractive-v1",
            total_questions=2,
            mean_recall_at_k=0.5,
            mean_reciprocal_rank=1.0,
            faithfulness_mean=0.8,
            citation_precision=1.0,
            no_answer_precision=1.0,
            no_answer_recall=0.5,
            answer_accuracy=0.5,
            per_question=[
                QuestionResult(
                    question_id="q1",
                    question="q1",
                    answerable=True,
                    retrieved_titles=["A.txt"],
                    retrieval=RetrievalMetrics(0.5, 1.0, 1, 2),
                    answer_excerpt="a",
                    outcome="answered",
                    faithfulness=0.8,
                    citations_valid=2,
                    citations_invalid=0,
                    no_answer_detected=False,
                    expected_terms_found=["12"],
                ),
            ],
        )

    def test_markdown_contains_metrics_and_table(self) -> None:
        text = render_markdown(self._report())
        assert "# ResolveAI RAG Evaluation Report" in text
        assert "Mean Recall@K" in text
        assert "| q1 | answered | 0.50 |" in text
        assert "Recall@K**" in text
        assert "mermaid" in text

    def test_reports_are_written_to_disk(self, tmp_path: Path) -> None:
        json_path, md_path = save_report(self._report(), tmp_path)
        assert json_path.exists() and md_path.exists()
        assert json_path.suffix == ".json"
        assert md_path.suffix == ".md"

        import json

        payload = json.loads(json_path.read_text(encoding="utf-8"))
        assert payload["provider"] == "extractive"
        assert payload["metrics"]["mean_recall_at_k"] == 0.5
        assert len(payload["per_question"]) == 1


class TestEvaluateEndToEnd:
    """End-to-end evaluation over a corpus matched to the question set."""

    QUESTIONS = [
        {
            "id": "leave-casual-days",
            "question": "How many casual leave days do employees get?",
            "expected_documents": ["Day6_Leave_Policy"],
            "expected_answer_contains": ["12"],
            "answerable": True,
        },
        {
            "id": "vpn-client",
            "question": "Which VPN client should employees use?",
            "expected_documents": ["IT_Support_Policy"],
            "expected_answer_contains": ["vpn"],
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
    ]

    async def test_answerable_questions_retrieve_the_right_documents(
        self,
        db_session: AsyncSession,
        create_user,
        fake_models,
    ) -> None:
        await ingest_document(
            db_session, "Day6_Leave_Policy", [LEAVE_TEXT], category="leave"
        )
        await ingest_document(
            db_session, "IT_Support_Policy", [VPN_TEXT], category="it_support"
        )
        actor = await create_user(role=UserRole.ADMIN, full_name="Evaluator")

        report = await evaluate(
            db_session, actor, questions=self.QUESTIONS, k=5, top_k=3
        )

        answerable = [r for r in report.per_question if r.answerable]
        assert len(answerable) == 2
        for result in answerable:
            assert result.retrieval.recall_at_k == 1.0, result.question_id
            assert result.retrieval.reciprocal_rank > 0.0, result.question_id
            assert result.retrieved_titles, result.question_id

    async def test_unanswerable_questions_are_refused_not_answered(
        self,
        db_session: AsyncSession,
        create_user,
        fake_models,
    ) -> None:
        await ingest_document(
            db_session, "Day6_Leave_Policy", [LEAVE_TEXT], category="leave"
        )
        await ingest_document(
            db_session, "IT_Support_Policy", [VPN_TEXT], category="it_support"
        )
        actor = await create_user(role=UserRole.ADMIN, full_name="Evaluator")

        report = await evaluate(
            db_session, actor, questions=self.QUESTIONS, k=5, top_k=3
        )

        unanswerable = [r for r in report.per_question if not r.answerable]
        assert len(unanswerable) == 2
        for result in unanswerable:
            assert result.outcome == "refused", result.question_id
            assert result.no_answer_detected is True, result.question_id
            assert result.retrieved_titles == [], result.question_id

        assert report.no_answer_recall == 1.0
        assert report.no_answer_precision == 1.0

    async def test_metrics_stay_within_valid_range(
        self,
        db_session: AsyncSession,
        create_user,
        fake_models,
    ) -> None:
        await ingest_document(
            db_session, "Day6_Leave_Policy", [LEAVE_TEXT], category="leave"
        )
        actor = await create_user(role=UserRole.ADMIN)

        report = await evaluate(
            db_session, actor, questions=self.QUESTIONS, k=5, top_k=3
        )
        for metric in (
            report.mean_recall_at_k,
            report.mean_reciprocal_rank,
            report.citation_precision,
            report.no_answer_precision,
            report.no_answer_recall,
            report.answer_accuracy,
        ):
            assert 0.0 <= metric <= 1.0

    async def test_evaluation_of_empty_knowledge_base_refuses_everything(
        self,
        db_session: AsyncSession,
        create_user,
        fake_models,
    ) -> None:
        actor = await create_user(role=UserRole.ADMIN)
        report = await evaluate(
            db_session, actor, questions=self.QUESTIONS, k=5, top_k=3
        )
        assert all(r.outcome == "refused" for r in report.per_question)
        assert report.mean_recall_at_k == 0.0
        assert report.mean_reciprocal_rank == 0.0


class TestGoogleProviderWithStub:
    """The Google Gen AI provider is tested with a stubbed SDK client.

    No network call is made: the SDK client is replaced by a fake that records
    the request, so the request shape and response mapping are verified without
    contacting Google.
    """

    def test_generation_uses_system_instruction_and_splits_content(self, monkeypatch) -> None:
        from app.ai import grounding  # noqa: F401 - used to build a context block
        from app.ai.providers import GoogleGenAIProvider

        captured = {}

        class FakeModels:
            def generate_content(self, *, model, contents, config):
                captured["model"] = model
                captured["contents"] = contents
                captured["config"] = config
                return SimpleNamespace(
                    text="Employees get 12 days of casual leave [1].",
                    candidates=[SimpleNamespace(finish_reason="STOP")],
                    usage_metadata=SimpleNamespace(
                        prompt_token_count=120, candidates_token_count=18
                    ),
                )

        monkeypatch.setattr(
            GoogleGenAIProvider,
            "_get_client",
            lambda self: SimpleNamespace(models=FakeModels()),
        )
        monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
        from app.core.config import get_settings

        get_settings.cache_clear()

        provider = GoogleGenAIProvider()
        result = provider.generate(
            system_prompt="SYSTEM RULES",
            context=f'{grounding.SOURCE_OPEN}1>\nbody\n{grounding.SOURCE_CLOSE}',
            question="How many casual leave days?",
            history=[{"role": "user", "content": "earlier"}],
        )

        # System instructions travel in their own parameter, never as content.
        assert captured["config"].system_instruction == "SYSTEM RULES"
        assert captured["model"] == "gemini-3.5-flash-lite"
        assert "earlier" in captured["contents"]
        assert "<retrieved_context>" in captured["contents"]
        assert "<user_question>" in captured["contents"]
        assert result.text == "Employees get 12 days of casual leave [1]."
        assert result.provider == "google_genai"
        assert result.prompt_tokens == 120
        assert result.completion_tokens == 18

    def test_generation_error_is_wrapped_not_swallowed(self, monkeypatch) -> None:
        from app.ai.providers import GoogleGenAIProvider

        class BoomModels:
            def generate_content(self, **kwargs):
                raise RuntimeError("quota exceeded")

        monkeypatch.setattr(
            GoogleGenAIProvider,
            "_get_client",
            lambda self: SimpleNamespace(models=BoomModels()),
        )
        provider = GoogleGenAIProvider()
        with pytest.raises(RuntimeError, match="Google Gen AI generation failed"):
            provider.generate(system_prompt="s", context="c", question="q")

    def test_is_available_reflects_api_key(self, monkeypatch) -> None:
        from app.ai.providers import GoogleGenAIProvider

        monkeypatch.setenv("GOOGLE_API_KEY", "present")
        from app.core.config import get_settings

        get_settings.cache_clear()
        assert GoogleGenAIProvider().is_available() is True

        get_settings.cache_clear()
        settings = get_settings()
        settings.GOOGLE_API_KEY = None
        assert GoogleGenAIProvider().is_available() is False
