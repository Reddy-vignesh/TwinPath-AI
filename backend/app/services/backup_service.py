"""Explicit SQLite snapshot command; schedule one instance outside web workers."""

from __future__ import annotations

import gzip
import shutil
import sqlite3
import uuid
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.engine import make_url

from app.config import get_settings


def get_backup_directory() -> Path:
    directory = Path(get_settings().backup_directory).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def create_database_backup() -> str:
    settings = get_settings()
    url = make_url(settings.database_dsn)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        raise ValueError(
            "This command requires file-based SQLite. Configure and verify "
            "PostgreSQL backups separately."
        )
    source = Path(url.database).resolve(strict=True)
    directory = get_backup_directory()
    # Separate retention groups for different databases in the same backup directory.
    group = uuid.uuid5(uuid.NAMESPACE_URL, str(source)).hex[:12]
    name = f"backup_{group}_{datetime.now(UTC):%Y%m%d_%H%M%S_%f}_{uuid.uuid4().hex[:8]}"
    snapshot = directory / (name + ".db")
    partial = directory / (name + ".db.gz.partial")
    final = directory / (name + ".db.gz")
    try:
        with (
            closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(snapshot)) as dest,
        ):
            src.backup(dest)
            if dest.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("Backup integrity check failed")
        with snapshot.open("rb") as src, gzip.open(partial, "wb") as dest:
            shutil.copyfileobj(src, dest)
        partial.replace(final)
        backups = sorted(directory.glob(f"backup_{group}_*.db.gz"), reverse=True)
        for old in backups[7:]:
            old.unlink()
        return str(final)
    finally:
        snapshot.unlink(missing_ok=True)
        partial.unlink(missing_ok=True)


if __name__ == "__main__":
    print(create_database_backup())  # noqa: T201 - CLI result
