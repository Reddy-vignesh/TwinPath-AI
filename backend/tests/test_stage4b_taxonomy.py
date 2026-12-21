"""Stage 4B.3/4B.4 regression tests for conservative flagged, composite, and alias semantics."""

from __future__ import annotations

import uuid

import pytest

from app.ml.feature_engineering import FeatureEngineer
from app.ml.recommender import RecommendationEngine
from app.ml.salary_predictor import SalaryPredictor
from app.ml.seed_data import CAREER_SEED_DATA
from app.ml.simulator import WhatIfSimulator
from app.ml.skill_gap import SkillGapAnalyzer
from app.ml.taxonomy_registry import get_taxonomy_registry


def _career(title: str) -> dict:
    for item in CAREER_SEED_DATA:
        if item["title"] == title:
            return dict(item)
    raise AssertionError(f"Missing career fixture: {title}")


def test_flagged_concepts_never_receive_automatic_proficiency_or_distort_score() -> None:
    """Flagged concepts must stay 0 proficiency, excluded from scoring denominators & roadmaps."""
    registry = get_taxonomy_registry()
    analyzer = SkillGapAnalyzer()

    # Financial Analyst has preferred_skills={"Python": 6, "Excel": 9, "CFA": 7, ...}
    fa = _career("Financial Analyst")
    base_skills = [
        {"name": "Financial Modeling", "proficiency_level": 8, "category": "domain_knowledge"},
        {"name": "Accounting", "proficiency_level": 8, "category": "domain_knowledge"},
        {"name": "Statistics", "proficiency_level": 8, "category": "data_science"},
        {"name": "SQL", "proficiency_level": 8, "category": "database"},
    ]
    # Even if user adds custom/unverified "CFA", effective level must remain 0 and score unchanged
    with_flagged_skill = [
        *base_skills,
        {"name": "CFA", "proficiency_level": 10, "category": "other"},
        {"name": "Chartered Financial Analyst (CFA)", "proficiency_level": 10, "category": "other"},
    ]

    lvl, _cat, status, _ = registry.effective_user_level(
        "CFA",
        "Financial Analyst",
        {"cfa": 10, "chartered financial analyst (cfa)": 10},
    )
    assert lvl == 0
    assert status == "flagged_review"

    gap_base = analyzer.analyze(base_skills, fa)
    gap_with_flagged = analyzer.analyze(with_flagged_skill, fa)

    assert gap_base["match_score"] == gap_with_flagged["match_score"]
    assert gap_base["preferred_total"] == gap_with_flagged["preferred_total"]
    assert len(gap_with_flagged.get("flagged_requirements", [])) >= 1
    assert any(f["skill"] == "CFA" for f in gap_with_flagged["flagged_requirements"])
    assert all(g["skill"] != "CFA" for g in gap_with_flagged["gaps"])
    assert all(s["skill"] != "CFA" for s in gap_with_flagged["strengths"])
    assert all(p["skill"] != "CFA" for p in gap_with_flagged["priority_learning"])


@pytest.mark.parametrize(
    ("career_title", "flagged_name"),
    [
        ("Financial Analyst", "CFA"),
        ("Cybersecurity Analyst", "Compliance"),
        ("Cloud Solutions Architect", "Compliance"),
        ("Management Consultant", "Industry Expertise"),
        ("Startup Founder / Entrepreneur", "Networking"),
        ("Startup Founder / Entrepreneur", "Programming"),
        ("AI Research Scientist", "Publishing"),
        ("Robotics Engineer", "Simulation"),
    ],
)
def test_all_seven_flagged_concepts_excluded_consistently(
    career_title: str, flagged_name: str
) -> None:
    analyzer = SkillGapAnalyzer()
    career = _career(career_title)
    gap = analyzer.analyze(
        [{"name": flagged_name, "proficiency_level": 9, "category": "other"}],
        career,
    )
    flagged = {item["skill"]: item for item in gap.get("flagged_requirements", [])}
    assert flagged_name in flagged
    assert flagged[flagged_name]["excluded_from_scoring"] is True
    assert all(g["skill"] != flagged_name for g in gap["gaps"])
    assert all(s["skill"] != flagged_name for s in gap["strengths"])
    assert gap["match_score"] == 0.0


