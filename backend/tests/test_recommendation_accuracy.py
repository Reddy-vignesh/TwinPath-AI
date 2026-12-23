import numpy as np

from app.ml.feature_engineering import stable_hash
from app.ml.recommender import RecommendationEngine
from app.ml.skill_gap import SkillGapAnalyzer
from app.ml.simulator import WhatIfSimulator


def test_partial_skill_progress_and_no_evidence():
    analyzer = SkillGapAnalyzer()
    career = {"required_skills": {"Python": 7}}
    scores = [analyzer.analyze([{"name": " python ", "proficiency_level": n}], career)["match_score"]
              for n in [0, 1, 6, 7]]
    assert scores[0] == 0 and scores[-1] == 1
    assert scores == sorted(set(scores))
    assert analyzer.analyze([], {})["match_score"] == 0


def test_index_ids_rankings_and_empty_rebuild():
    engine = RecommendationEngine()
    engine.build_career_index([
        {"title": "Python Developer", "required_skills": {"Python": 8}},
        {"title": "Designer", "required_skills": {"Design": 8}},
    ])
    result = engine.recommend({"skills": [{"name": "Python", "category": "other", "proficiency_level": 8}]})
    assert result["recommendations"][0]["career"]["title"] == "Python Developer"
    assert np.isfinite(result["recommendations"][0]["ranking_score"])
    engine.build_career_index([])
    assert engine.recommend({})["recommendations"] == []


def test_impact_categories_and_partial_gap():
    simulator = WhatIfSimulator(RecommendationEngine())
    def result(rank, score, match):
        return {"recommendations": [{"career_id": "x", "career": {"title": "X"},
                "rank": rank, "similarity_score": score,
                "skill_gap": {"match_score": match, "gaps": [{"skill": "Python"}]}}]}
    impact = simulator._compute_impact(result(1, .2, .1), result(2, .4, .5))
    assert impact["summary"]["careers_improved"] == 0
    assert impact["summary"]["careers_declined"] == 1
    assert impact["summary"]["skill_gaps_closed"] == 0


def test_nested_simulated_skill():
    simulator = WhatIfSimulator(RecommendationEngine())
    profile = {"skills": [{"skill": {"name": "Python"}, "proficiency_level": 1}]}
    simulator._mut_upgrade_skill(profile, {"name": "Python", "proficiency_level": 8})
    assert len(profile["skills"]) == 1
    assert profile["skills"][0]["proficiency_level"] == 8
    simulator._mut_remove_skill(profile, {"name": "Python"})
    assert profile["skills"] == []


def test_stable_hash():
    import hashlib
    assert stable_hash("Python") == int.from_bytes(hashlib.sha256(b"Python").digest()[:8], "big")


async def test_index_reuses_unchanged_catalog_and_removes_inactive(db_session, monkeypatch):
    from app.models.career import Career
    from app.services import recommendation_service as service

    career = Career(title="Test", category="test", required_skills={"Python": 5})
    db_session.add(career)
    await db_session.commit()
    calls = []
    original = service._global_engine.build_career_index
    def track(rows):
        calls.append(len(rows))
        return original(rows)
    monkeypatch.setattr(service._global_engine, "build_career_index", track)
    await service.ensure_index_built(db_session)
    await service.ensure_index_built(db_session)
    assert calls == [1]
    with monkeypatch.context() as patch:
        from app.ml.taxonomy_registry import get_taxonomy_registry
        patch.setattr(get_taxonomy_registry(), "version_hash", "changed")
        await service.ensure_index_built(db_session)
        await service.ensure_index_built(db_session)
        assert calls == [1, 1]
    career.is_active = False
    await db_session.commit()
    await service.ensure_index_built(db_session)
    assert calls == [1, 1, 0]
    assert service._global_engine.recommend({})["recommendations"] == []


def test_feature_skill_encoding_is_order_independent():
    from app.ml.feature_engineering import FeatureEngineer
    engine = FeatureEngineer()
    skills = [{"name": "Python", "category": "technical", "proficiency_level": 5},
              {"name": "SQL", "category": "database", "proficiency_level": 8}]
    first = engine.build_vector({"skills": skills})
    second = engine.build_vector({"skills": list(reversed(skills))})
    np.testing.assert_array_equal(first, second)


