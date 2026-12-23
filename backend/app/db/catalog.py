"""Catalog writes share the caller's transaction and tolerate competing workers."""

import base64
import hashlib
import json
import uuid
from collections.abc import Callable, Sequence
from typing import Any
from uuid import NAMESPACE_DNS, uuid5

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import InterestCategory
from app.ml.seed_data import CAREER_SEED_DATA
from app.ml.seed_skills import SKILL_SEED
from app.models.career import Career
from app.models.interest import Interest
from app.models.skill import Skill

MANIFEST_TYPE_SKILL_SEED = "catalog_skill_seed_v1"
MANIFEST_MAX_B64_CHARS = 1000


def build_seed_manifest_chunks(
    skill_report: dict[str, Any],
    manifest_id: str | None = None,
    manifest_type: str = MANIFEST_TYPE_SKILL_SEED,
    max_b64_chars: int = MANIFEST_MAX_B64_CHARS,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Encode a seed report into deterministic, checksummed chunks keeping log lines < 2 KB."""
    if max_b64_chars <= 0:
        raise ValueError("max_b64_chars must be positive.")
    mid = manifest_id or str(uuid.uuid4())
    payload_dict = {
        "inserted_skill_ids": list(skill_report.get("inserted_skill_ids", [])),
        "inserted_skill_names": list(skill_report.get("inserted_skill_names", [])),
        "updated_categories": list(skill_report.get("updated_categories", [])),
    }
    payload_bytes = json.dumps(payload_dict, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(payload_bytes).hexdigest()
    encoded = base64.b64encode(payload_bytes).decode("ascii")
    slices = [encoded[i : i + max_b64_chars] for i in range(0, len(encoded), max_b64_chars)]
    total = len(slices)
    chunks = [
        {
            "manifest_id": mid,
            "manifest_type": manifest_type,
            "chunk_index": idx,
            "chunk_total": total,
            "manifest_sha256": digest,
            "payload_b64": slice_text,
        }
        for idx, slice_text in enumerate(slices)
    ]
    summary = {
        "manifest_id": mid,
        "manifest_type": manifest_type,
        "chunk_total": total,
        "manifest_sha256": digest,
        "payload_bytes": len(payload_bytes),
        "inserted_count": len(payload_dict["inserted_skill_ids"]),
        "updated_categories_count": len(payload_dict["updated_categories"]),
    }
    return summary, chunks


def reconstruct_seed_manifest(
    chunks: Sequence[dict[str, Any]],
    expected_manifest_id: str | None = None,
    expected_sha256: str | None = None,
    expected_type: str = MANIFEST_TYPE_SKILL_SEED,
) -> dict[str, Any]:
    """Reconstruct and strictly verify completeness, uniqueness, and SHA-256 of chunk logs."""
    if not chunks:
        raise ValueError("No manifest chunks provided.")

    seen_ids = {str(c.get("manifest_id", "")) for c in chunks}
    if len(seen_ids) != 1 or "" in seen_ids:
        raise ValueError(f"Mixed or missing manifest_id values: {sorted(seen_ids)}")
    mid = next(iter(seen_ids))
    if expected_manifest_id and mid != expected_manifest_id:
        raise ValueError(f"manifest_id mismatch: got {mid}, expected {expected_manifest_id}")

    seen_types = {str(c.get("manifest_type", "")) for c in chunks}
    if seen_types != {expected_type}:
        raise ValueError(f"manifest_type mismatch: got {sorted(seen_types)}")

    seen_totals = {c.get("chunk_total") for c in chunks}
    if len(seen_totals) != 1:
        raise ValueError(f"Inconsistent chunk_total values: {seen_totals}")
    total = next(iter(seen_totals))
    if not isinstance(total, int) or total <= 0:
        raise ValueError(f"Invalid chunk_total: {total!r}")

    seen_hashes = {str(c.get("manifest_sha256", "")) for c in chunks}
    if len(seen_hashes) != 1 or "" in seen_hashes:
        raise ValueError("Inconsistent or missing manifest_sha256 across chunks.")
    digest = next(iter(seen_hashes))
    if expected_sha256 and digest != expected_sha256:
        raise ValueError(f"manifest_sha256 header mismatch: {digest} != {expected_sha256}")

    by_index: dict[int, str] = {}
    for chunk in chunks:
        idx = chunk.get("chunk_index")
        if not isinstance(idx, int) or not (0 <= idx < total):
            raise ValueError(f"Out-of-range chunk_index: {idx!r} (expected 0..{total - 1})")
        if idx in by_index:
            raise ValueError(f"Duplicate chunk_index detected: {idx}")
        payload_b64 = chunk.get("payload_b64")
        if not isinstance(payload_b64, str) or not payload_b64:
            raise ValueError(f"Empty or invalid payload_b64 at chunk_index {idx}")
        by_index[idx] = payload_b64

    missing = [i for i in range(total) if i not in by_index]
    if missing:
        raise ValueError(f"Missing manifest chunk indices: {missing}")

    joined_b64 = "".join(by_index[i] for i in range(total))
    try:
        raw_bytes = base64.b64decode(joined_b64.encode("ascii"), validate=True)
    except Exception as exc:
        raise ValueError("Corrupted base64 payload in manifest chunks.") from exc

    actual_sha = hashlib.sha256(raw_bytes).hexdigest()
    if actual_sha != digest:
        raise ValueError(f"Manifest checksum mismatch: computed {actual_sha}, expected {digest}")

    return dict(json.loads(raw_bytes.decode("utf-8")))


def insert_for(session: AsyncSession) -> Callable[..., Any]:
    return sqlite_insert if session.get_bind().dialect.name == "sqlite" else pg_insert


# Starter topics are independent of user selections and career ranking weights.
INTEREST_TOPICS = {
    InterestCategory.TECHNOLOGY: (
        "Software Development",
        "Artificial Intelligence",
        "Cybersecurity",
        "Cloud Computing",
    ),
    InterestCategory.BUSINESS: (
        "Entrepreneurship",
        "Finance",
        "Product Management",
        "Digital Marketing",
    ),
    InterestCategory.CREATIVE: ("Visual Design", "Writing", "Music"),
    InterestCategory.SCIENCE: ("Data Science", "Mathematics", "Environmental Science"),
    InterestCategory.HEALTHCARE: ("Public Health", "Medical Technology"),
    InterestCategory.EDUCATION: ("Teaching", "Learning Technology"),
    InterestCategory.SOCIAL: ("Community Service", "Public Policy"),
    InterestCategory.ENGINEERING: ("Robotics", "Electronics", "Mechanical Design"),
    InterestCategory.OTHER: ("Sports",),
}


async def seed_interests(session: AsyncSession) -> int:
    """Insert missing topics in the startup transaction without changing existing links."""
    known = {name.strip().casefold() for name in await session.scalars(select(Interest.name))}
    rows = [
        {
            "id": uuid5(NAMESPACE_DNS, f"interest:{name.casefold()}"),
            "name": name,
            "category": category.value,
        }
        for category, names in INTEREST_TOPICS.items()
        for name in names
        if name.casefold() not in known
    ]
    if not rows:
        return 0
    stmt = (
        insert_for(session)(Interest).values(rows).on_conflict_do_nothing().returning(Interest.id)
    )
    return len((await session.scalars(stmt)).all())


async def seed_careers(session: AsyncSession, overwrite: bool = False) -> dict[str, Any]:
    counts: dict[str, Any] = {"created": 0, "updated": 0, "skipped": 0, "errors": []}
    existing = {row.title: row for row in await session.scalars(select(Career))}
    for data in CAREER_SEED_DATA:
        title = data["title"]
        career = existing.get(title)
        if career is None:
            stmt = insert_for(session)(Career).values(id=uuid5(NAMESPACE_DNS, title), **data)
            stmt = stmt.on_conflict_do_nothing(index_elements=["title"]).returning(Career.id)
            counts["created" if await session.scalar(stmt) else "skipped"] += 1
            continue
        changed = False
        for field, value in data.items():
            current = getattr(career, field)
            if (overwrite or current is None) and current != value:
                setattr(career, field, value)
                changed = True
        counts["updated" if changed else "skipped"] += 1
    await session.flush()
    return counts


async def seed_skills_with_report(session: AsyncSession) -> dict[str, Any]:
    """Seed canonical skills and return an exact, rollback-safe non-PII change manifest."""
    existing_by_cf = {row.name.casefold(): row for row in await session.scalars(select(Skill))}
    updated_categories: list[dict[str, str]] = []
    for name, category, _description in SKILL_SEED:
        existing = existing_by_cf.get(name.casefold())
        if existing and existing.is_verified and existing.category != category:
            updated_categories.append(
                {
                    "id": str(existing.id),
                    "name": existing.name,
                    "old_category": existing.category,
                    "new_category": category,
                }
            )
            existing.category = category

    rows = []
    known = set(existing_by_cf.keys())
    for name, category, description in SKILL_SEED:
        if name.casefold() not in known:
            rows.append({"name": name, "category": category, "description": description})
            known.add(name.casefold())
    if not rows:
        await session.flush()
        return {
            "inserted_count": 0,
            "inserted_skill_ids": [],
            "inserted_skill_names": [],
            "updated_categories": updated_categories,
            "skipped_existing_count": len(existing_by_cf),
        }
    stmt = insert_for(session)(Skill).values(rows).on_conflict_do_nothing(index_elements=["name"])
    inserted_rows = (await session.execute(stmt.returning(Skill.id, Skill.name))).all()
    await session.flush()
    return {
        "inserted_count": len(inserted_rows),
        "inserted_skill_ids": [str(r.id) for r in inserted_rows],
        "inserted_skill_names": [str(r.name) for r in inserted_rows],
        "updated_categories": updated_categories,
        "skipped_existing_count": len(existing_by_cf),
    }


async def seed_skills(session: AsyncSession) -> int:
    report = await seed_skills_with_report(session)
    return int(report["inserted_count"])
