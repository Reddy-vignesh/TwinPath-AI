from copy import deepcopy
from uuid import uuid4
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.ml.learning_roadmap import LearningRoadmapGenerator
from app.ml.recommender import RecommendationEngine
from app.ml.simulator import WhatIfSimulator
from app.schemas.simulation import CareerComparisonItem, CareerComparisonRequest, SimulationMutation
from app.services.simulation_service import SimulationService


def test_phases():
    generator = LearningRoadmapGenerator()
    assert not generator.generate([])["phases"]
    gaps = [
        {"skill": name, "gap": size, "is_required": required}
        for name, size, required in [("Optional", 3, False), ("Next", 2, True), ("First", 5, True)]
    ]
    gaps.append({"skill": "Skip", "match_status": "flagged_review"})
    result = generator.generate(gaps)
    assert [s["skill_name"] for p in result["phases"] for s in p["skills"]] == [
        "First",
        "Next",
        "Optional",
    ]
    assert result["total_weeks"] == sum(p["estimated_weeks"] for p in result["phases"])
    assert result["milestones"]


@pytest.mark.parametrize(
    "kind,params",
    [
        ("add_skill", {"name": "Docker", "proficiency_level": 7}),
        ("upgrade_skill", {"name": "Python", "proficiency_level": 9}),
        ("remove_skill", {"name": "Python"}),
        ("add_certification", {"name": "Cloud"}),
        ("change_goal", {"career_goal_primary": "Engineer"}),
        ("update_academic", {"field": "current_cgpa", "value": 8}),
        ("adjust_trait", {"trait": "openness", "value": 0.7}),
    ],
)
def test_mutation_isolation(kind, params):
    original = {"profile": {}, "skills": [{"name": "Python", "proficiency_level": 2}]}
    before = deepcopy(original)
    engine = RecommendationEngine()
    engine.build_career_index([{"title": "Engineer", "required_skills": {"Python": 6}}])
    result = WhatIfSimulator(engine).simulate(
        original, [SimulationMutation(type=kind, params=params).model_dump()]
    )
    assert result["mutations_applied"][0]["status"] == "applied"
    assert original == before


async def test_comparison(db_session, monkeypatch):
    service = SimulationService(db_session)
    monkeypatch.setattr(
        service.rec_service,
        "_load_twin_data",
        AsyncMock(return_value={"profile": {"highest_degree": "master"}}),
    )
    careers = [
        dict(
            id=str(uuid4()),
            title=name,
            category="Tech",
            required_education=degree,
            required_skills={"Python": 6},
        )
        for name, degree in [("A", "bachelor"), ("B", "phd")]
    ]
    monkeypatch.setattr(service, "_get_careers_by_ids", AsyncMock(return_value=careers))
    ids = [c["id"] for c in careers]
    with pytest.raises(ValidationError):
        CareerComparisonRequest(career_ids=[ids[0], ids[0].upper()])
    result = await service.compare_careers(uuid4(), ids)
    a, b = [CareerComparisonItem.model_validate(c) for c in result["comparisons"]]
    assert "Education exceeds requirements" in a.strengths
    assert "May need additional education" in b.weaknesses
    assert "Low automation risk" not in a.strengths
    assert "Slow growth outlook" not in a.weaknesses
    assert -1.001 <= a.similarity_score <= 1.001

    roadmap = await service.generate_learning_roadmap(uuid4(), ids[0])
    assert roadmap["career_target"] == "A"
    assert roadmap["skill_gap_summary"]["required_total"] == 1


def test_education_levels():
    from app.services.simulation_service import _degree_level

    assert _degree_level("B.Sc.") == _degree_level("Bachelor's degree") == 2
    assert _degree_level("MBA") == _degree_level("MSc") == _degree_level("Master's") == 3
    for ambiguous in (None, "PhD preferred", "Master's or PhD", "Varies"):
        assert _degree_level(ambiguous) is None
