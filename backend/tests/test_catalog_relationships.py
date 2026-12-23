"""Catalog reads must not load every profile association implicitly."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.orm import selectinload

from app.models.interest import Interest, UserInterest
from app.models.profile import StudentProfile
from app.models.skill import Skill, UserSkill
from app.models.user import User


@pytest.mark.parametrize(
    "model,link,reverse,forward",
    [
        (Skill, UserSkill, Skill.user_skills, "skill"),
        (Interest, UserInterest, Interest.user_interests, "interest"),
    ],
)
@pytest.mark.parametrize("eager", [False, True])
async def test_catalog_reverse_links(db_session, model, link, reverse, forward, eager):
    user = User(email="catalog@example.org", hashed_password="!", first_name="A", last_name="B")
    db_session.add(user)
    await db_session.flush()
    profile = StudentProfile(user_id=user.id)
    item = model(name="Catalog test")
    db_session.add_all([profile, item])
    await db_session.flush()
    profile_id = profile.id
    db_session.add(link(profile_id=profile_id, **{forward: item}))
    await db_session.commit()
    db_session.expunge_all()

    query = select(model).where(model.name == "Catalog test")
    if eager:
        query = query.options(selectinload(reverse))
    loaded = (await db_session.scalars(query)).one()
    if eager:
        associations = getattr(loaded, reverse.key)
        assert [row.profile_id for row in associations] == [profile_id]
        assert getattr(associations[0], forward) is loaded
    else:
        with pytest.raises(InvalidRequestError, match="lazy='raise'"):
            getattr(loaded, reverse.key)

    await db_session.delete(loaded)
    await db_session.commit()
    db_session.expunge_all()
    assert await db_session.scalar(select(func.count()).select_from(link)) == 0
    assert await db_session.get(StudentProfile, profile_id) is not None
