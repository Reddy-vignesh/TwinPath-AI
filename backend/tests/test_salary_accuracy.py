import uuid
from unittest.mock import AsyncMock

import pytest

from app.ml.salary_predictor import SalaryPredictor
from app.schemas.simulation import SalaryPredictionResult


CAREER = {"id": "example", "title": "Developer", "median_salary_usd": 100000,
          "salary_range_low": 60000, "salary_range_high": 150000,
          "required_skills": {"Python": 5}, "required_education": "bachelor",
          "typical_experience_years": 0, "required_certifications": ["AWS"]}


@pytest.mark.parametrize("changes", [{"median_salary_usd": None}, {"median_salary_usd": -1},
    {"salary_range_low": 120000}, {"salary_range_high": 50000},
    {"median_salary_usd": float("nan")}, {"salary_range_low": None}])
def test_invalid_catalog_is_unavailable_with_complete_contract(changes):
    result = SalaryPredictor().predict_multiple({}, [{**CAREER, **changes}])[0]
    assert result["confidence"] == "unavailable"
    assert result["predicted_salary_mid"] == 0
    SalaryPredictionResult.model_validate(result)


def test_missing_evidence_and_bounded_factors():
    predictor = SalaryPredictor()
    result = predictor.predict({}, CAREER)
    assert result["data_quality"] == 0
    assert result["predicted_salary_mid"] == 100000
    assert result["confidence"] == "uncalibrated"
    profile = {"profile": {"highest_degree": "PhD", "current_cgpa": 10},
               "skills": [{"name": "Python", "years_experience": 20}],
               "certifications": [{"name": "aws"}]}
    result = predictor.predict(profile, CAREER, {"match_score": 100})
    assert 60000 <= result["predicted_salary_low"] <= result["predicted_salary_mid"] <= result["predicted_salary_high"] <= 150000
    assert 0 <= result["composite_score"] <= 1
    assert result["factors"]["experience"] == 1
    assert result["factors"]["certifications"] == 1
    profile["certifications"] = [{"name": "unrelated"}] * 20
    assert predictor.predict(profile, CAREER)["factors"]["certifications"] == 0
    profile["skills"].append({"name": "Unrelated", "years_experience": 0})
    assert predictor.predict(profile, CAREER)["factors"]["experience"] == 1


async def test_default_and_explicit_salary_use_same_active_catalog(db_session, monkeypatch):
    from app.models.career import Career
    from app.services.simulation_service import SimulationService
    from app.core.exceptions import NotFoundException
    career = Career(**{k: v for k, v in CAREER.items() if k != "id"}, category="tech")
    db_session.add(career)
    await db_session.commit()
    service = SimulationService(db_session)
    monkeypatch.setattr(service.rec_service, "_load_twin_data", AsyncMock(return_value={}))
    assert (await service.predict_salary(uuid.uuid4()))["predictions"] == []
    assert (await service.predict_salary(uuid.uuid4(), [str(career.id)]))["predictions"]
    profile = {"profile": {"highest_degree": "bachelor"}}
    monkeypatch.setattr(service.rec_service, "_load_twin_data", AsyncMock(return_value=profile))
    default = await service.predict_salary(uuid.uuid4())
    explicit = await service.predict_salary(uuid.uuid4(), [str(career.id)])
    assert default == explicit
    assert "USD" not in default["summary"] and "$" not in default["summary"]
    assert default["predictions"][0]["career_id"] == str(career.id)
    SalaryPredictionResult.model_validate(default["predictions"][0])
    for ids in [[str(career.id), str(uuid.uuid4())], [career.title]]:
        with pytest.raises(NotFoundException):
            await service.predict_salary(uuid.uuid4(), ids)
    career.is_active = False
    await db_session.commit()
    with pytest.raises(NotFoundException):
        await service.predict_salary(uuid.uuid4(), [str(career.id)])
    assert (await service.predict_salary(uuid.uuid4()))["predictions"] == []


def test_empty_twin_is_neutral_across_catalog():
    from app.ml.seed_data import CAREER_SEED_DATA
    from app.ml.skill_gap import SkillGapAnalyzer

    analyzer = SkillGapAnalyzer()
    predictor = SalaryPredictor()
    for career in CAREER_SEED_DATA:
        gap = analyzer.analyze([], career)
        empty = predictor.predict({"skills": [], "certifications": []}, career, gap)
        assert empty == predictor.predict({}, career), career["title"]


def test_partial_skill_evidence_is_retained():
    from app.ml.skill_gap import SkillGapAnalyzer

    skills = [{"name": "Python", "proficiency_level": 2}]
    gap = SkillGapAnalyzer().analyze(skills, CAREER)
    result = SalaryPredictor().predict({"skills": skills, "certifications": []}, CAREER, gap)
    assert result["factors"] == {"skill_match": gap["match_score"]}


def test_indian_reference_coverage_and_units():
    from app.ml.seed_data import CAREER_SEED_DATA

    predictions = SalaryPredictor().predict_multiple({}, CAREER_SEED_DATA)
    refs = {p["career_title"]: SalaryPredictionResult.model_validate(p).india_reference
            for p in predictions}
    assert sum(value is not None for value in refs.values()) == 11
    assert refs["Software Engineer"].monthly_median_inr == 48000
    assert refs["Machine Learning Engineer"].proxy
    assert refs["Data Scientist"] is None
    assert refs["Startup Founder / Entrepreneur"] is None
    assert all(r.monthly_p25_inr <= r.monthly_median_inr <= r.monthly_p75_inr
               and r.sample_size >= 100 for r in refs.values() if r)
    assert all(p["currency"] == "USD" for p in predictions)