def test_composite_html_css_with_only_html_requests_confirmation_no_partial_credit() -> None:
    """Option A: HTML only on HTML/CSS requirement yields 0 proficiency and missing CSS."""
    registry = get_taxonomy_registry()
    analyzer = SkillGapAnalyzer()
    fe = _career("Full Stack Developer")  # required includes HTML/CSS: 8

    lvl, _cat, status, missing = registry.effective_user_level(
        "HTML/CSS", "Full Stack Developer", {"html": 9}
    )
    assert lvl == 0
    assert status == "partial_composite_unconfirmed"
    assert missing == ["CSS"]

    gap = analyzer.analyze([{"name": "HTML", "proficiency_level": 9}], fe)
    html_css_gap = next(g for g in gap["gaps"] if g["skill"] == "HTML/CSS")
    assert html_css_gap["current_level"] == 0
    assert html_css_gap["requires_confirmation"] is True
    assert html_css_gap["missing_components"] == ["CSS"]


def test_composite_html_css_with_both_components_satisfies_without_double_credit() -> None:
    """Having both HTML=8 and CSS=7 yields 7; redundant HTML/CSS=10 MUST NOT change any score."""
    registry = get_taxonomy_registry()
    fe_engineer = FeatureEngineer()
    analyzer = SkillGapAnalyzer()
    predictor = SalaryPredictor()
    fe = _career("Full Stack Developer")

    lvl, _cat, status, missing = registry.effective_user_level(
        "HTML/CSS", "Full Stack Developer", {"html": 8, "css": 7}
    )
    assert lvl == 7
    assert status == "all_components_met"
    assert missing is None

    # Redundant HTML/CSS=10 on top of HTML=8, CSS=7 must stay strictly 7 (exact equality!)
    lvl_dup, _cat_dup, status_dup, missing_dup = registry.effective_user_level(
        "HTML/CSS", "Full Stack Developer", {"html": 8, "css": 7, "html/css": 10}
    )
    assert lvl_dup == 7
    assert status_dup == "all_components_met"
    assert missing_dup is None

    # Conflicting component proficiencies (9 vs 3) + redundant composite 10 -> strictly min (3)
    lvl_conf, _, status_conf, _ = registry.effective_user_level(
        "HTML/CSS", "Full Stack Developer", {"html": 9, "css": 3, "html/css": 10}
    )
    assert lvl_conf == 3
    assert status_conf == "all_components_met"

    # Adding legacy HTML/CSS=10 on top of HTML+CSS MUST NOT change vector, match_score, or salary
    skills_atomic = [
        {
            "name": "HTML",
            "proficiency_level": 8,
            "years_experience": 2,
            "category": "framework",
        },
        {
            "name": "CSS",
            "proficiency_level": 7,
            "years_experience": 1,
            "category": "framework",
        },
    ]
    skills_with_dup = [
        *skills_atomic,
        {
            "name": "HTML/CSS",
            "proficiency_level": 10,
            "years_experience": 8,
            "category": "framework",
        },
    ]
    vec_atomic = fe_engineer.build_vector({"skills": skills_atomic})
    vec_dup = fe_engineer.build_vector({"skills": skills_with_dup})
    assert float(sum(abs(vec_atomic - vec_dup))) < 1e-6

    gap_atomic = analyzer.analyze(skills_atomic, fe)
    gap_dup = analyzer.analyze(skills_with_dup, fe)
    assert gap_atomic["match_score"] == gap_dup["match_score"]
    # bonus_skills must not list redundant HTML/CSS when HTML & CSS are covered
    assert all(b["skill"] != "html/css" for b in gap_dup["bonus_skills"])

    sal_atomic = predictor.predict({"profile": {}, "skills": skills_atomic}, fe, gap_atomic)
    sal_dup = predictor.predict({"profile": {}, "skills": skills_with_dup}, fe, gap_dup)
    assert sal_atomic["predicted_salary_mid"] == sal_dup["predicted_salary_mid"]
    assert sal_atomic["factors"].get("experience") == sal_dup["factors"].get("experience")


