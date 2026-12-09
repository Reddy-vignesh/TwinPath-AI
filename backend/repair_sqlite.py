"""Build a new migrated database from a read-only legacy SQLite snapshot."""
# SQL identifiers below are validated against model metadata.
# ruff: noqa: S608, T201

import argparse
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from uuid import UUID

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, create_engine

from app.models.base import GUID, Base

ROOT = Path(__file__).resolve().parent


def migrate(connection):
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    config.attributes["connection"] = connection
    command.upgrade(config, "head")


def signature(row):
    return tuple(
        (k, v) for k, v in sorted(row.items()) if k not in {"id", "created_at", "updated_at"}
    )


def copy_records(source, target):
    source.row_factory = sqlite3.Row
    source.execute("BEGIN")
    tables = {r[0] for r in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    unknown = tables - set(Base.metadata.tables) - {"alembic_version", "sqlite_sequence"}
    if unknown or not {"users", "student_profiles", "careers"} <= tables:
        raise ValueError("Unexpected source schema. Review before importing.")
    removed = Counter()
    profiles, aliases = {}, {}
    for table in Base.metadata.sorted_tables:
        name = table.name
        if name not in tables:
            continue
        rows = [dict(r) for r in source.execute(f'SELECT * FROM "{name}"')]
        # Prefer existing canonical records; never collapse duplicates within one profile.
        if name == "student_profiles":
            rows.sort(key=lambda r: len(r["user_id"]) != 36)
        if "profile_id" in table.c:
            rows.sort(key=lambda r: str(UUID(r["profile_id"])) in aliases)
        originals = Counter()
        for row in rows:
            if name == "careers" and "education_level_min" in row:
                legacy = row.pop("education_level_min")
                if legacy and row.get("required_education") not in (None, legacy):
                    raise ValueError("Conflicting career education fields")
                row["required_education"] = row.get("required_education") or legacy
            if set(row) - set(table.c.keys()):
                raise ValueError(f"Unexpected columns in {name}")
            for col in table.columns:
                if isinstance(col.type, GUID) and row.get(col.name) is not None:
                    row[col.name] = str(UUID(row[col.name]))
            if name == "student_profiles":
                existing = profiles.setdefault(row["user_id"], row)
                if existing is not row:
                    if signature(existing) != signature(row):
                        raise ValueError("Conflicting profiles require manual review")
                    aliases[row["id"]] = existing["id"]
                    removed[name] += 1
                    continue
            if "profile_id" in row:
                old = row["profile_id"]
                row["profile_id"] = aliases.get(old, old)
                key = signature(row)
                if (
                    old in aliases
                    and originals[key]
                    and name in {"user_skills", "user_interests", "projects", "certifications"}
                ):
                    originals[key] -= 1
                    removed[name] += 1
                    continue
                if old not in aliases:
                    originals[key] += 1
            columns = ", ".join(f'"{k}"' for k in row)
            placeholders = ", ".join("?" for _ in row)
            target.exec_driver_sql(
                f'INSERT INTO "{name}" ({columns}) VALUES ({placeholders})', tuple(row.values())
            )
    for child, field in [
        ("user_skills", "skills"),
        ("projects", "projects"),
        ("certifications", "certifications"),
    ]:
        target.exec_driver_sql(
            f"UPDATE student_profiles SET total_{field}_count = "
            f"(SELECT count(*) FROM {child} WHERE profile_id=student_profiles.id)"
        )
    if target.exec_driver_sql("PRAGMA foreign_key_check").first():
        raise ValueError("Unresolved references")
    if target.exec_driver_sql("PRAGMA integrity_check").scalar() != "ok":
        raise ValueError("SQLite integrity check failed")
    return dict(removed)


def repair(source: Path, output: Path):
    source = source.resolve(strict=True)
    output = output.resolve()
    output.touch(exist_ok=False)
    engine = create_engine(URL.create("sqlite", database=str(output)), hide_parameters=True)
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as db:
            with engine.begin() as conn:
                conn.exec_driver_sql("PRAGMA foreign_keys=ON")
                migrate(conn)
                return copy_records(db, conn)
    except Exception:
        engine.dispose()
        output.unlink()
        raise
    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print("Matching duplicates consolidated:", repair(args.source, args.output))
