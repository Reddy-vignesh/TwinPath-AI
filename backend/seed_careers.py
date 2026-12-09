"""Populate missing careers without modifying existing catalog entries."""
import asyncio

from app.db.catalog import seed_careers
from app.db.session import dispose_engine, get_session_factory


async def main():
    try:
        async with get_session_factory().begin() as session:
            result = await seed_careers(session)
        print(result)
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
