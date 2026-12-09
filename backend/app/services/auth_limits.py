"""Shared, atomic authentication limits. Reserve before verifying credentials."""

import hashlib
import time
from typing import Any

from sqlalchemy import case, delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import RateLimitExceededException
from app.models.auth_limit import AuthLimit


async def reserve(session: AsyncSession, action: str, email: str, limit: int, seconds: int) -> str:
    key = hashlib.sha256(f"{action}:{email.lower()}".encode()).hexdigest()
    now = int(time.time())
    insert = sqlite_insert if session.get_bind().dialect.name == "sqlite" else pg_insert
    expired = AuthLimit.until <= now
    stmt: Any = insert(AuthLimit).values(key=key, attempts=1, until=now + seconds)
    stmt = stmt.on_conflict_do_update(
        index_elements=[AuthLimit.key],
        set_={
            "attempts": case((expired, 1), else_=AuthLimit.attempts + 1),
            "until": case((expired, now + seconds), else_=AuthLimit.until),
        },
        where=expired | (AuthLimit.attempts < limit),
    ).returning(AuthLimit.key)
    if await session.scalar(stmt) is None:
        raise RateLimitExceededException(message="Too many attempts. Please try again later.")
    await session.execute(delete(AuthLimit).where(expired))
    # Failed requests roll back their own transaction, never this reservation.
    await session.commit()
    return key
