"""Interest catalog lifecycle and profile integration."""

from uuid import UUID

from fastapi import FastAPI
from sqlalchemy import select

from app.core.constants import InterestCategory
from app.lifespan import lifespan
from app.models.interest import Interest, UserInterest

URL = "/api/v1/interests"


async def test_startup_populates_all_interest_categories(client, db_session):
    async with lifespan(FastAPI()):
        response = await client.get(URL + "/catalog")
        assert response.status_code == 200
        items = response.json()["data"]
        assert {x["category"] for x in items} == {c.value for c in InterestCategory}
        assert len(items) == len({x["id"] for x in items}) == len({x["name"] for x in items})
        assert len(items) == 24
        assert not (await db_session.scalars(select(UserInterest))).all()
        # Release the read transaction before lifespan disposes the connection pool.
        await db_session.rollback()


async def test_interest_seed_preserves_existing_and_rolls_back(db_session):
    from app.db.catalog import seed_interests

    old = Interest(name="  rOBotics ", category="other", description="Keep this")
    db_session.add(old)
    await db_session.commit()
    old_id = old.id
    first = await seed_interests(db_session)
    assert first > 0
    assert await seed_interests(db_session) == 0
    await db_session.rollback()
    assert list(await db_session.scalars(select(Interest.id))) == [old_id]
    assert await seed_interests(db_session) == first
    await db_session.commit()
    rows = list(await db_session.scalars(select(Interest)))
    assert len(rows) == first + 1
    matches = [i for i in rows if i.name.strip().casefold() == "robotics"]
    assert [(i.id, i.category, i.description) for i in matches] == [(old_id, "other", "Keep this")]


async def test_interest_paging_and_filters(client, db_session):
    db_session.add_all([Interest(name=f"Topic {i:02}", category="science") for i in range(25)])
    db_session.add(Interest(name="Topic art", category="creative"))
    await db_session.commit()

    async def fetch(**params):
        response = await client.get(URL + "/catalog", params=params)
        assert response.status_code == 200
        return [i["name"] for i in response.json()["data"]]

    assert len(await fetch()) == 26
    assert await fetch(q="TOPIC", category="science", offset=23, limit=3) == [
        "Topic 23",
        "Topic 24",
    ]
    assert await fetch(category="creative") == ["Topic art"]
    assert (await client.get(URL + "/catalog?limit=0")).status_code == 422


async def test_profile_interest_round_trip(client, db_session):
    from app.db.catalog import seed_interests

    await seed_interests(db_session)
    await db_session.commit()
    item = (await client.get(URL + "/catalog?q=robotics")).json()["data"][0]
    assert UUID(item["id"])

    async def guest():
        r = await client.post("/api/v1/auth/guest", json={"name": "Student"})
        return {"Authorization": "Bearer " + r.json()["data"]["access_token"]}

    a, b = await guest(), await guest()
    body = {"interest_id": item["id"], "intensity_level": 5}
    r = await client.post(URL, headers=a, json=body)
    assert r.status_code == 201, r.text
    link = r.json()["data"]
    assert link["interest"]["id"] == item["id"]
    path = URL + "/" + link["id"]
    assert await seed_interests(db_session) == 0
    assert (await client.post(URL, headers=a, json=body)).status_code == 409
    assert (await client.delete(path, headers=b)).status_code == 404
    r = await client.patch(path, headers=a, json={"intensity_level": 7})
    assert r.status_code == 200
    assert (await client.get(URL, headers=a)).json()["data"][0]["intensity_level"] == 7
    assert (await client.delete(path, headers=a)).status_code == 200
    assert (await client.get(URL, headers=a)).json()["data"] == []
    assert (await client.get(URL + "/catalog?q=robotics")).json()["data"] == [item]
