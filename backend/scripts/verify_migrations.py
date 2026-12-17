import asyncio
import os

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

load_dotenv()


async def main() -> None:
    url = os.environ.get(
        "DATABASE_URL",
        "postgresql+asyncpg://resolveai:change-me-postgres-password@localhost:5432/resolveai",
    )
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            # 1. Check tables
            res_tables = await conn.execute(
                text(
                    """
                    SELECT table_name
                    FROM information_schema.tables
                    WHERE table_schema = 'public'
                    ORDER BY table_name;
                """
                )
            )
            tables = [row[0] for row in res_tables.fetchall()]
            print("Tables in database:", tables)

            # 2. Check pgvector extension
            res_ext = await conn.execute(
                text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
            )
            print("pgvector extension:", res_ext.scalar())

            # 3. Check HNSW index on document_chunks
            res_idx = await conn.execute(
                text(
                    """
                    SELECT indexname, indexdef
                    FROM pg_indexes
                    WHERE tablename = 'document_chunks';
                """
                )
            )
            print("Indexes on document_chunks:")
            for row in res_idx.fetchall():
                print(f"  - {row[0]}: {row[1]}")

            # 4. Check foreign keys / constraints
            res_fk = await conn.execute(
                text(
                    """
                    SELECT tc.table_name, kcu.column_name,
                           ccu.table_name AS foreign_table_name
                    FROM information_schema.table_constraints AS tc
                    JOIN information_schema.key_column_usage AS kcu
                      ON tc.constraint_name = kcu.constraint_name
                    JOIN information_schema.constraint_column_usage AS ccu
                      ON ccu.constraint_name = tc.constraint_name
                    WHERE tc.constraint_type = 'FOREIGN KEY';
                """
                )
            )
            print("Foreign keys count:", len(res_fk.fetchall()))

    except Exception as e:
        print("Verification failed:", e)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
