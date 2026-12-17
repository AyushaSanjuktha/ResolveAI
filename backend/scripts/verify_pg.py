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
    print(f"Connecting to database: {url.split('@')[-1]}")
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            res = await conn.execute(text("SELECT 1"))
            print("Connection test successful:", res.scalar())

            try:
                await conn.execute(
                    text("CREATE EXTENSION IF NOT EXISTS vector")
                )
                await conn.commit()
                print("pgvector extension created/verified successfully.")
            except Exception as ex:
                print("Note on pgvector creation:", ex)

            res2 = await conn.execute(
                text(
                    "SELECT extname FROM pg_extension "
                    "WHERE extname = 'vector'"
                )
            )
            ext = res2.scalar()
            if ext:
                print("pgvector extension is installed and active:", ext)
            else:
                print(
                    "WARNING: pgvector extension not found "
                    "in pg_extension table."
                )
    except Exception as e:
        print("Database connection failed:", e)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
