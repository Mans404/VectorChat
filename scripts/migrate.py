"""Apply the SQL files in scripts/migrations, in name order, against the database in src/.env.

    python scripts/migrate.py

The SQL is written with IF NOT EXISTS, so running it twice is harmless. Nothing is dropped and no row is
deleted or rewritten.
"""
import asyncio
import glob
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from helpers.config import get_settings  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def database_url() -> str:
    s = get_settings()
    return (f"postgresql+asyncpg://{s.POSTGRES_USERNAME}:{s.POSTGRES_PASSWORD}"
            f"@{s.POSTGRES_HOST}:{s.POSTGRES_PORT}/{s.POSTGRES_MAIN_DB}")


async def main() -> int:
    files = sorted(glob.glob(os.path.join(HERE, "migrations", "*.sql")))
    if not files:
        print("no .sql files in scripts/migrations")
        return 1

    engine = create_async_engine(database_url())
    try:
        async with engine.begin() as connection:
            for path in files:
                with open(path, encoding="utf-8") as handle:
                    sql = handle.read()
                statements = [part.strip() for part in sql.split(";") if part.strip()]
                print(f"applying {os.path.basename(path)} ({len(statements)} statements)")
                for statement in statements:
                    await connection.execute(text(statement))
    finally:
        await engine.dispose()
    print("done")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
