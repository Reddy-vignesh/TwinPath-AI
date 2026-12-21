"""
Decision Twin AI — Skill Repository.

Data access for Skill catalog and UserSkill junction.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models.skill import Skill, UserSkill
from app.repositories.base import BaseRepository

if TYPE_CHECKING:
    import uuid

    from sqlalchemy.ext.asyncio import AsyncSession


class SkillCatalogRepository(BaseRepository[Skill]):
    """Repository for the master Skill catalog."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(Skill, session)

    async def get_by_name(self, name: str) -> Skill | None:
        from sqlalchemy import func

        stmt = select(Skill).where(func.lower(Skill.name) == name.strip().lower())
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def search(self, query: str, limit: int = 20, offset: int = 0) -> list[Skill]:
        from sqlalchemy import ColumnElement, func, or_

        from app.ml.taxonomy_registry import get_taxonomy_registry

        q_clean = query.strip()
        q_cf = q_clean.casefold()
        if not q_clean:
            return await self.get_all(offset=offset, limit=limit, order_by=Skill.name)

        alias_targets = [
            name.casefold()
            for name in get_taxonomy_registry().matching_canonical_names_for_query(q_clean)
        ]
        # Consistent policy with TaxonomyRegistry.matching_canonical_names_for_query:
        # short queries (<3 chars, e.g. "r", "c", "go") use exact match rather than substring.
        condition: ColumnElement[bool] = (
            func.lower(Skill.name) == q_cf if len(q_clean) < 3 else Skill.name.ilike(f"%{q_clean}%")
        )
        if alias_targets:
            condition = or_(condition, func.lower(Skill.name).in_(alias_targets))
        stmt = select(Skill).where(condition).order_by(Skill.name).offset(offset).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_category(
        self, category: str, limit: int = 500, offset: int = 0
    ) -> list[Skill]:
        stmt = (
            select(Skill)
            .where(Skill.category == category)
            .order_by(Skill.name)
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())


class UserSkillRepository(BaseRepository[UserSkill]):
    """Repository for user-skill associations."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(UserSkill, session)

    async def get_by_profile(self, profile_id: uuid.UUID) -> list[UserSkill]:
        stmt = (
            select(UserSkill)
            .where(UserSkill.profile_id == profile_id)
            .options(selectinload(UserSkill.skill))
            .order_by(UserSkill.proficiency_level.desc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_profile_and_skill(
        self, profile_id: uuid.UUID, skill_id: uuid.UUID
    ) -> UserSkill | None:
        stmt = (
            select(UserSkill)
            .where(
                UserSkill.profile_id == profile_id,
                UserSkill.skill_id == skill_id,
            )
            .options(selectinload(UserSkill.skill))
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def count_by_profile(self, profile_id: uuid.UUID) -> int:
        from sqlalchemy import func

        stmt = select(func.count()).select_from(UserSkill).where(UserSkill.profile_id == profile_id)
        result = await self.session.execute(stmt)
        return result.scalar_one()
