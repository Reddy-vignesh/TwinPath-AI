"""
Decision Twin AI — Simulation Schemas.

Pydantic schemas for What-If simulations and salary predictions.
"""

from __future__ import annotations

import math
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

# ── What-If Simulation ───────────────────────────────────────────


class SimulationMutation(BaseModel):
    """A single mutation to apply in a what-if simulation."""

    type: str = Field(
        description=(
            "Mutation type: add_skill, upgrade_skill, remove_skill, "
            "add_certification, change_goal, update_academic, adjust_trait"
        )
    )
    params: dict[str, Any] = Field(
        default_factory=dict,
        description="Mutation-specific parameters",
    )

    @model_validator(mode="after")
    def validate_mutation(self) -> SimulationMutation:
        p = self.params
        allowed = {
            "add_skill",
            "upgrade_skill",
            "remove_skill",
            "add_certification",
            "change_goal",
            "update_academic",
            "adjust_trait",
        }
        if self.type not in allowed:
            raise ValueError("Unknown simulation operation")
        if self.type in {"add_skill", "upgrade_skill", "remove_skill", "add_certification"} and (
            not isinstance(p.get("name"), str) or not p["name"].strip()
        ):
            raise ValueError("A name is required")
        if self.type in {"add_skill", "upgrade_skill"}:
            level = p.get("proficiency_level", 5)
            if isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= 10:
                raise ValueError("Proficiency must be an integer from 1 to 10")
            years = p.get("years_experience", 0)
            if not isinstance(years, (int, float)) or not math.isfinite(years) or years < 0:
                raise ValueError("Experience must be a nonnegative finite number")
        if self.type == "adjust_trait":
            if p.get("trait") not in {
                "openness",
                "conscientiousness",
                "extraversion",
                "agreeableness",
                "neuroticism",
                "risk_tolerance",
                "creativity_score",
                "leadership_score",
                "analytical_score",
                "communication_score",
            }:
                raise ValueError("Unknown psychometric trait")
            value = p.get("value")
            if (
                not isinstance(value, (int, float))
                or not math.isfinite(value)
                or not 0 <= value <= 1
            ):
                raise ValueError("Trait value must be between 0 and 1")
        if self.type == "update_academic":
            field = p.get("field")
            if field not in {
                "current_cgpa",
                "highest_degree",
                "current_major",
                "graduation_year",
                "current_university",
            }:
                raise ValueError("Unknown academic field")
            value = p.get("value")
            if field in {"current_cgpa", "graduation_year"}:
                low, high = (0, 10) if field == "current_cgpa" else (1900, 2200)
                if (
                    not isinstance(value, (int, float))
                    or not math.isfinite(value)
                    or not low <= value <= high
                ):
                    raise ValueError("Invalid academic value")
            elif not isinstance(value, str):
                raise ValueError("Academic text must be a string")
        return self


class SimulationRequest(BaseModel):
    """Request to run a what-if career simulation."""

    mutations: list[SimulationMutation] = Field(
        min_length=1,
        max_length=20,
        description="List of hypothetical changes to simulate",
    )
    top_k: int = Field(default=10, ge=1, le=50)


class SimulationImpactSummary(BaseModel):
    """Summary of simulation impact."""

    careers_gained: int = 0
    careers_lost: int = 0
    careers_improved: int = 0
    careers_declined: int = 0


class SimulationResponse(BaseModel):
    """Full simulation response."""

    mutations_applied: list[dict[str, Any]]
    baseline: dict[str, Any]
    simulated: dict[str, Any]
    impact: dict[str, Any]
    vector_diff: dict[str, Any]


# ── Salary Prediction ────────────────────────────────────────────


class SalaryPredictionRequest(BaseModel):
    """Request salary prediction for specific careers."""

    career_ids: list[str] = Field(
        default_factory=list,
        max_length=20,
        description="Career IDs to predict salary for. Empty = use top recommendations.",
    )
    top_k: int = Field(default=5, ge=1, le=20)


class IndiaEarningsReference(BaseModel):
    nco: str
    occupation: str
    proxy: bool
    sample_size: int
    monthly_p25_inr: int
    monthly_median_inr: int
    monthly_p75_inr: int


class SalaryPredictionResult(BaseModel):
    """Salary prediction for a single career."""

    career_title: str
    career_id: str
    predicted_salary_low: int
    predicted_salary_mid: int
    india_reference: IndiaEarningsReference | None = None
    predicted_salary_high: int
    currency: str
    period: str
    method: str
    factor_weights: dict[str, float]
    career_range: dict[str, int]
    composite_score: float
    confidence: str
    factors: dict[str, float]
    explanation: str
    data_quality: float


class SalaryComparisonResponse(BaseModel):
    """Multiple salary predictions for comparison."""

    predictions: list[SalaryPredictionResult]
    highest_potential: str
    summary: str


# ── Career Comparison ─────────────────────────────────────────────


class CareerComparisonRequest(BaseModel):
    """Request to compare multiple careers side-by-side."""

    career_ids: list[str] = Field(
        min_length=2,
        max_length=5,
        description="Career IDs to compare (2-5)",
    )

    @model_validator(mode="after")
    def distinct_careers(self) -> CareerComparisonRequest:
        if len({UUID(value) for value in self.career_ids}) != len(self.career_ids):
            raise ValueError("Choose distinct careers")
        return self


class CareerComparisonItem(BaseModel):
    """Single career in a comparison."""

    career_id: str
    title: str
    category: str
    market_data: dict[str, Any]
    similarity_score: float
    skill_gap: dict[str, Any]
    salary_prediction: dict[str, Any]
    strengths: list[str]
    weaknesses: list[str]
