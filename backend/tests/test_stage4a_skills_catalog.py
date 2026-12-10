"""Stage 4A regression tests for authoritative skill catalog retrieval and valid UUID enforcement."""

from __future__ import annotations

from app.ml.seed_skills import SKILL_SEED


async def test_skill_catalog_returns_full_seeded_catalog_without_truncation(client, db_session):
    from app.db.catalog import seed_skills

    await seed_skills(db_session)
    await db_session.commit()

    response = await client.get("/api/v1/skills/catalog")
    assert response.status_code == 200, response.text
    items = response.json()["data"]
    # Failing before Fix A: BaseRepository.get_all() defaults to limit=20 instead of full catalog
    assert len(items) >= len(SKILL_SEED)
    assert all(len(item["id"]) == 36 for item in items)


async def test_skill_endpoint_rejects_legacy_non_uuid_and_accepts_catalog_or_custom(
    client, db_session
):
    from app.db.catalog import seed_skills

    await seed_skills(db_session)
    await db_session.commit()

    guest = await client.post("/api/v1/auth/guest", json={"name": "Skill Tester"})
    headers = {"Authorization": f"Bearer {guest.json()['data']['access_token']}"}

    # Invalid non-UUID identifier (the old Profile.tsx MASTER_SKILLS_CATALOG bug) must return 422
    invalid = await client.post(
        "/api/v1/skills",
        headers=headers,
        json={"skill_id": "1", "skill_name": "Python", "proficiency_level": 6},
    )
    assert invalid.status_code == 422

    # Selecting by real UUID works cleanly and prevents duplicates (409)
    catalog = (await client.get("/api/v1/skills/catalog", params={"q": "Python"})).json()["data"]
    py_id = next(s["id"] for s in catalog if s["name"] == "Python")

    created = await client.post(
        "/api/v1/skills",
        headers=headers,
        json={"skill_id": py_id, "skill_name": "Python", "proficiency_level": 8},
    )
    assert created.status_code == 201, created.text
    user_skill_id = created.json()["data"]["id"]

    # Updating proficiency works cleanly and persists across reads
    patched = await client.patch(
        f"/api/v1/skills/{user_skill_id}",
        headers=headers,
        json={"proficiency_level": 10},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["data"]["proficiency_level"] == 10

    dup = await client.post(
        "/api/v1/skills",
        headers=headers,
        json={"skill_id": py_id, "skill_name": "Python", "proficiency_level": 6},
    )
    assert dup.status_code == 409

    # Deleting by user_skill_id works cleanly
    deleted = await client.delete(f"/api/v1/skills/{user_skill_id}", headers=headers)
    assert deleted.status_code == 200, deleted.text

    # Custom skill without skill_id continues working cleanly
    custom = await client.post(
        "/api/v1/skills",
        headers=headers,
        json={"skill_name": "Custom Domain Skill", "category": "Other", "proficiency_level": 5},
    )
    assert custom.status_code == 201, custom.text


async def test_skill_catalog_supports_pagination_beyond_200_and_500_entries(client, db_session):
    from app.models.skill import Skill

    for idx in range(550):
        db_session.add(Skill(name=f"ScaleSkill-{idx:03d}", category="programming", is_verified=True))
    await db_session.commit()

    page1 = (await client.get("/api/v1/skills/catalog", params={"limit": 500, "offset": 0})).json()["data"]
    page2 = (await client.get("/api/v1/skills/catalog", params={"limit": 500, "offset": 500})).json()["data"]
    assert len(page1) == 500
    assert len(page2) == 50

    all_ids = {item["id"] for item in page1 + page2}
    assert len(all_ids) == 550

    tail_search = (
        await client.get("/api/v1/skills/catalog", params={"q": "ScaleSkill-549"})
    ).json()["data"]
    assert len(tail_search) == 1
    assert tail_search[0]["name"] == "ScaleSkill-549"


async def test_concurrent_duplicate_skill_additions_handle_unique_constraint(
    client, db_session, test_engine
):
    import asyncio

    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.core.exceptions import ConflictException
    from app.models.profile import StudentProfile
    from app.models.skill import Skill, UserSkill
    from app.schemas.skill import UserSkillCreate
    from app.services.twin_service import TwinDataService

    guest = await client.post("/api/v1/auth/guest", json={"name": "Race Tester"})
    assert guest.status_code in (200, 201)
    user_id = guest.json()["data"]["user"]["id"]
    import uuid as _uuid

    uid = _uuid.UUID(user_id)
    profile = (
        await db_session.execute(select(StudentProfile).where(StudentProfile.user_id == uid))
    ).scalar_one()
    skill = Skill(name="ConcurrencyPython", category="programming", is_verified=True)
    db_session.add(skill)
    await db_session.commit()

    factory = async_sessionmaker(test_engine, expire_on_commit=False, autoflush=False)
    precheck_barrier = asyncio.Barrier(2)

    async def attempt_add() -> str:
        async with factory() as s:
            svc = TwinDataService(s)
            # Synchronize both transactions past the initial SELECT check so DB UniqueConstraint fires
            orig_get = svc.user_skill_repo.get_by_profile_and_skill

            async def synchronized_get(pid, sid):
                res = await orig_get(pid, sid)
                await precheck_barrier.wait()
                return res

            svc.user_skill_repo.get_by_profile_and_skill = synchronized_get  # type: ignore[method-assign]
            try:
                await svc.add_skill(uid, UserSkillCreate(skill_id=skill.id, proficiency_level=7))
                await s.commit()
                return "created"
            except ConflictException:
                await s.rollback()
                return "conflict"

    outcomes = await asyncio.gather(attempt_add(), attempt_add())
    assert sorted(outcomes) == ["conflict", "created"]

    rows = (
        await db_session.execute(select(UserSkill).where(UserSkill.profile_id == profile.id))
    ).scalars().all()
    assert len(rows) == 1


async def test_savepoint_recovery_allows_subsequent_valid_write_in_same_session(db_session):
    from sqlalchemy import select

    from app.core.exceptions import ConflictException
    from app.models.profile import StudentProfile
    from app.models.skill import Skill, UserSkill
    from app.models.user import User
    from app.schemas.skill import UserSkillCreate
    from app.services.twin_service import TwinDataService

    user = User(
        email="savepoint-tester@example.com",
        hashed_password="x",
        first_name="Savepoint",
        last_name="Tester",
        is_active=True,
        role="student",
    )
    db_session.add(user)
    await db_session.flush()
    profile = StudentProfile(user_id=user.id)
    sk_one = Skill(name="SavepointSkillA", category="programming", is_verified=True)
    sk_two = Skill(name="SavepointSkillB", category="programming", is_verified=True)
    db_session.add_all([profile, sk_one, sk_two])
    await db_session.commit()

    # Pre-seed Skill A on profile so direct insert inside add_skill hits IntegrityError savepoint rollback
    db_session.add(UserSkill(profile_id=profile.id, skill_id=sk_one.id, proficiency_level=5))
    await db_session.commit()

    svc = TwinDataService(db_session)
    orig_get = svc.user_skill_repo.get_by_profile_and_skill

    async def bypass_precheck(pid, sid):
        if sid == sk_one.id:
            return None
        return await orig_get(pid, sid)

    svc.user_skill_repo.get_by_profile_and_skill = bypass_precheck  # type: ignore[method-assign]

    try:
        await svc.add_skill(user.id, UserSkillCreate(skill_id=sk_one.id, proficiency_level=8))
        raise AssertionError("Expected ConflictException from unique constraint savepoint")
    except ConflictException:
        pass

    # Subsequent valid write in the SAME session must succeed without transaction poisoning
    added_b = await svc.add_skill(user.id, UserSkillCreate(skill_id=sk_two.id, proficiency_level=7))
    await db_session.commit()
    assert added_b.skill_id == sk_two.id

    rows = (
        await db_session.execute(select(UserSkill).where(UserSkill.profile_id == profile.id))
    ).scalars().all()
    assert len(rows) == 2


async def test_proficiency_update_affects_downstream_recommendations(client, db_session):
    from app.db.catalog import seed_careers, seed_skills

    await seed_skills(db_session)
    await seed_careers(db_session)
    await db_session.commit()

    guest = await client.post("/api/v1/auth/guest", json={"name": "Proficiency Recs"})
    headers = {"Authorization": f"Bearer {guest.json()['data']['access_token']}"}

    catalog = (await client.get("/api/v1/skills/catalog", params={"q": "Python"})).json()["data"]
    py_id = next(s["id"] for s in catalog if s["name"] == "Python")

    added = await client.post(
        "/api/v1/skills",
        headers=headers,
        json={"skill_id": py_id, "skill_name": "Python", "proficiency_level": 1},
    )
    assert added.status_code == 201
    user_skill_id = added.json()["data"]["id"]

    rec_low = await client.post(
        "/api/v1/recommendations", headers=headers, json={"top_k": 20}
    )
    assert rec_low.status_code == 200
    scores_low = {
        r["career"]["title"]: r["ranking_score"] for r in rec_low.json()["data"]["recommendations"]
    }

    patched = await client.patch(
        f"/api/v1/skills/{user_skill_id}",
        headers=headers,
        json={"proficiency_level": 10},
    )
    assert patched.status_code == 200

    rec_high = await client.post(
        "/api/v1/recommendations", headers=headers, json={"top_k": 20}
    )
    assert rec_high.status_code == 200
    scores_high = {
        r["career"]["title"]: r["ranking_score"] for r in rec_high.json()["data"]["recommendations"]
    }

    assert scores_high["Data Scientist"] > scores_low["Data Scientist"]
