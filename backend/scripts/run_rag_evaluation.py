"""Run the RAG evaluation and save the report under ``docs/``.

Usage::

    uv run python scripts/run_rag_evaluation.py
    uv run python scripts/run_rag_evaluation.py --provider extractive

The evaluation runs the real grounded-answer workflow over the indexed
knowledge base and reports Recall@K, MRR, faithfulness, citation precision,
no-answer detection, and answer accuracy.
"""

import argparse
import asyncio
import sys
from pathlib import Path

# Allow running as a plain script from the backend/ directory
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.evaluation import evaluate, save_report
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import create_engine_and_sessionmaker
from app.models.knowledge import DocumentChunk, KnowledgeDocument
from app.models.user import User

DEFAULT_ACTOR_EMAIL = "evaluation@resolveai.local"


async def ensure_actor(db: AsyncSession) -> User:
    """Create or fetch a support-agent account for the evaluation run."""
    from app.core.security import hash_password

    actor = await db.scalar(select(User).where(User.email == DEFAULT_ACTOR_EMAIL))
    if actor is None:
        actor = User(
            email=DEFAULT_ACTOR_EMAIL,
            full_name="RAG Evaluation Runner",
            hashed_password=hash_password("Evaluation!Pass1"),
            role="admin",
            is_active=True,
        )
        db.add(actor)
        await db.commit()
        await db.refresh(actor)
    return actor


async def main() -> int:
    parser = argparse.ArgumentParser(description="Run the ResolveAI RAG evaluation")
    parser.add_argument("--provider", default=None, help="LLM provider to evaluate")
    parser.add_argument(
        "--docs-dir",
        default=str(Path(__file__).resolve().parents[2] / "docs"),
        help="Directory to write the report into",
    )
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)

    engine, session_factory = create_engine_and_sessionmaker()
    async with session_factory() as db:
        chunk_count = await db.scalar(select(func.count()).select_from(DocumentChunk))
        doc_count = await db.scalar(select(func.count()).select_from(KnowledgeDocument))
        print(f"Knowledge base: {doc_count} documents, {chunk_count} chunks")
        if not chunk_count:
            print(
                "No chunks indexed. Run:\n"
                "  uv run python scripts/ingest_knowledge_base.py"
            )
            await engine.dispose()
            return 1

        actor = await ensure_actor(db)
        report = await evaluate(db, actor, provider_name=args.provider)

    json_path, md_path = save_report(report, Path(args.docs_dir))
    await engine.dispose()

    print()
    print(f"Provider:                 {report.provider} ({report.model})")
    print(f"Questions:                {report.total_questions}")
    print(f"Mean Recall@K:            {report.mean_recall_at_k:.3f}")
    print(f"Mean Reciprocal Rank:     {report.mean_reciprocal_rank:.3f}")
    print(f"Answer faithfulness:      {report.faithfulness_mean}")
    print(f"Citation precision:       {report.citation_precision:.3f}")
    print(f"No-answer precision:      {report.no_answer_precision:.3f}")
    print(f"No-answer recall:         {report.no_answer_recall:.3f}")
    print(f"Answer accuracy:          {report.answer_accuracy:.3f}")
    print()
    print("Reports written:")
    print(f"  {json_path}")
    print(f"  {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))