"""
Decision Twin AI — Profile Endpoints.

CRUD for the student profile + twin completeness scoring.
"""

from __future__ import annotations

import uuid
from datetime import UTC
from typing import Any, cast

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.response import success_response
from app.core.security import TokenPayload, get_current_user
from app.db.session import get_db
from app.schemas.profile import ProfileCreate, ProfileRead, ProfileUpdate
from app.services.profile_service import ProfileService

router = APIRouter(prefix="/profiles", tags=["Profiles"])


def _get_service(session: AsyncSession = Depends(get_db)) -> ProfileService:
    return ProfileService(session)


@router.post("", summary="Create profile", status_code=201)
async def create_profile(
    payload: ProfileCreate,
    current_user: TokenPayload = Depends(get_current_user),
    service: ProfileService = Depends(_get_service),
) -> dict[str, Any]:
    profile = await service.create_profile(user_id=uuid.UUID(current_user.sub), data=payload)
    return success_response(
        data=ProfileRead.model_validate(profile).model_dump(mode="json"),
        message="Profile created successfully.",
    )


@router.get("", summary="Get my profile")
async def get_profile(
    current_user: TokenPayload = Depends(get_current_user),
    service: ProfileService = Depends(_get_service),
) -> dict[str, Any]:
    profile = await service.get_profile(uuid.UUID(current_user.sub))
    return success_response(
        data=ProfileRead.model_validate(profile).model_dump(mode="json"),
        message="Profile retrieved.",
    )


@router.patch("", summary="Update my profile")
async def update_profile(
    payload: ProfileUpdate,
    current_user: TokenPayload = Depends(get_current_user),
    service: ProfileService = Depends(_get_service),
) -> dict[str, Any]:
    profile = await service.update_profile(user_id=uuid.UUID(current_user.sub), data=payload)
    return success_response(
        data=ProfileRead.model_validate(profile).model_dump(mode="json"),
        message="Profile updated.",
    )


@router.delete("", summary="Delete my profile", status_code=200)
async def delete_profile(
    current_user: TokenPayload = Depends(get_current_user),
    service: ProfileService = Depends(_get_service),
) -> dict[str, Any]:
    await service.delete_profile(uuid.UUID(current_user.sub))
    return success_response(data=None, message="Profile deleted.")


@router.get("/completeness", summary="Get twin completeness score")
async def get_completeness(
    current_user: TokenPayload = Depends(get_current_user),
    service: ProfileService = Depends(_get_service),
) -> dict[str, Any]:
    result = await service.recalculate_completeness(uuid.UUID(current_user.sub))
    return success_response(data=result, message="Completeness calculated.")


@router.get("/export-data", summary="GDPR Data Portability: Export My Digital Twin Data")
async def export_user_data(
    current_user: TokenPayload = Depends(get_current_user),
    service: ProfileService = Depends(_get_service),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Exports profile evidence and related records in JSON format.
    """
    from datetime import datetime

    from app.repositories.skill_repository import UserSkillRepository
    from app.repositories.user_repository import UserRepository

    user_id = uuid.UUID(current_user.sub)
    user_repo = UserRepository(session)
    skill_repo = UserSkillRepository(session)

    user = await user_repo.get_by_id(user_id)
    profile = await service.profile_repo.get_by_user_id(user_id)
    skills = []
    if profile:
        skills = await skill_repo.get_by_profile(profile.id)

    export_payload = {
        "export_metadata": {
            "platform": "TwinPath AI",
            "exported_at": datetime.now(UTC).isoformat(),
            "user_id": str(user_id),
            "version": "1.0-GDPR",
        },
        "user_account": {
            "email": user.email if user else current_user.sub,
            "first_name": user.first_name if user else "",
            "last_name": user.last_name if user else "",
            "role": current_user.role,
        },
        "student_profile": (
            ProfileRead.model_validate(profile).model_dump(mode="json") if profile else None
        ),
        "calibrated_skills": [
            {
                "skill_id": str(s.skill_id),
                "skill_name": s.skill.name if getattr(s, "skill", None) else "Skill",
                "proficiency_level": s.proficiency_level,
                "verified": False,
                "application_contexts": s.application_contexts,
                "source": s.source,
            }
            for s in skills
        ],
    }

    from fastapi.encoders import jsonable_encoder
    from sqlalchemy import inspect, select

    from app.models.academic import CourseGrade

    def export_row(row: Any) -> dict[str, Any]:
        return cast(
            "dict[str, Any]",
            jsonable_encoder(
                {column.key: getattr(row, column.key) for column in inspect(type(row)).column_attrs}
            ),
        )

    if profile:
        for section in [
            "interests",
            "academic_records",
            "certifications",
            "projects",
            "psychometric_assessments",
        ]:
            export_payload[section] = [export_row(row) for row in getattr(profile, section)]
        academic_ids = [row.id for row in profile.academic_records]
        grades = (
            (
                await session.execute(
                    select(CourseGrade).where(CourseGrade.academic_record_id.in_(academic_ids))
                )
            )
            .scalars()
            .all()
        )
        export_payload["course_grades"] = [export_row(row) for row in grades]

    return success_response(
        data=export_payload,
        message="GDPR Digital Twin data export generated successfully.",
    )


@router.delete("/erase-data", summary="GDPR Right to be Forgotten: Permanently Erase All Data")
async def erase_user_data(
    current_user: TokenPayload = Depends(get_current_user),
    service: ProfileService = Depends(_get_service),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Permanently erases all profile evidence, skills, and simulations from the database.
    """
    await service.delete_profile(uuid.UUID(current_user.sub))

    return success_response(
        data=None,
        message="All Digital Twin evidence and profile records have been permanently erased.",
    )