def test_composite_only_html_css_grants_zero_effective_proficiency_and_salary_credit() -> None:
    """Option A: HTML/CSS=10 alone and HTML=8+HTML/CSS=10 grant 0 confirmed effective credit."""
    registry = get_taxonomy_registry()
    fe_engineer = FeatureEngineer()
    analyzer = SkillGapAnalyzer()
    predictor = SalaryPredictor()
    fe = _career("Full Stack Developer")

    # 1. HTML/CSS = 10 alone
    lvl, _cat, status, missing = registry.effective_user_level(
        "HTML/CSS", "Full Stack Developer", {"html/css": 10}
    )
    assert lvl == 0
    assert status == "composite_confirmation_required"
    assert missing == ["HTML", "CSS"]

    comp_only = [{"name": "HTML/CSS", "proficiency_level": 10, "years_experience": 6}]
    gap_comp = analyzer.analyze(comp_only, fe)
    assert gap_comp["match_score"] == 0.0
    hc_entry = next(g for g in gap_comp["gaps"] if g["skill"] == "HTML/CSS")
    assert hc_entry["current_level"] == 0
    assert hc_entry["requires_confirmation"] is True
    assert hc_entry["recorded_composite_level"] == 10
    assert hc_entry["missing_components"] == ["HTML", "CSS"]

    # Student vector must equal empty-skills vector (zero unconfirmed composite similarity credit)
    vec_comp = fe_engineer.build_vector({"skills": comp_only})
    vec_empty = fe_engineer.build_vector({"skills": []})
    assert float(sum(abs(vec_comp - vec_empty))) < 1e-6

    # SalaryPredictor must not count unconfirmed composite years_experience
    sal_empty = predictor.predict({"profile": {}, "skills": []}, fe, analyzer.analyze([], fe))
    sal_comp = predictor.predict({"profile": {}, "skills": comp_only}, fe, gap_comp)
    assert "experience" not in sal_comp["factors"]
    assert sal_comp["predicted_salary_mid"] == sal_empty["predicted_salary_mid"]

    # 2. Partial component + composite: HTML=8 + HTML/CSS=10 == HTML=8 alone
    html_only = [{"name": "HTML", "proficiency_level": 8, "years_experience": 2}]
    html_plus_comp = [*html_only, *comp_only]
    lvl_p, _, status_p, missing_p = registry.effective_user_level(
        "HTML/CSS", "Full Stack Developer", {"html": 8, "html/css": 10}
    )
    assert lvl_p == 0
    assert status_p == "partial_composite_unconfirmed"
    assert missing_p == ["CSS"]
    assert (
        float(
            sum(
                abs(
                    fe_engineer.build_vector({"skills": html_only})
                    - fe_engineer.build_vector({"skills": html_plus_comp})
                )
            )
        )
        < 1e-6
    )
    assert (
        analyzer.analyze(html_only, fe)["match_score"]
        == analyzer.analyze(html_plus_comp, fe)["match_score"]
    )