def test_simulation_rejects_invalid_inputs():
    import pytest
    from pydantic import ValidationError
    from app.schemas.simulation import SimulationMutation

    for kind, params in [
        ("unknown", {}),
        ("add_skill", {"name": "Python", "proficiency_level": 100}),
        ("adjust_trait", {"trait": "made_up", "value": .5}),
        ("update_academic", {"field": "current_cgpa", "value": "ten"}),
    ]:
        with pytest.raises(ValidationError):
            SimulationMutation(type=kind, params=params)


def test_vector_metadata_roundtrip_and_mismatch_rejection(tmp_path):
    import json
    import pytest
    from app.ml.vector_store import CareerVectorStore

    engine = RecommendationEngine()
    engine.build_career_index([{"title": "Developer", "required_skills": {"Python": 5}}])
    engine.vector_store.save(tmp_path)
    loaded = CareerVectorStore()
    assert loaded.load(tmp_path)
    assert loaded.career_ids == engine.vector_store.career_ids
    metadata = tmp_path / "career_metadata.json"
    assert not (tmp_path / "career_metadata.npy").exists()
    data = json.loads(metadata.read_text(encoding="utf-8"))
    data["career_ids"] = []
    metadata.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="do not match"):
        loaded.load(tmp_path)
    assert loaded.career_ids == engine.vector_store.career_ids


def test_custom_category_permutations_match_gap_and_vector():
    from itertools import permutations
    from app.ml.feature_engineering import FeatureEngineer
    from app.ml.skill_gap import SkillGapAnalyzer

    encoder = FeatureEngineer()
    for categories, expected in [(("other", "tool"), "tool"), (("cloud", "tool", "other"), "other")]:
        for order in permutations(categories):
            rows = [{"name": "Custom XYZ", "category": c, "proficiency_level": 2} for c in order]
            single = [{**rows[0], "category": expected}]
            np.testing.assert_array_equal(
                encoder.build_vector({"skills": rows}), encoder.build_vector({"skills": single})
            )
            gap = SkillGapAnalyzer().analyze(rows, {"required_skills": {"Custom XYZ": 6}})
            assert gap["gaps"][0]["category"] == expected


def test_seed_vectors_and_roadmap_categories():
    from app.ml.feature_engineering import FeatureEngineer, FEATURE_GROUP_RANGES
    from app.ml.seed_skills import SKILL_SEED
    from app.ml.learning_roadmap import LearningRoadmapGenerator, SKILL_TIME_ESTIMATES
    from app.ml.taxonomy_registry import get_taxonomy_registry

    encoder = FeatureEngineer()
    registry = get_taxonomy_registry()
    start, _ = FEATURE_GROUP_RANGES["skill"]
    for name, category, _ in SKILL_SEED:
        resolved = registry.resolve_category(name, category)
        assert resolved != "other", name
        if registry.composite_components(name) or registry.is_globally_flagged_non_skill(name):
            continue
        vector = encoder.build_vector({"skills": [{"name": name, "proficiency_level": 5}]})
        assert vector[start + encoder.SKILL_CATEGORIES.index(resolved)] > 0, name
    for category in encoder.SKILL_CATEGORIES:
        for level, current in [("beginner", 0), ("intermediate", 3), ("advanced", 6)]:
            item, = LearningRoadmapGenerator()._build_phase_skills(
                [{"category": category, "gap": 4, "current_level": current}], 10
            )
            assert item["estimated_weeks"] == int(SKILL_TIME_ESTIMATES[category][level] * 0.8)
            assert item["suggested_resources"], category


def test_no_affinity_without_comparable_evidence():
    engine = RecommendationEngine()
    engine.build_career_index([{"title": "Developer", "work_environment": "hybrid"}])
    for data in ({}, {"profile": {"preferred_work_style": "unknown"}}):
        assert not engine.feature_engineer.build_vector(data).any()
        assert engine.recommend(data)["recommendations"] == []
    assert engine.recommend({"profile": {"preferred_work_style": "hybrid"}})["recommendations"]


def test_extra_profile_only_features_do_not_dilute_matching():
    engine = RecommendationEngine()
    engine.build_career_index([{"title": "Developer", "required_skills": {"Python": 7}}])
    base = {"skills": [{"name": "Python", "proficiency_level": 7}]}
    more = dict(base, academics=[{"is_current": True}], projects=[{"title": "Demo"}],
                interests=[{"category": "technology", "intensity_level": 9}])
    assert not np.array_equal(engine.feature_engineer.build_vector(base),
                              engine.feature_engineer.build_vector(more))
    assert engine.recommend(base)["recommendations"] == engine.recommend(more)["recommendations"]
