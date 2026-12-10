"""
Decision Twin AI — Recommendation Service.

Orchestrates the recommendation flow:
1. Load user's Digital Twin data from DB
2. Serialize to feature engineering format
3. Run ML recommendation pipeline
4. Return enriched results

Also manages the career index lifecycle.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import TYPE_CHECKING, Any

import structlog

from app.core.exceptions import NotFoundException
from app.ml.recommender import RecommendationEngine
from app.ml.vector_store import CareerVectorStore
from app.repositories.interest_repository import UserInterestRepository
from app.repositories.profile_repository import ProfileRepository
from app.repositories.skill_repository import UserSkillRepository
from app.repositories.twin_repositories import (
    AcademicRecordRepository,
    CertificationRepository,
    ProjectRepository,
)

if TYPE_CHECKING:
    import uuid

    from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


# ── Singleton vector store (shared across requests) ───────────────
_global_vector_store = CareerVectorStore()
_global_engine = RecommendationEngine(vector_store=_global_vector_store)
_index_built = False
_index_signature = None
_index_lock = asyncio.Lock()


def get_recommendation_engine() -> RecommendationEngine:
    """Get the singleton recommendation engine."""
    return _global_engine


async def ensure_index_built(session: AsyncSession) -> int:
    """Refresh from the active database catalog under one build lock."""
    from sqlalchemy import select

    from app.ml.taxonomy_registry import get_taxonomy_registry
    from app.models.career import Career

    global _index_signature, _index_built
    async with _index_lock:
        careers = (
            await session.scalars(
                select(Career).where(Career.is_active.is_(True)).order_by(Career.id)
            )
        ).all()
        rows = [
            {c.name: getattr(career, c.name) for c in Career.__table__.columns}
            for career in careers
        ]
        tax_hash = get_taxonomy_registry().version_hash
        signature = hashlib.sha256(
            json.dumps({"rows": rows, "taxonomy": tax_hash}, sort_keys=True, default=str).encode()
        ).hexdigest()
        if _index_built and signature == _index_signature:
            return _global_vector_store.size
        count = _global_engine.build_career_index(rows)
        _index_signature = signature
        _index_built = True
        return count


class RecommendationService:
    """
    Service layer for career recommendations.

    Loads the user's complete Digital Twin data and runs it through
    the ML recommendation pipeline.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.profile_repo = ProfileRepository(session)
        self.skill_repo = UserSkillRepository(session)
        self.interest_repo = UserInterestRepository(session)
        self.academic_repo = AcademicRecordRepository(session)
        self.certification_repo = CertificationRepository(session)
        self.project_repo = ProjectRepository(session)
        self.engine = get_recommendation_engine()

    async def get_recommendations(
        self,
        user_id: uuid.UUID,
        top_k: int = 10,
        include_skill_gap: bool = True,
        include_explanation: bool = True,
    ) -> dict[str, Any]:
        """
        Generate career recommendations for a user.

        Loads all Digital Twin data, builds the 216D vector,
        and runs the full recommendation pipeline.
        """
        # Ensure the FAISS index is built
        await ensure_index_built(self.session)

        # Check profile exists — return empty gracefully for new users (no 404 crash)
        profile_check = await self.profile_repo.get_by_user_id_light(user_id)
        if not profile_check:
            return {
                "recommendations": [],
                "total_careers_in_index": 0,
                "message": (
                    "Add skills and goals to your profile to generate personalized "
                    "career matches."
                ),
            }

        # Load complete profile data
        profile_data = await self._load_twin_data(user_id)

        # Run the recommendation engine
        return self.engine.recommend(
            profile_data=profile_data,
            top_k=top_k,
            include_skill_gap=include_skill_gap,
            include_explanation=include_explanation,
        )

    async def rebuild_index(self) -> int:
        """Force rebuild the FAISS career index from DB."""
        global _index_built
        _index_built = False
        return await ensure_index_built(self.session)

    async def _load_twin_data(self, user_id: uuid.UUID) -> dict[str, Any]:
        """
        Load complete Digital Twin data for a user from DB.

        Serializes all models into the dict format expected
        by the feature engineering pipeline.
        """
        profile = await self.profile_repo.get_by_user_id(user_id)
        if not profile:
            raise NotFoundException(message="Profile not found.")

        # Profile base data
        profile_dict = {
            "current_cgpa": profile.current_cgpa,
            "highest_degree": profile.highest_degree,
            "current_major": profile.current_major,
            "current_university": profile.current_university,
            "graduation_year": profile.graduation_year,
            "career_goal_primary": profile.career_goal_primary,
            "career_goal_secondary": profile.career_goal_secondary,
            "preferred_industry": profile.preferred_industry,
            "willing_to_relocate": profile.willing_to_relocate,
            "preferred_work_style": profile.preferred_work_style,
        }

        # Skills
        user_skills = await self.skill_repo.get_by_profile(profile.id)
        skills_list = [
            {
                "name": us.skill.name if us.skill else "",
                "category": us.skill.category if us.skill else "other",
                "proficiency_level": us.proficiency_level,
                "years_experience": us.years_experience,
                "is_primary": us.is_primary,
            }
            for us in user_skills
        ]

        # Interests
        user_interests = await self.interest_repo.get_by_profile(profile.id)
        interests_list = [
            {
                "name": ui.interest.name if ui.interest else "",
                "category": ui.interest.category if ui.interest else "other",
                "intensity_level": ui.intensity_level,
            }
            for ui in user_interests
        ]

        # Academics
        records = await self.academic_repo.get_by_profile(profile.id)
        academics_list = [
            {
                "institution": r.institution,
                "degree": r.degree,
                "major": r.major,
                "cgpa": r.cgpa,
                "max_cgpa": r.max_cgpa,
                "is_current": r.is_current,
                "course_grades": [
                    {
                        "course_name": cg.course_name,
                        "grade": cg.grade,
                        "credits": cg.credits,
                        "semester": cg.semester,
                    }
                    for cg in (r.course_grades or [])
                ],
            }
            for r in records
        ]

        # Certifications
        certs = await self.certification_repo.get_by_profile(profile.id)
        certs_list = [
            {
                "name": c.name,
                "issuing_organization": c.issuing_organization,
                "issue_date": c.issue_date,
                "expiry_date": c.expiry_date,
                "is_verified": c.is_verified,
            }
            for c in certs
        ]

        # Projects
        projects = await self.project_repo.get_by_profile(profile.id)
        projects_list = [
            {
                "title": p.title,
                "technologies": p.technologies or [],
                "role": p.role,
                "team_size": p.team_size,
                "is_ongoing": p.is_ongoing,
                "start_date": p.start_date,
                "end_date": p.end_date,
            }
            for p in projects
        ]

        # Psychometrics (from eager-loaded profile)
        psychometrics_list = [
            {
                "assessment_type": a.assessment_type,
                "openness": a.openness,
                "conscientiousness": a.conscientiousness,
                "extraversion": a.extraversion,
                "agreeableness": a.agreeableness,
                "neuroticism": a.neuroticism,
                "risk_tolerance": a.risk_tolerance,
                "creativity_score": a.creativity_score,
                "leadership_score": a.leadership_score,
                "analytical_score": a.analytical_score,
                "communication_score": a.communication_score,
            }
            for a in (profile.psychometric_assessments or [])
        ]

        return {
            "profile": profile_dict,
            "skills": skills_list,
            "interests": interests_list,
            "academics": academics_list,
            "certifications": certs_list,
            "projects": projects_list,
            "psychometrics": psychometrics_list,
            "behaviors": [],  # Loaded separately for performance
        }