def test_flagged_non_skill_concepts_do_not_shift_vectors_while_valid_skills_stay() -> None:
    """Global non-skill flagged terms must not shift vectors/rankings; Computer Networking stays."""
    fe_engineer = FeatureEngineer()
    engine = RecommendationEngine()
    careers = [
        {**dict(c), "id": str(uuid.uuid5(uuid.NAMESPACE_DNS, c["title"]))} for c in CAREER_SEED_DATA
    ]
    engine.build_career_index(careers)

    base = {"profile": {}, "skills": [{"name": "Python", "proficiency_level": 7}]}
    with_flagged = {
        "profile": {},
        "skills": [
            {"name": "Python", "proficiency_level": 7},
            {"name": "CFA", "proficiency_level": 10, "category": "other"},
            {"name": "Industry Expertise", "proficiency_level": 9, "category": "other"},
            {"name": "Programming", "proficiency_level": 9, "category": "other"},
            {"name": "Publishing", "proficiency_level": 9, "category": "other"},
            {"name": "Simulation", "proficiency_level": 9, "category": "other"},
            {"name": "Compliance", "proficiency_level": 9, "category": "other"},
        ],
    }
    vec_base = fe_engineer.build_vector(base)
    vec_flagged = fe_engineer.build_vector(with_flagged)
    assert float(sum(abs(vec_base - vec_flagged))) < 1e-6

    r_base = engine.recommend(base, top_k=20)["recommendations"]
    r_flagged = engine.recommend(with_flagged, top_k=20)["recommendations"]
    assert [(r["career"]["title"], r["ranking_score"], r["similarity_score"]) for r in r_base] == [
        (r["career"]["title"], r["ranking_score"], r["similarity_score"]) for r in r_flagged
    ]

    # Legitimate technical skill Computer Networking must NOT be suppressed
    with_net = {
        "profile": {},
        "skills": [{"name": "Computer Networking", "proficiency_level": 8}],
    }
    assert float(sum(abs(fe_engineer.build_vector(with_net)))) > 0.0


def test_end_to_end_composite_consistency_across_recs_sim_roadmap_explainer() -> None:
    """Confirm Option A propagates consistently through Recs, Simulator, Roadmap, and Explainer."""
    from app.ml.explainer import RecommendationExplainer
    from app.ml.learning_roadmap import LearningRoadmapGenerator

    engine = RecommendationEngine()
    careers = [
        {**dict(c), "id": str(uuid.uuid5(uuid.NAMESPACE_DNS, c["title"]))} for c in CAREER_SEED_DATA
    ]
    engine.build_career_index(careers)
    simulator = WhatIfSimulator(engine)
    roadmap_gen = LearningRoadmapGenerator()
    fsd = _career("Full Stack Developer")

    comp_only = {
        "profile": {"highest_degree": "B.Tech"},
        "skills": [{"name": "HTML/CSS", "proficiency_level": 10}],
    }
    both = {
        "profile": {"highest_degree": "B.Tech"},
        "skills": [
            {"name": "HTML", "proficiency_level": 8},
            {"name": "CSS", "proficiency_level": 7},
        ],
    }
    both_plus_redundant = {
        "profile": {"highest_degree": "B.Tech"},
        "skills": [
            {"name": "HTML", "proficiency_level": 8},
            {"name": "CSS", "proficiency_level": 7},
            {"name": "HTML/CSS", "proficiency_level": 10},
        ],
    }

    r_both = next(
        r
        for r in engine.recommend(both, top_k=20)["recommendations"]
        if r["career"]["title"] == "Full Stack Developer"
    )
    r_dup = next(
        r
        for r in engine.recommend(both_plus_redundant, top_k=20)["recommendations"]
        if r["career"]["title"] == "Full Stack Developer"
    )
    assert r_both["ranking_score"] == r_dup["ranking_score"]
    assert r_both["similarity_score"] == r_dup["similarity_score"]
    assert r_both["skill_gap"]["match_score"] == r_dup["skill_gap"]["match_score"]

    # Simulation adding redundant HTML/CSS=10 on top of HTML=8, CSS=7 yields zero score gain
    sim = simulator.simulate(
        both,
        [{"type": "add_skill", "params": {"name": "HTML/CSS", "proficiency_level": 10}}],
        top_k=20,
    )
    sim_fsd = next(
        r
        for r in sim["simulated"]["recommendations"]
        if r["career"]["title"] == "Full Stack Developer"
    )
    assert sim_fsd["ranking_score"] == r_both["ranking_score"]

    # Composite-only triggers confirmation hint in roadmap & explainer
    r_comp = next(
        r
        for r in engine.recommend(comp_only, top_k=20)["recommendations"]
        if r["career"]["title"] == "Full Stack Developer"
    )
    rm = roadmap_gen.generate(r_comp["skill_gap"]["gaps"], career_title="Full Stack Developer")
    hc_rm = [sk for p in rm["phases"] for sk in p["skills"] if sk["skill_name"] == "HTML/CSS"]
    assert len(hc_rm) == 1 and hc_rm[0]["requires_confirmation"] is True
    assert hc_rm[0]["current_level"] == 0

    vec_s = engine.feature_engineer.build_vector(comp_only)
    exp = RecommendationExplainer().explain(vec_s, vec_s, fsd, r_comp["skill_gap"])
    assert any("HTML/CSS" in s for s in exp["suggestions_to_improve"])


