"""Regression checks for database isolation and fail-closed startup."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy import inspect, text

from app.config import Settings, get_settings
from app.db import session as database
from tests.conftest import get_test_settings


def test_test_settings_ignore_application_database(monkeypatch, tmp_path):
    dangerous_url = "postgresql+asyncpg://app:secret@production.invalid/customer_data"
    monkeypatch.setenv("DATABASE_URL", dangerous_url)
    (tmp_path / ".env").write_text(f"DATABASE_URL={dangerous_url}\n", encoding="utf-8")
    assert get_test_settings().database_dsn == "sqlite+aiosqlite:///:memory:"


async def test_test_database_is_temporary_and_schema_is_created(test_engine, tmp_path):
    assert test_engine.url.database == (tmp_path / "test.db").as_posix()
    async with test_engine.connect() as connection:
        tables = await connection.run_sync(lambda conn: inspect(conn).get_table_names())
    assert "users" in tables


@pytest.mark.parametrize("attempt", [1, 2])
async def test_commits_do_not_leak_between_tests(db_session, attempt):
    # A persistent shared database would fail on the second CREATE TABLE.
    await db_session.execute(text("CREATE TABLE isolation_probe (value INTEGER)"))
    await db_session.execute(
        text("INSERT INTO isolation_probe VALUES (:value)"), {"value": attempt}
    )
    await db_session.commit()
    assert await db_session.scalar(text("SELECT count(*) FROM isolation_probe")) == 1


@pytest.mark.parametrize("environment", ["testing", "production"])
def test_fallback_cannot_be_enabled_outside_development(environment):
    with pytest.raises(ValidationError, match="only permitted in development"):
        Settings(
            _env_file=None,
            app_env=environment,
            allow_sqlite_fallback=True,
            jwt_secret_key="test-secret-key-that-is-at-least-32-characters-long",
        )


@pytest.mark.parametrize("environment", ["development", "testing", "production"])
async def test_database_failure_aborts_startup_without_opt_in(monkeypatch, environment, tmp_path):
    import app.lifespan as lifecycle

    settings = get_test_settings().model_copy(update={"app_env": environment})
    monkeypatch.setattr(lifecycle, "get_settings", lambda: settings)
    engine = MagicMock()
    engine.connect.side_effect = OSError("Database is offline")
    monkeypatch.setattr(lifecycle, "get_engine", lambda: engine)
    cleanup = AsyncMock()
    fallback = AsyncMock()
    monkeypatch.setattr(lifecycle, "dispose_engine", cleanup)
    monkeypatch.setattr(database, "set_sqlite_engine", fallback)
    with pytest.raises(RuntimeError, match="startup aborted"):
        async with lifecycle.lifespan(FastAPI()):
            pytest.fail("Application must not start without its database")
    fallback.assert_not_awaited()
    cleanup.assert_awaited_once()
    assert not (tmp_path / "decisiontwin.db").exists()


async def test_fallback_helper_requires_explicit_opt_in(tmp_path):
    with pytest.raises(RuntimeError, match="explicit opt-in"):
        await database.set_sqlite_engine()
    assert not (tmp_path / "decisiontwin.db").exists()


async def test_developer_can_explicitly_enable_fallback(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ALLOW_SQLITE_FALLBACK", "true")
    get_settings.cache_clear()
    engine = await database.set_sqlite_engine()
    async with engine.connect() as connection:
        assert await connection.scalar(text("SELECT 1")) == 1
    assert (tmp_path / "decisiontwin.db").is_file()


async def test_failed_fallback_schema_aborts_startup(monkeypatch):
    import app.lifespan as lifecycle

    settings = get_test_settings().model_copy(
        update={"app_env": "development", "allow_sqlite_fallback": True}
    )
    monkeypatch.setattr(lifecycle, "get_settings", lambda: settings)
    primary = MagicMock()
    primary.connect.side_effect = OSError("Database is offline")
    fallback = MagicMock()
    fallback.begin.side_effect = OSError("Read-only filesystem")
    monkeypatch.setattr(lifecycle, "get_engine", lambda: primary)
    monkeypatch.setattr(database, "set_sqlite_engine", AsyncMock(return_value=fallback))
    cleanup = AsyncMock()
    monkeypatch.setattr(lifecycle, "dispose_engine", cleanup)
    with pytest.raises(RuntimeError, match="schema initialization failed"):
        async with lifecycle.lifespan(FastAPI()):
            pytest.fail("Application must not start after schema initialization fails")
    cleanup.assert_awaited_once()


@pytest.mark.parametrize("path", ["/health", "/api/health", "/api/v1/health"])
async def test_health_routes_import_and_respond(client, path):
    response = await client.get(path)
    assert response.status_code == 200


def test_openapi_schema_can_be_generated():
    from app.main import create_app

    assert "/api/v1/health" in create_app().openapi()["paths"]
