"""
Decision Twin AI — Async Database Session Management.

Provides:
- Async SQLAlchemy engine with connection pooling
- Async session factory
- FastAPI dependency for request-scoped sessions
- Engine lifecycle management

All database access MUST use AsyncSession. Synchronous sessions are
never permitted inside async endpoints.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import event
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import get_settings

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from sqlalchemy.ext.asyncio import AsyncEngine

# ── Engine & Session Factory ──────────────────────────────────────
# These are created lazily and reused across the application lifecycle.

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


_ASYNCPG_QUERY_PARSERS: tuple[tuple[str, type[int] | type[float]], ...] = (
    ("statement_cache_size", int),
    ("max_cached_statement_lifetime", int),
    ("max_cacheable_statement_size", int),
    ("timeout", float),
    ("command_timeout", float),
)


def normalize_asyncpg_engine_args(dsn_or_url: str | URL) -> tuple[URL, dict[str, Any]]:
    """Coerce numeric asyncpg URL query parameters and keep PgBouncer defaults."""
    url = make_url(dsn_or_url) if isinstance(dsn_or_url, str) else dsn_or_url
    if url.get_backend_name() == "sqlite":
        return url, {}

    query = dict(url.query)
    connect_args: dict[str, Any] = {}
    for key, parser in _ASYNCPG_QUERY_PARSERS:
        if key in query:
            raw = query.pop(key)
            value = raw[0] if isinstance(raw, (tuple, list)) else raw
            connect_args[key] = parser(value)

    # Required for the Supabase transaction pooler (PgBouncer).
    connect_args.setdefault("statement_cache_size", 0)
    return url.set(query=query), connect_args


def sqlite_engine(url: str | URL, **options: Any) -> AsyncEngine:
    engine = create_async_engine(url, **options)

    @event.listens_for(engine.sync_engine, "connect")
    def enforce_references(connection: Any, _record: Any) -> None:
        cursor = connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

    return engine


def get_engine() -> AsyncEngine:
    """
    Get or create the async SQLAlchemy engine.

    Uses connection pooling with pre-ping to detect stale connections.

    Returns:
        The shared async engine instance.
    """
    global _engine

    if _engine is None:
        settings = get_settings()
        url, connect_args = normalize_asyncpg_engine_args(settings.database_dsn)
        if url.get_backend_name() == "sqlite":
            _engine = sqlite_engine(url, echo=settings.app_debug)
        else:
            _engine = create_async_engine(
                url,
                pool_size=settings.db_pool_size,
                max_overflow=settings.db_max_overflow,
                pool_pre_ping=settings.db_pool_pre_ping,
                echo=settings.app_debug,
                pool_recycle=3600,
                connect_args=connect_args,
            )

    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """
    Get or create the async session factory.

    Returns:
        The shared session factory bound to the engine.
    """
    global _session_factory

    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autocommit=False,
            autoflush=False,
        )

    return _session_factory


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency that provides a request-scoped database session.

    The session is automatically committed on success and rolled back
    on exception. Always closed after the request completes.

    Yields:
        An AsyncSession for the duration of the request.
    """
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def dispose_engine() -> None:
    """
    Dispose the engine and close all connections.

    Called during application shutdown to cleanly release resources.
    """
    global _engine, _session_factory

    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None


def async_session_factory() -> AsyncSession:
    """Convenience callable returning a new request-scoped AsyncSession."""
    return get_session_factory()()


async def set_sqlite_engine() -> AsyncEngine:
    """Use local SQLite only when a developer has explicitly enabled fallback."""
    global _engine, _session_factory

    settings = get_settings()
    if not (settings.is_development and settings.allow_sqlite_fallback):
        raise RuntimeError("SQLite fallback requires development mode and explicit opt-in.")

    if _engine is not None:
        await _engine.dispose()

    _engine = sqlite_engine(
        "sqlite+aiosqlite:///./decisiontwin.db",
        echo=False,
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    _session_factory = async_sessionmaker(
        bind=_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )
    return _engine
