import gzip
from pathlib import Path
import sqlite3
from contextlib import closing
from unittest.mock import AsyncMock

import pytest
from fastapi import Response
from pydantic import ValidationError
from sqlalchemy.engine import make_url

from app.config import Settings, get_settings
from app.api.v1.endpoints.health import readiness_check
from app.services.backup_service import create_database_backup


async def test_failed_readiness_is_503_and_sanitized():
    session = AsyncMock()
    session.execute.side_effect = RuntimeError("secret-host-password")
    response = Response()
    result = await readiness_check(response, session, get_settings())
    assert response.status_code == 503
    assert "secret-host-password" not in str(result)
    session.rollback.assert_awaited_once()


def test_backup_uses_configured_database_and_can_restore(tmp_path, monkeypatch):
    source = tmp_path / "selected.db"
    other = tmp_path / "decisiontwin.db"
    for path, value in [(source, 42), (other, 99)]:
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("CREATE TABLE sample (value INTEGER)")
            connection.execute("INSERT INTO sample VALUES (?)", (value,))
    monkeypatch.setattr(get_settings(), "database_url", "sqlite+aiosqlite:///" + source.as_posix())
    monkeypatch.setattr(get_settings(), "backup_directory", str(tmp_path / "snapshots"))
    for _ in range(9):
        backup = Path(create_database_backup())
    assert len(list(backup.parent.glob("*.gz"))) == 7
    assert not list(backup.parent.glob("*.partial"))
    restored = tmp_path / "restored.db"
    restored.write_bytes(gzip.decompress(backup.read_bytes()))
    with closing(sqlite3.connect(restored)) as connection:
        assert connection.execute("SELECT value FROM sample").fetchone()[0] == 42
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_missing_backup_source_is_not_created(tmp_path, monkeypatch):
    missing = tmp_path / "missing.db"
    monkeypatch.setattr(get_settings(), "database_url", "sqlite+aiosqlite:///" + missing.as_posix())
    with pytest.raises(FileNotFoundError):
        create_database_backup()
    assert not missing.exists()


def test_database_component_password_is_encoded():
    settings = Settings(_env_file=None, database_url=None, postgres_password="p@ss:/?#word")
    assert make_url(settings.database_dsn).password == "p@ss:/?#word"


@pytest.mark.parametrize(
    ("raw_url", "expected_url"),
    [
        ("postgres://user:pass@host:5432/db", "postgresql+asyncpg://user:pass@host:5432/db"),
        ("postgresql://user:pass@host:5432/db", "postgresql+asyncpg://user:pass@host:5432/db"),
        (
            "postgresql+asyncpg://user:pass@host:5432/db",
            "postgresql+asyncpg://user:pass@host:5432/db",
        ),
    ],
)
def test_database_url_normalizes_to_asyncpg(raw_url, expected_url):
    settings = Settings(_env_file=None, database_url=raw_url)
    assert settings.database_dsn == expected_url


def test_cors_origins_strip_trailing_slashes():
    settings = Settings(
        _env_file=None,
        cors_origins="https://twinpath-ai-staging.onrender.com/, http://localhost:5173",
    )
    assert settings.cors_origin_list == [
        "https://twinpath-ai-staging.onrender.com",
        "http://localhost:5173",
    ]


async def test_production_health_probe_bypasses_https_redirect(monkeypatch):
    import httpx
    from app.config import get_settings
    from app.main import create_app

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_DEBUG", "false")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost:5432/db")
    monkeypatch.setenv("JWT_SECRET_KEY", "safe-test-secret-of-at-least-32-characters")
    get_settings.cache_clear()
    try:
        app = create_app()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://10.0.0.12:8000",
        ) as client:
            health_resp = await client.get("/api/v1/health")
            other_resp = await client.get("/api/v1/careers")
        assert health_resp.status_code == 200
        assert other_resp.status_code == 308
    finally:
        get_settings.cache_clear()


def test_production_rejects_debug_and_default_database_password():
    for options in [{"app_debug": True}, {}]:
        with pytest.raises(ValidationError):
            Settings(_env_file=None, database_url=None, app_env="production",
                     jwt_secret_key="safe-test-secret-of-at-least-32-characters", **options)


async def test_normalize_asyncpg_engine_args_coerces_query_ints():
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.db.session import normalize_asyncpg_engine_args

    clean_url, connect_args = normalize_asyncpg_engine_args(
        "postgresql+asyncpg://u:p@127.0.0.1:59999/db"
        "?statement_cache_size=0&max_cached_statement_lifetime=10"
        "&max_cacheable_statement_size=1024&timeout=5&ssl=require"
    )
    assert dict(clean_url.query) == {"ssl": "require"}
    assert connect_args == {
        "statement_cache_size": 0,
        "max_cached_statement_lifetime": 10,
        "max_cacheable_statement_size": 1024,
        "timeout": 5.0,
    }
    engine = create_async_engine(clean_url, connect_args=connect_args)
    try:
        with pytest.raises(OSError):
            async with engine.connect():
                pass
    finally:
        await engine.dispose()


async def test_ready_and_median(client, db_session):
    from app.models.user import User
    from app.models.profile import StudentProfile
    from app.services.analytics_service import AnalyticsService
    response = await client.get("/api/v1/health/ready")
    assert response.status_code == 200
    analytics = AnalyticsService(db_session)
    for i, (score, expected) in enumerate([(0.9,0.9),(0.1,0.5),(0.3,0.3),(0.5,0.4)]):
        user = User(email=f"user{i}@example.org", first_name="A",last_name="B",hashed_password="unused")
        db_session.add(user)
        await db_session.flush()
        db_session.add(StudentProfile(user_id=user.id,twin_completeness_score=score))
        await db_session.flush()
        assert (await analytics._get_completeness_distribution())["median_score"] == expected

    from app.models.skill import Skill, UserSkill
    skill = Skill(name="Demo", category="tool")
    db_session.add(skill)
    await db_session.flush()
    from sqlalchemy import select
    profiles = (await db_session.scalars(select(StudentProfile))).all()
    for profile in profiles[:2]:
        db_session.add(UserSkill(profile_id=profile.id,skill_id=skill.id,proficiency_level=3))
    await db_session.flush()
    dashboard = await analytics.get_dashboard()
    assert dashboard["overview"]["total_profiles"] == 4
    assert dashboard["completeness_distribution"]["median_score"] == 0.4
    assert dashboard["top_skills"][0]["user_count"] == 2
    categories = (await analytics.get_skill_analytics())["categories"]
    assert categories == [{"category":"tool","catalog_count":1,"users_with_category":2}]