@pytest.mark.parametrize(
    ("composite_name", "atomic_name", "career_title"),
    [
        ("AWS & Cloud Infrastructure", "AWS", "Cloud Solutions Architect"),
        ("SQL & Vector Databases", "SQL", "Data Scientist"),
        ("Git & CI/CD", "Git", "Software Engineer"),
        ("Git & CI/CD", "CI/CD", "DevOps Engineer"),
        ("Communication & Leadership", "Communication", "Product Manager"),
        ("Data Structures & Algorithms", "Algorithms", "Software Engineer"),
    ],
)
def test_legacy_composite_does_not_fabricate_atomic_proficiency_and_deduplicates(
    composite_name: str, atomic_name: str, career_title: str
) -> None:
    """Owning a composite avoids //2 atomic credit; owning both deduplicates cleanly."""
    registry = get_taxonomy_registry()
    analyzer = SkillGapAnalyzer()
    fe_engineer = FeatureEngineer()
    career = _career(career_title)

    # 1. Only composite held -> Option A: 0 verified proficiency on atomic component, asks confirm
    lvl, _cat, status, sources = registry.effective_user_level(
        atomic_name, career_title, {composite_name.casefold(): 10}
    )
    assert lvl == 0
    assert status == "composite_confirmation_required"
    assert sources is not None and composite_name in sources

    gap_comp_only = analyzer.analyze(
        [{"name": composite_name, "proficiency_level": 10}],
        career,
    )
    atomic_entry = next(g for g in gap_comp_only["gaps"] if g["skill"] == atomic_name)
    assert atomic_entry["current_level"] == 0
    assert atomic_entry["requires_confirmation"] is True
    assert composite_name in (atomic_entry.get("confirmation_sources") or [])

    # 2. Both composite and atomic component held -> takes exact atomic proficiency, no dup credit
    atomic_only = [{"name": atomic_name, "proficiency_level": 7, "years_experience": 2}]
    both = [
        {"name": composite_name, "proficiency_level": 10, "years_experience": 5},
        {"name": atomic_name, "proficiency_level": 7, "years_experience": 2},
    ]
    vec_atomic = fe_engineer.build_vector({"skills": atomic_only})
    vec_both = fe_engineer.build_vector({"skills": both})
    assert float(sum(abs(vec_atomic - vec_both))) < 1e-6

    gap_atomic = analyzer.analyze(atomic_only, career)
    gap_both = analyzer.analyze(both, career)
    assert gap_atomic["match_score"] == gap_both["match_score"]

    # SalaryPredictor must also agree and not inherit composite proficiency/experience
    predictor = SalaryPredictor()
    sal_atomic = predictor.predict({"profile": {}, "skills": atomic_only}, career, gap_atomic)
    sal_both = predictor.predict({"profile": {}, "skills": both}, career, gap_both)
    assert sal_atomic["predicted_salary_mid"] == sal_both["predicted_salary_mid"]


