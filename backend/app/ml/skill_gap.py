"""
Decision Twin AI — Skill Gap Analyzer.

Compares a student's skill profile against career requirements
to identify gaps, strengths, and learning priorities.
"""

from __future__ import annotations

from typing import Any

import structlog

from app.ml.taxonomy_registry import get_taxonomy_registry

logger = structlog.get_logger(__name__)


class SkillGapAnalyzer:
    """
    Analyzes the gap between a student's current skills and
    the skills required/preferred for a target career.
    """

    def analyze(
        self,
        user_skills: list[dict[str, Any]],
        career: dict[str, Any],
    ) -> dict[str, Any]:
        """Compute skill gap analysis via the shared canonical TaxonomyRegistry."""
        registry = get_taxonomy_registry()
        career_title = str(career.get("title") or "")
        user_skill_map: dict[str, int] = {}
        user_cat_map: dict[str, str] = {}
        for skill in user_skills:
            raw_name = skill.get("name", "").strip()
            if not raw_name:
                continue
            canon_cf = registry.canonical_name(raw_name).casefold()
            prof = skill.get("proficiency_level", 0)
            user_skill_map[canon_cf] = max(user_skill_map.get(canon_cf, 0), min(10, max(0, prof)))
            if skill.get("category") and canon_cf not in user_cat_map:
                user_cat_map[canon_cf] = str(skill["category"])

        required = career.get("required_skills") or {}
        preferred = career.get("preferred_skills") or {}

        strengths: list[dict[str, Any]] = []
        gaps: list[dict[str, Any]] = []

        for skill_name, required_level in required.items():
            user_level, cat, match_status, missing_parts = registry.effective_user_level(
                skill_name, career_title, user_skill_map
            )
            canon_name = registry.resolve_career_requirement(career_title, skill_name)["canonical"]
            cat = registry.resolve_category(
                canon_name, user_cat_map.get(registry.canonical_name(skill_name).casefold(), cat)
            )
            required_int = int(required_level) if isinstance(required_level, (int, float)) else 5

            entry: dict[str, Any] = {
                "skill": skill_name,
                "canonical_skill": canon_name,
                "category": cat,
                "required_level": required_int,
                "current_level": user_level,
                "gap": max(0, required_int - user_level),
                "is_required": True,
                "match_status": match_status,
            }
            if missing_parts:
                entry["missing_components"] = missing_parts

            if user_level >= required_int:
                strengths.append(entry)
            else:
                gaps.append(entry)

        preferred_gaps: list[dict[str, Any]] = []
        preferred_strengths: list[dict[str, Any]] = []

        seen_req = {
            registry.resolve_career_requirement(career_title, s)["canonical"].casefold()
            for s in required
        }
        for skill_name, pref_level in preferred.items():
            req_info = registry.resolve_career_requirement(career_title, skill_name)
            if req_info["canonical"].casefold() in seen_req:
                continue

            user_level, cat, match_status, missing_parts = registry.effective_user_level(
                skill_name, career_title, user_skill_map
            )
            cat = registry.resolve_category(
                req_info["canonical"],
                user_cat_map.get(registry.canonical_name(skill_name).casefold(), cat),
            )
            pref_int = int(pref_level) if isinstance(pref_level, (int, float)) else 3

            entry = {
                "skill": skill_name,
                "canonical_skill": req_info["canonical"],
                "category": cat,
                "preferred_level": pref_int,
                "current_level": user_level,
                "gap": max(0, pref_int - user_level),
                "is_required": False,
                "match_status": match_status,
            }
            if missing_parts:
                entry["missing_components"] = missing_parts

            if user_level >= pref_int:
                preferred_strengths.append(entry)
            else:
                preferred_gaps.append(entry)

        total_required = len(required)
        met_required = len(strengths)
        total_preferred = len(preferred_strengths) + len(preferred_gaps)
        met_preferred = len(preferred_strengths)

        def coverage(entries: list[dict[str, Any]], field: str) -> float:
            return float(
                sum(min(e["current_level"] / max(e[field], 1), 1) for e in entries) / len(entries)
            )

        required_entries = strengths + gaps
        preferred_entries = preferred_strengths + preferred_gaps
        weight = (0.7 if required_entries else 0) + (0.3 if preferred_entries else 0)
        match_score = (
            (
                (0.7 * coverage(required_entries, "required_level") if required_entries else 0)
                + (0.3 * coverage(preferred_entries, "preferred_level") if preferred_entries else 0)
            )
            / weight
            if weight
            else 0.0
        )

        priority_learning = sorted(
            gaps + preferred_gaps,
            key=lambda x: (not x.get("is_required", False), -x["gap"]),
        )[:10]

        all_canon_targets = seen_req | {
            registry.resolve_career_requirement(career_title, s)["canonical"].casefold()
            for s in preferred
        }
        bonus_skills = [
            {"skill": name, "proficiency": level}
            for name, level in user_skill_map.items()
            if name not in all_canon_targets
        ]

        return {
            "match_score": round(match_score, 4),
            "required_met": met_required,
            "required_total": total_required,
            "preferred_met": met_preferred,
            "preferred_total": total_preferred,
            "strengths": strengths + preferred_strengths,
            "gaps": gaps + preferred_gaps,
            "priority_learning": priority_learning,
            "bonus_skills": bonus_skills[:10],
        }
