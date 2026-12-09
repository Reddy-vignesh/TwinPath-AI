"""CI-only startup check against the explicitly supplied disposable PostgreSQL DB."""
import asyncio
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi import FastAPI
from sqlalchemy import text
from app.config import get_settings
from app.db.session import get_engine
from app.lifespan import lifespan

async def main():
    settings = get_settings()
    if settings.app_env != "testing" or "migration_test" not in settings.database_dsn:
        raise RuntimeError("This smoke test requires the disposable CI migration_test database")
    async with lifespan(FastAPI()):
        async with get_engine().connect() as connection:
            assert await connection.scalar(text("SELECT count(*) FROM careers")) > 0
            assert await connection.scalar(text("SELECT count(*) FROM skills")) > 0

if __name__ == "__main__":
    asyncio.run(main())