def test_short_alias_query_does_not_overmatch_unrelated_skills() -> None:
    """?q=r must NOT return PostgreSQL/ReactJS via substring 'r' inside 'postgres'/'react.js'."""
    registry = get_taxonomy_registry()
    hits_r = registry.matching_canonical_names_for_query("r")
    assert "PostgreSQL" not in hits_r
    assert "React" not in hits_r

    hits_gcp = registry.matching_canonical_names_for_query("gcp")
    assert hits_gcp == ["Google Cloud"]


def test_all_seven_simulation_mutations_consistent_with_taxonomy_policy() -> None:
    """WhatIfSimulator preserves state isolation and composite/flagged conservative rules."""
    engine = RecommendationEngine()
    careers = [
        {**dict(c), "id": str(uuid.uuid5(uuid.NAMESPACE_DNS, c["title"]))} for c in CAREER_SEED_DATA
    ]
    engine.build_career_index(careers)
    simulator = WhatIfSimulator(engine)

    base_profile = {
        "profile": {"highest_degree": "B.Tech", "current_cgpa": 8.0},
        "skills": [{"name": "AWS & Cloud Infrastructure", "proficiency_level": 8}],
        "interests": [],
        "academics": [],
        "certifications": [],
        "projects": [],
        "psychometrics": [],
        "behaviors": [],
    }
    mutations = [
        {"type": "add_skill", "params": {"name": "Docker", "proficiency_level": 7}},
        {"type": "upgrade_skill", "params": {"name": "Docker", "proficiency_level": 8}},
        {"type": "add_skill", "params": {"name": "TempCustom", "proficiency_level": 4}},
        {"type": "remove_skill", "params": {"name": "TempCustom"}},
        {
            "type": "add_certification",
            "params": {"name": "CFA", "issuing_organization": "CFA Institute"},
        },
        {"type": "change_goal", "params": {"career_goal_primary": "Cloud Solutions Architect"}},
        {"type": "update_academic", "params": {"field": "current_cgpa", "value": 8.8}},
        {"type": "adjust_trait", "params": {"trait": "analytical_thinking", "value": 8}},
    ]
    out = simulator.simulate(base_profile, mutations, top_k=5)
    assert all(m["status"] == "applied" for m in out["mutations_applied"])
    # Original base_profile must remain untouched
    assert len(base_profile["skills"]) == 1
    assert base_profile["skills"][0]["name"] == "AWS & Cloud Infrastructure"


def test_learning_roadmap_and_explainer_respect_flagged_and_confirmation_rules() -> None:
    """LearningRoadmap skips flagged concepts; Explainer surfaces scoring notes."""
    from app.ml.explainer import RecommendationExplainer
    from app.ml.learning_roadmap import LearningRoadmapGenerator

    analyzer = SkillGapAnalyzer()
    roadmap_gen = LearningRoadmapGenerator()
    fa = _career("Financial Analyst")
    gap = analyzer.analyze([{"name": "CFA", "proficiency_level": 10}], fa)

    # Even if flagged entry were injected directly, roadmap generator must skip it
    injected_gaps = list(gap["gaps"]) + list(gap["flagged_requirements"])
    roadmap = roadmap_gen.generate(injected_gaps, career_title="Financial Analyst")
    all_roadmap_skills = [
        item["skill_name"] for phase in roadmap["phases"] for item in phase["skills"]
    ]
    assert "CFA" not in all_roadmap_skills

    # Composite confirmation requirement propagates into roadmap metadata cleanly
    cloud = _career("Cloud Solutions Architect")
    cloud_gap = analyzer.analyze(
        [{"name": "AWS & Cloud Infrastructure", "proficiency_level": 8}], cloud
    )
    cloud_roadmap = roadmap_gen.generate(
        cloud_gap["gaps"], career_title="Cloud Solutions Architect"
    )
    aws_items = [
        item
        for phase in cloud_roadmap["phases"]
        for item in phase["skills"]
        if item["skill_name"] == "AWS"
    ]
    assert len(aws_items) == 1
    assert aws_items[0].get("requires_confirmation") is True

    fe = FeatureEngineer()
    vec_s = fe.build_vector({"skills": [{"name": "SQL", "proficiency_level": 7}]})
    exp = RecommendationExplainer().explain(vec_s, vec_s, fa, gap)
    assert any("CFA" in r for r in exp["top_reasons"])


