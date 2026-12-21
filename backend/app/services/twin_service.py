"""
Decision Twin AI — Twin Data Service.

Business logic for sub-entity management:
- Skills, interests, academics, certifications, projects
- Career catalog queries
- Automatically recalculates completeness after mutations
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

import structlog
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import ConflictException, NotFoundException
from app.models.academic import AcademicRecord, CourseGrade
from app.models.certification import Certification
from app.models.interest import UserInterest
from app.models.project import Project
from app.models.skill import UserSkill
from app.repositories.interest_repository import (
    InterestCatalogRepository,
    UserInterestRepository,
)
from app.repositories.profile_repository import ProfileRepository
from app.repositories.skill_repository import (
    SkillCatalogRepository,
    UserSkillRepository,
)
from app.repositories.twin_repositories import (
    AcademicRecordRepository,
    CareerRepository,
    CertificationRepository,
    CourseGradeRepository,
    ProjectRepository,
)
from app.services.profile_service import ProfileService

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.schemas.academic import AcademicRecordCreate, AcademicRecordUpdate
    from app.schemas.certification import CertificationCreate, CertificationUpdate
    from app.schemas.interest import UserInterestCreate, UserInterestUpdate
    from app.schemas.project import ProjectCreate, ProjectUpdate
    from app.schemas.skill import UserSkillCreate, UserSkillUpdate

logger = structlog.get_logger(__name__)


class TwinDataService:
    """Manages Digital Twin sub-entity data with completeness sync."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.profile_repo = ProfileRepository(session)
        self.skill_catalog_repo = SkillCatalogRepository(session)
        self.user_skill_repo = UserSkillRepository(session)
        self.interest_catalog_repo = InterestCatalogRepository(session)
        self.user_interest_repo = UserInterestRepository(session)
        self.academic_repo = AcademicRecordRepository(session)
        self.course_grade_repo = CourseGradeRepository(session)
        self.certification_repo = CertificationRepository(session)
        self.project_repo = ProjectRepository(session)
        self.career_repo = CareerRepository(session)
        self.profile_service = ProfileService(session)

    async def _get_profile_id(self, user_id: uuid.UUID) -> uuid.UUID:
        """Get the profile ID for a user, raising 404 if not found."""
        profile = await self.profile_repo.get_by_user_id_light(user_id)
        if not profile:
            raise NotFoundException(message="Profile not found. Create a profile first.")
        return profile.id

    async def _sync_completeness(self, user_id: uuid.UUID) -> None:
        """Recalculate completeness after any data mutation."""
        await self.session.flush()
        await self.profile_service.recalculate_completeness(user_id)

    async def add_skill(self, user_id: uuid.UUID, data: UserSkillCreate) -> UserSkill:
        profile_id = await self._get_profile_id(user_id)

        skill = None
        if data.skill_id:
            skill = await self.skill_catalog_repo.get_by_id(data.skill_id)

        if not skill and data.skill_name:
            from app.ml.taxonomy_registry import get_taxonomy_registry

            registry = get_taxonomy_registry()
            clean_name = registry.canonical_name(data.skill_name.strip())
            skill = await self.skill_catalog_repo.get_by_name(clean_name)
            if not skill:
                from app.models.skill import Skill

                new_skill = Skill(
                    name=clean_name,
                    category=registry.resolve_category(clean_name, data.category),
                    is_verified=False,
                )
                try:
                    async with self.session.begin_nested():
                        skill = await self.skill_catalog_repo.create(new_skill)
                except IntegrityError:
                    skill = await self.skill_catalog_repo.get_by_name(clean_name)

        if not skill:
            raise NotFoundException(
                message="Skill not found in catalog. Please specify a valid skill."
            )

        # Serialize concurrent canonical alias-equivalent inserts per profile on PostgreSQL
        if self.session.get_bind().dialect.name == "postgresql":
            from sqlalchemy import select

            from app.models.profile import StudentProfile

            await self.session.execute(
                select(StudentProfile.id).where(StudentProfile.id == profile_id).with_for_update()
            )

        # Check for exact catalog-ID or canonical-alias duplicate on profile
        existing = await self.user_skill_repo.get_by_profile_and_skill(profile_id, skill.id)
        if existing:
            raise ConflictException(
                message="Skill already exists. Update it explicitly to change proficiency."
            )
        from app.ml.taxonomy_registry import get_taxonomy_registry

        registry = get_taxonomy_registry()
        target_canon_cf = registry.canonical_name(skill.name).casefold()
        for us in await self.user_skill_repo.get_by_profile(profile_id):
            if us.skill and registry.canonical_name(us.skill.name).casefold() == target_canon_cf:
                raise ConflictException(
                    message=f"Equivalent skill '{us.skill.name}' already exists on your profile."
                )

        user_skill = UserSkill(
            profile_id=profile_id,
            skill_id=skill.id,
            proficiency_level=data.proficiency_level,
            years_experience=data.years_experience,
            is_primary=data.is_primary,
            source=data.source,
            application_contexts=data.application_contexts,
        )
        try:
            async with self.session.begin_nested():
                created = await self.user_skill_repo.create(user_skill)
                await self.session.flush()
        except IntegrityError as exc:
            raise ConflictException(
                message="Skill already exists. Update it explicitly to change proficiency."
            ) from exc

        await self.session.refresh(created)
        created.skill = skill
        await self._sync_completeness(user_id)

        logger.info("Skill added", user_id=str(user_id), skill_name=skill.name)
        return created

    async def update_skill(
        self, user_id: uuid.UUID, user_skill_id: uuid.UUID, data: UserSkillUpdate
    ) -> UserSkill:
        profile_id = await self._get_profile_id(user_id)
        user_skill = await self.user_skill_repo.get_by_id(user_skill_id)

        if not user_skill or user_skill.profile_id != profile_id:
            raise NotFoundException(message="User skill not found.")

        update_data = data.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(user_skill, field, value)

        await self.session.commit()
        await self.session.refresh(user_skill)
        return user_skill

    async def remove_skill(self, user_id: uuid.UUID, user_skill_id: uuid.UUID | str) -> None:
        profile_id = await self._get_profile_id(user_id)
        user_skills = await self.user_skill_repo.get_by_profile(profile_id)

        target = None
        str_id = str(user_skill_id).strip().lower()
        for us in user_skills:
            if str(us.id).lower() == str_id:
                target = us
                break
            if str(us.skill_id).lower() == str_id:
                target = us
                break
            if us.skill and us.skill.name.lower() == str_id:
                target = us
                break

        if not target:
            try:
                parsed_uuid = uuid.UUID(str(user_skill_id))
                target = await self.user_skill_repo.get_by_id(parsed_uuid)
                if target and target.profile_id != profile_id:
                    target = None
            except Exception:
                target = None

        if not target:
            raise NotFoundException(message="User skill not found.")

        await self.user_skill_repo.delete(target)
        await self._sync_completeness(user_id)

    async def get_skills(self, user_id: uuid.UUID) -> list[UserSkill]:
        profile_id = await self._get_profile_id(user_id)
        return await self.user_skill_repo.get_by_profile(profile_id)

    # ══════════════════════════════════════════════════════════════
    # INTERESTS
    # ══════════════════════════════════════════════════════════════

    async def add_interest(self, user_id: uuid.UUID, data: UserInterestCreate) -> UserInterest:
        profile_id = await self._get_profile_id(user_id)

        interest = await self.interest_catalog_repo.get_by_id(data.interest_id)
        if not interest:
            raise NotFoundException(message="Interest not found in catalog.")

        existing = await self.user_interest_repo.get_by_profile_and_interest(
            profile_id, data.interest_id
        )
        if existing:
            raise ConflictException(message="Interest already added to profile.")

        user_interest = UserInterest(
            profile_id=profile_id,
            **data.model_dump(),
        )
        created = await self.user_interest_repo.create(user_interest)
        await self._sync_completeness(user_id)
        return created

    async def update_interest(
        self, user_id: uuid.UUID, user_interest_id: uuid.UUID, data: UserInterestUpdate
    ) -> UserInterest:
        profile_id = await self._get_profile_id(user_id)
        ui = await self.user_interest_repo.get_by_id(user_interest_id)

        if not ui or ui.profile_id != profile_id:
            raise NotFoundException(message="User interest not found.")

        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(ui, field, value)

        await self.session.commit()
        await self.session.refresh(ui)
        return ui

    async def remove_interest(self, user_id: uuid.UUID, user_interest_id: uuid.UUID) -> None:
        profile_id = await self._get_profile_id(user_id)
        ui = await self.user_interest_repo.get_by_id(user_interest_id)

        if not ui or ui.profile_id != profile_id:
            raise NotFoundException(message="User interest not found.")

        await self.user_interest_repo.delete(ui)
        await self._sync_completeness(user_id)

    async def get_interests(self, user_id: uuid.UUID) -> list[UserInterest]:
        profile_id = await self._get_profile_id(user_id)
        return await self.user_interest_repo.get_by_profile(profile_id)

    # ══════════════════════════════════════════════════════════════
    # ACADEMIC RECORDS
    # ══════════════════════════════════════════════════════════════

    async def add_academic_record(
        self, user_id: uuid.UUID, data: AcademicRecordCreate
    ) -> AcademicRecord:
        profile_id = await self._get_profile_id(user_id)

        record_data = data.model_dump(exclude={"course_grades"})
        record = AcademicRecord(profile_id=profile_id, **record_data)
        created = await self.academic_repo.create(record)

        # Add course grades if provided
        if data.course_grades:
            for cg_data in data.course_grades:
                grade = CourseGrade(
                    academic_record_id=created.id,
                    **cg_data.model_dump(),
                )
                await self.course_grade_repo.create(grade)

        await self.session.refresh(created, ["course_grades"])
        await self._sync_completeness(user_id)
        return created

    async def update_academic_record(
        self, user_id: uuid.UUID, record_id: uuid.UUID, data: AcademicRecordUpdate
    ) -> AcademicRecord:
        profile_id = await self._get_profile_id(user_id)
        record = await self.academic_repo.get_by_id(record_id)

        if not record or record.profile_id != profile_id:
            raise NotFoundException(message="Academic record not found.")

        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(record, field, value)

        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def remove_academic_record(self, user_id: uuid.UUID, record_id: uuid.UUID) -> None:
        profile_id = await self._get_profile_id(user_id)
        record = await self.academic_repo.get_by_id(record_id)

        if not record or record.profile_id != profile_id:
            raise NotFoundException(message="Academic record not found.")

        await self.academic_repo.delete(record)
        await self._sync_completeness(user_id)

    async def get_academic_records(self, user_id: uuid.UUID) -> list[AcademicRecord]:
        profile_id = await self._get_profile_id(user_id)
        return await self.academic_repo.get_by_profile(profile_id)

    # ══════════════════════════════════════════════════════════════
    # CERTIFICATIONS
    # ══════════════════════════════════════════════════════════════

    async def add_certification(
        self, user_id: uuid.UUID, data: CertificationCreate
    ) -> Certification:
        profile_id = await self._get_profile_id(user_id)
        cert = Certification(profile_id=profile_id, **data.model_dump())
        created = await self.certification_repo.create(cert)
        await self._sync_completeness(user_id)
        return created

    async def update_certification(
        self, user_id: uuid.UUID, cert_id: uuid.UUID, data: CertificationUpdate
    ) -> Certification:
        profile_id = await self._get_profile_id(user_id)
        cert = await self.certification_repo.get_by_id(cert_id)

        if not cert or cert.profile_id != profile_id:
            raise NotFoundException(message="Certification not found.")

        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(cert, field, value)

        await self.session.commit()
        await self.session.refresh(cert)
        return cert

    async def remove_certification(self, user_id: uuid.UUID, cert_id: uuid.UUID) -> None:
        profile_id = await self._get_profile_id(user_id)
        cert = await self.certification_repo.get_by_id(cert_id)

        if not cert or cert.profile_id != profile_id:
            raise NotFoundException(message="Certification not found.")

        await self.certification_repo.delete(cert)
        await self._sync_completeness(user_id)

    async def get_certifications(self, user_id: uuid.UUID) -> list[Certification]:
        profile_id = await self._get_profile_id(user_id)
        return await self.certification_repo.get_by_profile(profile_id)

    # ══════════════════════════════════════════════════════════════
    # PROJECTS
    # ══════════════════════════════════════════════════════════════

    async def add_project(self, user_id: uuid.UUID, data: ProjectCreate) -> Project:
        profile_id = await self._get_profile_id(user_id)
        project = Project(profile_id=profile_id, **data.model_dump())
        created = await self.project_repo.create(project)
        await self._sync_completeness(user_id)
        return created

    async def update_project(
        self, user_id: uuid.UUID, project_id: uuid.UUID, data: ProjectUpdate
    ) -> Project:
        profile_id = await self._get_profile_id(user_id)
        project = await self.project_repo.get_by_id(project_id)

        if not project or project.profile_id != profile_id:
            raise NotFoundException(message="Project not found.")

        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(project, field, value)

        await self.session.commit()
        await self.session.refresh(project)
        return project

    async def remove_project(self, user_id: uuid.UUID, project_id: uuid.UUID) -> None:
        profile_id = await self._get_profile_id(user_id)
        project = await self.project_repo.get_by_id(project_id)

        if not project or project.profile_id != profile_id:
            raise NotFoundException(message="Project not found.")

        await self.project_repo.delete(project)
        await self._sync_completeness(user_id)

    async def get_projects(self, user_id: uuid.UUID) -> list[Project]:
        profile_id = await self._get_profile_id(user_id)
        return await self.project_repo.get_by_profile(profile_id)
