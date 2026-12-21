"""Catalog writes share the caller's transaction and tolerate competing workers."""

from collections.abc import Callable
from typing import Any
from uuid import NAMESPACE_DNS, uuid5

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.ml.seed_data import CAREER_SEED_DATA
from app.ml.seed_skills import SKILL_SEED
from app.models.career import Career
from app.models.skill import Skill


def insert_for(session: AsyncSession) -> Callable[..., Any]:
    return sqlite_insert if session.get_bind().dialect.name == "sqlite" else pg_insert


async def seed_careers(session: AsyncSession, overwrite: bool = False) -> dict[str, Any]:
    counts: dict[str, Any] = {"created": 0, "updated": 0, "skipped": 0, "errors": []}
    existing = {row.title: row for row in await session.scalars(select(Career))}
    for data in CAREER_SEED_DATA:
        title = data["title"]
        career = existing.get(title)
        if career is None:
            stmt = insert_for(session)(Career).values(id=uuid5(NAMESPACE_DNS, title), **data)
            stmt = stmt.on_conflict_do_nothing(index_elements=["title"]).returning(Career.id)
            counts["created" if await session.scalar(stmt) else "skipped"] += 1
            continue
        changed = False
        for field, value in data.items():
            current = getattr(career, field)
            if (overwrite or current is None) and current != value:
                setattr(career, field, value)
                changed = True
        counts["updated" if changed else "skipped"] += 1
    await session.flush()
    return counts


async def seed_skills_with_report(session: AsyncSession) -> dict[str, Any]:
    """Seed canonical skills and return an exact, rollback-safe non-PII change manifest."""
    existing_by_cf = {row.name.casefold(): row for row in await session.scalars(select(Skill))}
    updated_categories: list[dict[str, str]] = []
    for name, category, _description in SKILL_SEED:
        existing = existing_by_cf.get(name.casefold())
        if existing and existing.is_verified and existing.category != category:
            updated_categories.append(
                {
                    "id": str(existing.id),
                    "name": existing.name,
                    "old_category": existing.category,
                    "new_category": category,
                }
            )
            existing.category = category

    rows = []
    known = set(existing_by_cf.keys())
    for name, category, description in SKILL_SEED:
        if name.casefold() not in known:
            rows.append({"name": name, "category": category, "description": description})
            known.add(name.casefold())
    if not rows:
        await session.flush()
        return {
            "inserted_count": 0,
            "inserted_skill_ids": [],
            "inserted_skill_names": [],
            "updated_categories": updated_categories,
            "skipped_existing_count": len(existing_by_cf),
        }
    stmt = insert_for(session)(Skill).values(rows).on_conflict_do_nothing(index_elements=["name"])
    inserted_rows = (await session.execute(stmt.returning(Skill.id, Skill.name))).all()
    await session.flush()
    return {
        "inserted_count": len(inserted_rows),
        "inserted_skill_ids": [str(r.id) for r in inserted_rows],
        "inserted_skill_names": [str(r.name) for r in inserted_rows],
        "updated_categories": updated_categories,
        "skipped_existing_count": len(existing_by_cf),
    }


async def seed_skills(session: AsyncSession) -> int:
    report = await seed_skills_with_report(session)
    return int(report["inserted_count"])
