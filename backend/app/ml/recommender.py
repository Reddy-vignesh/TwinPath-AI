"""
Decision Twin AI — Recommendation Engine.

Orchestrates the full recommendation pipeline:
1. Extract profile data → 2. Build 216D vector →
3. FAISS similarity search → 4. Skill gap analysis →
5. Explainable ranking → 6. Response assembly

This is the core intelligence of the Digital Career Twin.
"""

from __future__ import annotations

import uuid
from typing import Any

import numpy as np
import structlog

from app.ml.explainer import RecommendationExplainer
from app.ml.feature_engineering import FeatureEngineer
from app.ml.skill_gap import SkillGapAnalyzer
from app.ml.taxonomy_registry import get_taxonomy_registry
from app.ml.vector_store import CareerVectorStore

logger = structlog.get_logger(__name__)


class RecommendationEngine:
    """
    End-to-end career recommendation pipeline.

    Takes raw profile data, produces ranked, explainable
    career recommendations with skill gap analysis.
    """

    def __init__(
        self,
        vector_store: CareerVectorStore | None = None,
    ) -> None:
        self.feature_engineer = FeatureEngineer()
        self.vector_store = vector_store or CareerVectorStore()
        self.skill_gap_analyzer = SkillGapAnalyzer()
        self.explainer = RecommendationExplainer()

    def recommend(
        self,
        profile_data: dict[str, Any],
        top_k: int = 10,
        include_skill_gap: bool = True,
        include_explanation: bool = True,
    ) -> dict[str, Any]:
        """
        Generate career recommendations for a student.

        Args:
            profile_data: Complete Digital Twin data dict
            top_k: Number of recommendations to return
            include_skill_gap: Include skill gap analysis per career
            include_explanation: Include explainability breakdown

        Returns:
            Dict with recommendations, vector metadata, and diagnostics.
        """
        # Step 1: Build feature vector
        student_vector = self.feature_engineer.build_match_vector(profile_data)

        logger.info(
            "Feature vector built",
            vector_norm=float(np.linalg.norm(student_vector)),
            non_zero_dims=int(np.count_nonzero(student_vector)),
            total_dims=len(student_vector),
        )

        # Step 2: FAISS similarity search
        if not student_vector.any():
            raw_results: list[dict[str, Any]] = []
        elif not self.vector_store.is_loaded:
            logger.warning("Vector store not loaded, using empty results")
            raw_results = []
        else:
            raw_results = self.vector_store.search(student_vector, top_k=self.vector_store.size)

        # Step 3: Enrich each result
        recommendations = []
        user_skills = self._extract_skill_dicts(profile_data)

        for result in raw_results:
            career_meta = result.get("metadata", {})
            rec: dict[str, Any] = {
                "rank": result["rank"],
                "career_id": result["career_id"],
                "similarity_score": round(result["similarity_score"], 4),
                "career": {
                    "title": career_meta.get("title", "Unknown"),
                    "category": career_meta.get("category", ""),
                    "description": career_meta.get("short_description", ""),
                    "median_salary_usd": career_meta.get("median_salary_usd"),
                    "market_demand": career_meta.get("market_demand"),
                    "growth_rate_percent": career_meta.get("growth_rate_percent"),
                },
            }

            gap = self.skill_gap_analyzer.analyze(user_skills, career_meta)
            rec["ranking_score"] = round(
                0.7 * gap["match_score"] + 0.3 * max(0, result["similarity_score"]), 4
            )
            # Step 3a: Skill gap analysis
            if include_skill_gap:
                rec["skill_gap"] = gap

            # Step 3b: Explainability
            if include_explanation:
                career_vector = career_meta.get("_vector")
                if career_vector is not None:
                    explanation = self.explainer.explain(
                        student_vector=student_vector,
                        career_vector=np.array(career_vector, dtype=np.float32),
                        career_metadata=career_meta,
                        skill_gap=rec.get("skill_gap"),
                    )
                    rec["explanation"] = explanation

            recommendations.append(rec)

        recommendations.sort(key=lambda r: (-r["ranking_score"], r["career_id"]))
        recommendations = recommendations[:top_k]
        for rank, rec in enumerate(recommendations, 1):
            rec["rank"] = rank

        # Step 4: Diagnostics
        diagnostics = {
            "vector_stats": {
                "norm": round(float(np.linalg.norm(student_vector)), 4),
                "non_zero_features": int(np.count_nonzero(student_vector)),
                "total_features": len(student_vector),
                "sparsity": round(1 - np.count_nonzero(student_vector) / len(student_vector), 4),
            },
            "index_size": self.vector_store.size,
            "results_returned": len(recommendations),
        }

        return {
            "recommendations": recommendations,
            "diagnostics": diagnostics,
        }

    def _extract_skill_dicts(self, profile_data: dict[str, Any]) -> list[dict[str, Any]]:
        """Extract flat skill dicts from profile data for gap analysis."""
        skills = profile_data.get("skills", [])
        flat = []
        for s in skills:
            skill_info = s.get("skill", s)
            flat.append(
                {
                    "name": skill_info.get("name", s.get("name", "")),
                    "proficiency_level": s.get("proficiency_level", 0),
                    "category": skill_info.get("category", s.get("category", "")),
                }
            )
        return flat

    def build_career_index(self, careers: list[dict[str, Any]]) -> int:
        """
        Build the FAISS index from a list of career dicts.

        Each career is converted into a synthetic 216D vector
        based on its required skills, education, and category.

        Returns the number of careers indexed.
        """
        if not careers:
            logger.warning("No careers to index")
            from app.core.constants import TOTAL_FEATURE_DIM

            self.vector_store.build_index(
                np.empty((0, TOTAL_FEATURE_DIM), dtype=np.float32), [], []
            )
            return 0

        vectors = []
        career_ids = []
        career_metadata = []

        for idx, career in enumerate(careers):
            vector = self._career_to_vector(career)
            vectors.append(vector)
            cid = str(
                career.get("id")
                or uuid.uuid5(uuid.NAMESPACE_DNS, career.get("title", f"career_{idx}"))
            )
            career_ids.append(cid)

            # Store metadata + vector for explainability
            meta = {**career, "id": cid}
            meta["_vector"] = vector.tolist()
            career_metadata.append(meta)

        vectors_np = np.array(vectors, dtype=np.float32)
        self.vector_store.build_index(vectors_np, career_ids, career_metadata)

        logger.info("Career index built", n_careers=len(careers))
        return len(careers)

    def _career_to_vector(self, career: dict[str, Any]) -> np.ndarray:
        """
        Convert a career definition into a 216D vector.

        Uses the career's required skills, education, category,
        and work environment to build a representative vector.
        """
        registry = get_taxonomy_registry()
        skills = {**(career.get("preferred_skills") or {}), **(career.get("required_skills") or {})}
        title = str(career.get("title") or "")
        expanded: dict[str, tuple[str, int]] = {}
        for name, level in skills.items():
            req = registry.resolve_career_requirement(title, str(name))
            lvl = int(level) if isinstance(level, (int, float)) else 5
            if req.get("status") == "composite" and req.get("components"):
                for comp in req["components"]:
                    cf = comp.casefold()
                    prev = expanded.get(cf, (registry.resolve_category(comp), 0))[1]
                    expanded[cf] = (registry.resolve_category(comp), max(prev, lvl))
            elif req.get("status") == "flagged_ambiguous_or_non_skill":
                continue
            else:
                canon = req["canonical"]
                cf = canon.casefold()
                cat = req.get("category") or registry.resolve_category(canon)
                prev = expanded.get(cf, (cat, 0))[1]
                expanded[cf] = (cat, max(prev, lvl))
        return self.feature_engineer.build_match_vector(
            {
                "profile": {
                    "highest_degree": career.get("required_education"),
                    "career_goal_primary": career.get("title"),
                    "preferred_industry": career.get("category"),
                    "preferred_work_style": career.get("work_environment"),
                },
                "skills": [
                    {"name": cname, "category": cat, "proficiency_level": lvl}
                    for cname, (cat, lvl) in expanded.items()
                ],
            }
        )
