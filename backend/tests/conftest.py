"""Each test owns a temporary database; application data is never cleaned up."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings, get_settings
from app.core.security import create_access_token
from app.db.session import dispose_engine, get_db, get_engine
from app.models.base import Base

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator


def get_test_settings(database_url: str = "sqlite+aiosqlite:///:memory:") -> Settings:
    """Explicit inputs override process variables; dotenv loading is disabled."""
    return Settings(
        _env_file=None,
        app_env="testing",
        app_debug=False,
        database_url=database_url,
        allow_sqlite_fallback=False,
        jwt_secret_key="test-secret-key-that-is-at-least-32-characters-long",
        log_level="WARNING",
    )


@pytest_asyncio.fixture(autouse=True)
async def isolated_settings(tmp_path, monkeypatch) -> AsyncGenerator[Settings, None]:
    """Redirect even direct session-factory calls into the test's own database."""
    settings = get_test_settings(f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATABASE_URL", settings.database_dsn)
    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("APP_DEBUG", "false")
    monkeypatch.setenv("ALLOW_SQLITE_FALLBACK", "false")
    monkeypatch.setenv("JWT_SECRET_KEY", settings.jwt_secret_key)
    get_settings.cache_clear()
    try:
        yield settings
    finally:
        await dispose_engine()
        get_settings.cache_clear()


@pytest_asyncio.fixture
async def test_engine(isolated_settings):
    """Create schema only in this test's database; never drop application tables."""
    import app.models  # noqa: F401

    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine


@pytest_asyncio.fixture
async def db_session(test_engine) -> AsyncGenerator[AsyncSession, None]:
    factory = async_sessionmaker(test_engine, expire_on_commit=False, autoflush=False)
    async with factory() as session:
        yield session


@pytest_asyncio.fixture
async def client(db_session: AsyncSession, isolated_settings) -> AsyncGenerator[AsyncClient, None]:
    # Import after test settings are active, including for the module-level app.
    from app.main import create_app

    app = create_app()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        try:
            yield db_session
            await db_session.commit()
        except Exception:
            await db_session.rollback()
            raise

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: isolated_settings
    try:
        # Lifespan is tested separately; API tests do not run seed/backup jobs.
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            yield ac
    finally:
        app.dependency_overrides.clear()


def make_auth_headers(user_id: str | None = None, role: str = "student") -> dict[str, str]:
    token = create_access_token(
        subject=user_id or str(uuid.uuid4()), role=role, settings=get_test_settings()
    )
    return {"Authorization": f"Bearer {token}"}
