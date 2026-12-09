"""Database integrity checks against disposable schemas and real service paths."""

from uuid import UUID, uuid4

import pytest
from repair_sqlite import migrate, repair
from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.db.catalog import seed_careers, seed_skills
from app.ml.seed_data import CAREER_SEED_DATA
from app.ml.seed_skills import SKILL_SEED
from app.models.base import Base
from app.models.career import Career
from app.models.interest import Interest
from app.models.profile import StudentProfile
from app.models.skill import Skill
from app.schemas.academic import AcademicRecordCreate
from app.schemas.certification import CertificationCreate
from app.schemas.interest import UserInterestCreate
from app.schemas.project import ProjectCreate
from app.schemas.skill import UserSkillCreate
from app.services.twin_service import TwinDataService


def test_migration_chain_and_safe_copy(tmp_path):
    source = tmp_path / "legacy.db"
    engine = create_engine("sqlite:///" + source.as_posix())
    with engine.begin() as conn:
        migrate(conn)
        migrate(conn)
        inspector = inspect(conn)
        for table in Base.metadata.sorted_tables:
            assert {c["name"] for c in inspector.get_columns(table.name)} == set(table.c.keys())
        uid = uuid4()
        conn.exec_driver_sql(
            "INSERT INTO users (id,email,hashed_password,first_name,last_name,role,is_active,email_verified)"
            " VALUES (?, 'test@example.org','!', 'a','b','student',1,0)",
            (str(uid),),
        )
        for value in [uid.hex, str(uid)]:
            conn.exec_driver_sql(
                "INSERT INTO student_profiles (id,user_id,twin_completeness_score,total_skills_count,"
                "total_projects_count,total_certifications_count) VALUES (?,?,0,0,0,0)",
                (str(uuid4()), value),
            )
    engine.dispose()
    before = source.read_bytes()
    output = tmp_path / "fixed.db"
    assert repair(source, output) == {"student_profiles": 1}
    assert source.read_bytes() == before
    with pytest.raises(FileExistsError):
        repair(source, output)
    with engine.begin() as conn:
        conn.exec_driver_sql("UPDATE student_profiles SET bio='different' WHERE length(user_id)=32")
    engine.dispose()
    with pytest.raises(ValueError, match="Conflicting profiles"):
        repair(source, tmp_path / "conflict.db")


async def test_catalog_repair_and_inactive_records(db_session, client):
    db_session.add(Skill(name="Python", category="custom"))
    db_session.add(Career(title="Software Engineer", category="custom", is_active=False))
    await db_session.commit()
    assert (await seed_careers(db_session))["created"] == len(CAREER_SEED_DATA) - 1
    assert await seed_skills(db_session) == len(SKILL_SEED) - 1
    await db_session.commit()
    assert (await seed_careers(db_session))["skipped"] == len(CAREER_SEED_DATA)
    assert await seed_skills(db_session) == 0
    career = await db_session.scalar(select(Career).where(Career.title == "Software Engineer"))
    assert career.category == "custom" and career.short_description and career.required_education
    assert (await client.get("/api/v1/careers/" + str(career.id))).status_code == 404
    assert (await client.get("/api/v1/careers?q=Software%20Engineer")).json()["data"] == []


async def test_foreign_keys_and_cascade(client, db_session):
    assert await db_session.scalar(text("PRAGMA foreign_keys")) == 1
    db_session.add(StudentProfile(user_id=uuid4()))
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()
    result = await client.post("/api/v1/auth/demo")
    headers = {"Authorization": "Bearer " + result.json()["data"]["access_token"]}
    assert (
        await client.post("/api/v1/feedback", headers=headers, json={"message": "test"})
    ).status_code == 201
    assert (await client.delete("/api/v1/auth/me", headers=headers)).status_code == 200
    for table in ["users", "student_profiles", "refresh_tokens", "projects", "user_skills"]:
        assert await db_session.scalar(text(f"SELECT count(*) FROM {table}")) == 0
    assert (
        await db_session.scalar(text("SELECT count(*) FROM feedback_reports WHERE user_id IS NULL"))
        == 1
    )
    assert not (await db_session.execute(text("PRAGMA foreign_key_check"))).all()


async def test_profile_mutations_and_deletions(client, db_session):
    guest = await client.post("/api/v1/auth/guest", json={"name": "Student"})
    uid = UUID(guest.json()["data"]["user"]["id"])
    service = TwinDataService(db_session)
    interest = Interest(name="Design")
    db_session.add(interest)
    await db_session.flush()
    link = await service.add_interest(uid, UserInterestCreate(interest_id=interest.id))
    skill = await service.add_skill(uid, UserSkillCreate(skill_name="Python"))
    project = await service.add_project(uid, ProjectCreate(title="Project"))
    cert = await service.add_certification(
        uid,
        CertificationCreate(
            name="Certificate", issuing_organization="School", issue_date="2025-01-01"
        ),
    )
    record = await service.add_academic_record(
        uid,
        AcademicRecordCreate(
            institution="School",
            degree="BS",
            major="CS",
            start_date="2024-01-01",
            course_grades=[{"course_name": "Databases", "grade": "A"}],
        ),
    )
    assert len(record.course_grades) == 1
    profile = await db_session.scalar(select(StudentProfile))
    assert (
        profile.total_projects_count
        == profile.total_skills_count
        == profile.total_certifications_count
        == 1
    )
    await service.remove_interest(uid, link.id)
    await service.remove_skill(uid, skill.id)
    await service.remove_project(uid, project.id)
    await service.remove_certification(uid, cert.id)
    await service.remove_academic_record(uid, record.id)
    assert await db_session.scalar(text("SELECT count(*) FROM course_grades")) == 0
    assert (
        profile.total_projects_count
        == profile.total_skills_count
        == profile.total_certifications_count
        == 0
    )
    await service.profile_service.delete_profile(uid)
    assert await db_session.scalar(select(func.count()).select_from(StudentProfile)) == 0


async def test_startup_seeds_catalogs(isolated_settings, test_engine):
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.lifespan import lifespan

    async with lifespan(FastAPI()), async_sessionmaker(test_engine)() as session:
        assert await session.scalar(select(func.count()).select_from(Career)) == len(
            CAREER_SEED_DATA
        )
        assert await session.scalar(select(func.count()).select_from(Skill)) == len(SKILL_SEED)