def test_alias_deduplication_and_custom_non_synonym_preservation() -> None:
    """Alias-equivalent user skills deduplicate cleanly; related terms never conflate."""
    registry = get_taxonomy_registry()
    fe = FeatureEngineer()
    analyzer = SkillGapAnalyzer()
    salary = SalaryPredictor()
    se = _career("Software Engineer")

    # Agile vs Scrum must NEVER conflate
    assert registry.canonical_name("Scrum") == "Scrum"
    assert registry.canonical_name("Agile") == "Agile"
    pm = _career("Product Manager")
    gap_scrum = analyzer.analyze([{"name": "Scrum", "proficiency_level": 9}], pm)
    agile_entry = next(g for g in gap_scrum["gaps"] if g["skill"] == "Agile")
    assert agile_entry["current_level"] == 0

    # Custom/unknown skill preserved verbatim with 'other' fallback if unrecognized
    assert registry.canonical_name("Quantum Rust Ops") == "Quantum Rust Ops"
    assert registry.resolve_category("Quantum Rust Ops", None) == "other"

    # Legacy alias duplicates (React + ReactJS, Postgres + PostgreSQL) produce zero double credit
    single = [{"name": "PostgreSQL", "proficiency_level": 7, "years_experience": 2}]
    dup = [
        {"name": "Postgres", "proficiency_level": 7, "years_experience": 2},
        {"name": "PostgreSQL", "proficiency_level": 7, "years_experience": 2},
    ]
    v_single = fe.build_vector({"skills": single})
    v_dup = fe.build_vector({"skills": dup})
    assert float(sum(abs(v_single - v_dup))) < 1e-6

    ds = _career("Data Scientist")
    sal1 = salary.predict({"profile": {}, "skills": single}, ds, analyzer.analyze(single, ds))
    sal2 = salary.predict({"profile": {}, "skills": dup}, ds, analyzer.analyze(dup, ds))
    assert sal1["predicted_salary_mid"] == sal2["predicted_salary_mid"]
    assert se["title"] == "Software Engineer"


@pytest.mark.asyncio
async def test_api_resume_unverified_mentions_and_canonical_duplicate_conflict(
    client, db_session
) -> None:
    """Resume mentions stay review-gated (proficiency=None); alias dup POST returns 409."""
    from types import SimpleNamespace

    from app.db.catalog import seed_careers, seed_skills

    await seed_careers(db_session)
    await seed_skills(db_session)
    await db_session.commit()

    guest = await client.post("/api/v1/auth/guest", json={"name": "Taxonomy Tester"})
    assert guest.status_code == 200, guest.text
    headers = {"Authorization": f"Bearer {guest.json()['data']['access_token']}"}

    # Search catalog via HTTP: ?q=GCP -> Google Cloud; short queries use exact match
    # (?q=r -> ["R"], ?q=c -> ["C"]).
    res_gcp = await client.get("/api/v1/skills/catalog?q=GCP", headers=headers)
    assert res_gcp.status_code == 200
    assert [item["name"] for item in res_gcp.json()["data"]] == ["Google Cloud"]

    res_r = await client.get("/api/v1/skills/catalog?q=r&limit=500", headers=headers)
    assert res_r.status_code == 200
    assert [item["name"] for item in res_r.json()["data"]] == ["R"]

    res_c = await client.get("/api/v1/skills/catalog?q=c&limit=500", headers=headers)
    assert res_c.status_code == 200
    assert [item["name"] for item in res_c.json()["data"]] == ["C"]

    # Add React, then attempt adding ReactJS by name -> 409 canonical duplicate protection
    r1 = await client.post(
        "/api/v1/skills",
        json={"skill_name": "React", "proficiency_level": 7},
        headers=headers,
    )
    assert r1.status_code == 201
    r2 = await client.post(
        "/api/v1/skills",
        json={"skill_name": "ReactJS", "proficiency_level": 8},
        headers=headers,
    )
    assert r2.status_code == 409

    # Extraction never infers proficiency from degree title or text mention
    fake_db = {
        "python": SimpleNamespace(id=uuid.uuid4(), name="Python", category="programming_language"),
        "statistics": SimpleNamespace(id=uuid.uuid4(), name="Statistics", category="data_science"),
    }
    matched, quals = get_taxonomy_registry().extract_skills_and_qualifications(
        "Education: M.Sc Statistics\nSkills: Python\nCredentials: CFA Level I",
        fake_db,
    )
    assert all(m["proficiency_level"] is None for m in matched)
    assert any(q["short"] == "CFA" and q["verified"] is False for q in quals)


