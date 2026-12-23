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
        user_cat_map: dict[str, set[str]] = {}
        for skill in user_skills:
            raw_name = skill.get("name", "").strip()
            if not raw_name:
                continue
            canon_cf = registry.canonical_name(raw_name).casefold()
            prof = skill.get("proficiency_level", 0)
            user_skill_map[canon_cf] = max(user_skill_map.get(canon_cf, 0), min(10, max(0, prof)))
            if skill.get("category"):
                user_cat_map.setdefault(canon_cf, set()).add(
                    registry.resolve_category(raw_name, skill["category"])
                )

        required = career.get("required_skills") or {}
        preferred = career.get("preferred_skills") or {}

        strengths: list[dict[str, Any]] = []
        gaps: list[dict[str, Any]] = []
        flagged_requirements: list[dict[str, Any]] = []

        def _build_entry(
            skill_name: str,
            level_value: Any,
            is_required: bool,
            req_info: dict[str, Any],
        ) -> dict[str, Any]:
            user_level, cat, match_status, meta_list = registry.effective_user_level(
                skill_name, career_title, user_skill_map
            )
            canon_name = req_info["canonical"]
            labels = user_cat_map.get(registry.canonical_name(skill_name).casefold())
            cat = registry.resolve_category(
                canon_name, registry.consensus_category(labels) if labels else cat
            )
            target_int = (
                int(level_value)
                if isinstance(level_value, (int, float))
                else (5 if is_required else 3)
            )
            entry: dict[str, Any] = {
                "skill": skill_name,
                "canonical_skill": canon_name,
                "category": cat,
                ("required_level" if is_required else "preferred_level"): target_int,
                "current_level": user_level,
                "gap": max(0, target_int - user_level),
                "is_required": is_required,
                "match_status": match_status,
            }
            if match_status == "flagged_review":
                entry["excluded_from_scoring"] = True
                entry["entity_type"] = req_info.get("entity_type", "unknown")
                recorded_flagged = user_skill_map.get(
                    canon_name.casefold(),
                    user_skill_map.get(skill_name.strip().casefold()),
                )
                if recorded_flagged is not None:
                    entry["user_recorded_level"] = recorded_flagged
                entry["reason"] = req_info.get(
                    "reason",
                    "Flagged ambiguous/non-skill requirement excluded from numeric scoring.",
                )
            elif match_status == "partial_composite_unconfirmed":
                entry["requires_confirmation"] = True
                entry["missing_components"] = meta_list or []
                entry["confirmed_components"] = [
                    c for c in req_info.get("components", []) if c not in (meta_list or [])
                ]
                recorded_comp = user_skill_map.get(canon_name.casefold())
                if recorded_comp:
                    entry["confirmation_sources"] = [canon_name]
                    entry["recorded_composite_level"] = recorded_comp
            elif match_status == "composite_confirmation_required":
                entry["requires_confirmation"] = True
                if req_info.get("status") == "composite":
                    entry["missing_components"] = meta_list or []
                    entry["confirmation_sources"] = [canon_name]
                    recorded_comp = user_skill_map.get(canon_name.casefold())
                    if recorded_comp:
                        entry["recorded_composite_level"] = recorded_comp
                else:
                    entry["confirmation_sources"] = meta_list or []
                    recorded_levels = {
                        src: user_skill_map.get(src.casefold(), 0)
                        for src in (meta_list or [])
                        if user_skill_map.get(src.casefold(), 0) > 0
                    }
                    if recorded_levels:
                        entry["recorded_composite_levels"] = recorded_levels
            elif meta_list:
                entry["missing_components"] = meta_list
            return entry

        for skill_name, required_level in required.items():
            req_info = registry.resolve_career_requirement(career_title, skill_name)
            entry = _build_entry(skill_name, required_level, True, req_info)
            if entry["match_status"] == "flagged_review":
                flagged_requirements.append(entry)
                continue
            if entry["current_level"] >= entry["required_level"]:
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

            entry = _build_entry(skill_name, pref_level, False, req_info)
            if entry["match_status"] == "flagged_review":
                flagged_requirements.append(entry)
                continue
            if entry["current_level"] >= entry["preferred_level"]:
                preferred_strengths.append(entry)
            else:
                preferred_gaps.append(entry)

        total_required = len(strengths) + len(gaps)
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
        covered_components = {
            comp.casefold()
            for target_cf in all_canon_targets
            for comp in registry.composite_components(target_cf)
        }
        # Suppress composites in bonus_skills when any component is held or already a career target
        redundant_user_composites = {
            name_cf
            for name_cf in user_skill_map
            if (comps := registry.composite_components(name_cf))
            and any(
                c.casefold() in user_skill_map or c.casefold() in all_canon_targets for c in comps
            )
        }
        suppressed_bonus = all_canon_targets | covered_components | redundant_user_composites
        bonus_skills = [
            {"skill": name, "proficiency": level}
            for name, level in user_skill_map.items()
            if name not in suppressed_bonus
        ]

        scoring_notes: list[str] = []
        if flagged_requirements:
            names = ", ".join(item["skill"] for item in flagged_requirements)
            scoring_notes.append(
                f"Excluded flagged/ambiguous requirement(s) from numeric scoring: {names}."
            )
        confirm_items = [
            item["skill"] for item in gaps + preferred_gaps if item.get("requires_confirmation")
        ]
        if confirm_items:
            scoring_notes.append(
                "Composite skill confirmation required before granting proficiency credit for: "
                + ", ".join(confirm_items)
                + "."
            )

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
            "flagged_requirements": flagged_requirements,
            "scoring_notes": scoring_notes,
        }
