"""
Decision Twin AI — Salary Predictor.

Produces illustrative annual bands from legacy USD catalog values and available
profile evidence. The rules have no regional adjustment or market calibration.
"""

from __future__ import annotations

from typing import Any, ClassVar

import structlog

from app.ml.india_reference import india_reference
from app.ml.taxonomy_registry import get_taxonomy_registry

logger = structlog.get_logger(__name__)


class SalaryPredictor:
    """
    Predicts expected salary range for a student-career pairing.

    Uses a multi-factor scoring model with transparent weights
    so every prediction is fully explainable.
    """

    # Factor weights (sum to 1.0)
    WEIGHTS: ClassVar = {
        "skill_match": 0.30,
        "education": 0.20,
        "experience": 0.20,
        "certifications": 0.10,
        "gpa": 0.10,
        "market_adjustment": 0.10,
    }

    DEGREE_MULTIPLIERS: ClassVar = {
        "high school": 0.70,
        "diploma": 0.75,
        "associate": 0.80,
        "bachelor": 1.00,
        "bachelors": 1.00,
        "b.tech": 1.00,
        "b.sc": 0.95,
        "b.e": 1.00,
        "master": 1.15,
        "masters": 1.15,
        "m.tech": 1.15,
        "m.sc": 1.10,
        "mba": 1.20,
        "mca": 1.05,
        "phd": 1.30,
        "doctorate": 1.30,
    }

    DEMAND_MULTIPLIERS: ClassVar = {
        "high": 1.10,
        "medium": 1.00,
        "low": 0.90,
    }

    def predict(
        self,
        profile_data: dict[str, Any],
        career: dict[str, Any],
        skill_gap: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Predict salary for a student-career pairing.

        Returns predicted range, confidence, and factor breakdown.
        """
        median = self._number(career.get("median_salary_usd"))
        low = self._number(career.get("salary_range_low"))
        high = self._number(career.get("salary_range_high"))
        valid_range = (
            median is not None
            and median > 0
            and low is not None
            and high is not None
            and 0 < low <= median <= high
        )
        result = {
            "predicted_salary_low": 0,
            "predicted_salary_mid": 0,
            "predicted_salary_high": 0,
            "career_range": {},
            "india_reference": india_reference(str(career.get("title") or "")),
            "composite_score": 0.0,
            "confidence": "unavailable",
            "factors": {},
            "factor_weights": {},
            "data_quality": 0.0,
            "currency": "USD",
            "period": "year",
            "method": "rules_based_uncalibrated",
            "explanation": (
                "Salary estimate unavailable: valid catalog median and range are " "required."
            ),
        }
        if not valid_range or median is None or low is None or high is None:
            return result

        profile = profile_data.get("profile") or {}
        factors = {}
        if skill_gap and (career.get("required_skills") or career.get("preferred_skills")):
            value = self._number(skill_gap.get("match_score"))
            # Gap analysis includes missing requirements with level zero. Only
            # confirmed levels constitute profile evidence for this career.
            entries = [*skill_gap.get("strengths", []), *skill_gap.get("gaps", [])]
            has_evidence = (
                any(entry.get("current_level", 0) > 0 for entry in entries)
                if entries
                else bool(profile_data.get("skills")) and "gaps" not in skill_gap
            )
            if value is not None and has_evidence:
                factors["skill_match"] = min(value, 1.0)
        degree = self._degree_score(str(profile.get("highest_degree") or "").lower())
        required_degree = self._degree_score(str(career.get("required_education") or "").lower())
        if degree is not None and required_degree is not None:
            factors["education"] = min(degree / required_degree, 1.0)
        registry = get_taxonomy_registry()
        career_title = str(career.get("title") or "")
        user_skill_names_cf = {
            registry.canonical_name(
                str(s.get("name") or (s.get("skill") or {}).get("name", ""))
            ).casefold()
            for s in profile_data.get("skills", [])
        }
        relevant: set[str] = set()
        for req_name in career.get("required_skills") or {}:
            rule = registry.resolve_career_requirement(career_title, str(req_name))
            if rule.get("status") == "flagged_ambiguous_or_non_skill":
                continue
            if rule.get("status") == "composite" and rule.get("components"):
                comps_cf = [c.casefold() for c in rule["components"]]
                if all(c in user_skill_names_cf for c in comps_cf):
                    relevant.update(comps_cf)
            else:
                relevant.add(rule["canonical"].casefold())
        experiences = [
            self._number(s.get("years_experience"))
            for s in profile_data.get("skills", [])
            if registry.canonical_name(
                str(s.get("name") or (s.get("skill") or {}).get("name", ""))
            ).casefold()
            in relevant
        ]
        known_experience = [x for x in experiences if x is not None]
        required_years = self._number(career.get("typical_experience_years"))
        if known_experience and required_years is not None:
            factors["experience"] = (
                1.0 if required_years == 0 else min(max(known_experience) / required_years, 1.0)
            )
        required_certs = {
            str(c).strip().casefold() for c in career.get("required_certifications") or []
        }
        if required_certs and profile_data.get("certifications"):
            held = {
                str(c.get("name", "")).strip().casefold()
                for c in profile_data.get("certifications", [])
            }
            held.discard("")
            if held:
                factors["certifications"] = len(held & required_certs) / len(required_certs)
        gpa = self._number(profile.get("current_cgpa"))
        if gpa is not None and gpa <= 10:
            factors["gpa"] = gpa / 10.0
        # Missing evidence is neutral, not fabricated academic/experience evidence.
        # Demand is already represented by catalog salaries; don't apply it twice.
        weights = {k: v for k, v in self.WEIGHTS.items() if k != "market_adjustment"}
        total = sum(weights.values())
        composite = sum(factors.get(k, 0.5) * w for k, w in weights.items()) / total
        mid = int(
            median + (composite - 0.5) * 2 * (high - median)
            if composite >= 0.5
            else low + composite * 2 * (median - low)
        )
        quality = sum(weights[k] for k in factors) / total
        margin = 0.10 if quality > 0.7 else 0.15 if quality > 0.4 else 0.20
        result.update(
            {
                "predicted_salary_low": max(int(low), int(mid * (1 - margin))),
                "predicted_salary_mid": mid,
                "predicted_salary_high": min(int(high), int(mid * (1 + margin))),
                "career_range": {"low": int(low), "median": int(median), "high": int(high)},
                "composite_score": round(composite, 4),
                "confidence": "uncalibrated",
                "factors": {k: round(v, 4) for k, v in factors.items()},
                "factor_weights": {k: round(v / total, 4) for k, v in weights.items()},
                "data_quality": round(quality, 4),
                "explanation": (
                    "Illustrative annual USD estimate from catalog salaries and profile evidence. "
                    "Missing factors use a neutral score. The range is a heuristic band, "
                    "not a statistical confidence interval. No live market, location "
                    "adjustment, or validated earnings forecast is used."
                ),
            }
        )
        return result

    @staticmethod
    def _number(value: Any) -> float | None:
        import math

        if isinstance(value, bool):
            return None
        try:
            value = float(value)
            return value if math.isfinite(value) and value >= 0 else None
        except (TypeError, ValueError):
            return None

    def predict_multiple(
        self,
        profile_data: dict[str, Any],
        careers: list[dict[str, Any]],
        skill_gaps: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        """Predict salary for multiple careers at once."""
        results = []
        for i, career in enumerate(careers):
            gap = skill_gaps[i] if skill_gaps and i < len(skill_gaps) else None
            prediction = self.predict(profile_data, career, gap)
            prediction["career_title"] = career.get("title", "Unknown")
            prediction["career_id"] = str(career.get("id", ""))
            results.append(prediction)

        return sorted(results, key=lambda x: x["predicted_salary_mid"], reverse=True)

    def _degree_score(self, degree_str: str) -> float | None:
        matches = [mult for key, mult in self.DEGREE_MULTIPLIERS.items() if key in degree_str]
        return max(matches) if matches else None
