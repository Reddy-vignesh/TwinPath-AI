"""Populate missing skills without modifying existing catalog entries."""
import asyncio

from app.db.catalog import seed_skills
from app.db.session import dispose_engine, get_session_factory


async def main():
    try:
        async with get_session_factory().begin() as session:
            result = await seed_skills(session)
        print(result)
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