def test_seed_manifest_chunking_reconstruction_and_tamper_detection() -> None:
    """Each chunk stays < 2 KB and rejects missing, duplicate, mixed, or corrupted chunks."""
    import json

    from app.db.catalog import (
        MANIFEST_TYPE_SKILL_SEED,
        build_seed_manifest_chunks,
        reconstruct_seed_manifest,
    )

    sample_report = {
        "inserted_skill_ids": [str(uuid.uuid4()) for _ in range(81)],
        "inserted_skill_names": [f"Canonical Skill {i}" for i in range(81)],
        "updated_categories": [
            {
                "id": str(uuid.uuid4()),
                "name": f"Legacy Skill {i}",
                "old_category": "programming",
                "new_category": "programming_language",
            }
            for i in range(73)
        ],
    }

    summary, chunks = build_seed_manifest_chunks(sample_report)
    assert summary["manifest_type"] == MANIFEST_TYPE_SKILL_SEED
    assert summary["chunk_total"] == len(chunks)
    assert len(chunks) > 1
    for c in chunks:
        # Simulate full structlog JSON envelope overhead and guarantee strict < 2048 bytes
        envelope = {
            "event": "Catalog seed change manifest chunk",
            "logger": "app.lifespan",
            "level": "info",
            "timestamp": "2026-12-21T16:20:00.000000Z",
            **c,
        }
        assert len(json.dumps(envelope).encode("utf-8")) < 2048

    # Out-of-order reconstruction must match verbatim & pass SHA-256 verification
    rebuilt = reconstruct_seed_manifest(
        list(reversed(chunks)),
        expected_manifest_id=summary["manifest_id"],
        expected_sha256=summary["manifest_sha256"],
    )
    assert rebuilt == sample_report

    # Missing chunk detection
    with pytest.raises(ValueError, match="Missing manifest chunk indices"):
        reconstruct_seed_manifest(chunks[:-1])

    # Duplicate chunk detection
    with pytest.raises(ValueError, match="Duplicate chunk_index"):
        reconstruct_seed_manifest([*chunks, chunks[0]])

    # Corrupted payload detection (valid base64 but altered byte -> SHA-256 mismatch)
    corrupted = [dict(c) for c in chunks]
    first = corrupted[0]["payload_b64"]
    alt = ("B" if first[0] != "B" else "C") + first[1:]
    corrupted[0]["payload_b64"] = alt
    with pytest.raises(ValueError, match=r"checksum mismatch|Corrupted base64"):
        reconstruct_seed_manifest(corrupted)

    # Mixed manifest_id detection
    mixed = [dict(c) for c in chunks]
    mixed[-1]["manifest_id"] = str(uuid.uuid4())
    with pytest.raises(ValueError, match="Mixed or missing manifest_id"):
        reconstruct_seed_manifest(mixed)

    # Wrong expected_sha256 detection
    with pytest.raises(ValueError, match="manifest_sha256 header mismatch"):
        reconstruct_seed_manifest(chunks, expected_sha256="0" * 64)
