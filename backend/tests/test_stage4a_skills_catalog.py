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
