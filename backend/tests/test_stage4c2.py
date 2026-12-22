from types import SimpleNamespace

import pytest

from app.ml.taxonomy_registry import get_taxonomy_registry
from app.services.resume_parser import extract_profile_fields, extract_unmatched_skill_suggestions


def test_academic_pairs():
    fields, entries, _ = extract_profile_fields(
        "Education\nM.Tech Aug 2025 - Present\nMetro University - Bengaluru, India\n"
        "B.Tech Graduated 2024 GPA 3.6/4\nUniversity of California, Berkeley\n"
        "Class XII\nKendriya Vidyalaya No. 1, Hyderabad",
        [],
    )
    assert [entry["institution"] for entry in entries] == [
        "Metro University",
        "University of California, Berkeley",
        "Kendriya Vidyalaya No. 1",
    ]
    assert fields["current_cgpa"] is fields["graduation_year"] is None


@pytest.mark.parametrize(
    "dates, start, end",
    [
        ("Enrolled 2024", 2024, None),
        ("Since 2024", 2024, None),
        ("Aug 2023 - May 2027", 2023, 2027),
        ("Graduated 2024", None, 2024),
    ],
)
def test_dates(dates, start, end):
    _, entries, _ = extract_profile_fields("Education\nB.Tech " + dates, [])
    assert (entries[0]["start_year"], entries[0]["end_year"]) == (start, end)


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/features",
        "https://evil.github.com/dev",
        "https://example.org/?next=https://github.com/dev",
        "https://user@github.com/dev",
        "https://github.com/dev/repo",
        "https://github.com:bad/dev",
        "ftp://github.com/dev",
    ],
)
def test_bad_links(url):
    for text, links in [(url, []), ("", [url])]:
        assert extract_profile_fields(text, links)[0]["github_url"] is None


def test_context():
    registry = get_taxonomy_registry()
    db = {
        c.name.casefold(): SimpleNamespace(name=c.name, id=i, category=c.category)
        for i, c in enumerate(registry.snapshot.concepts)
        if not c.components
    }
    text = (
        "B.E. in Electronics and Communication\nTechnical Skills\n"
        "Planning to learn:\nRustZ, WebGPU\nDeveloper Tools: Grafana, WidgetX\n"
        "AI & Algorithms: GraphX, Cryptography\nProjects\nOtherX, OtherY"
    )
    skills, quals = registry.extract_skills_and_qualifications(text, db)
    assert "Communication" not in {s["name"] for s in skills}
    assert {
        s["name"] for s in extract_unmatched_skill_suggestions(text, skills, quals, registry)
    } == {"WidgetX", "GraphX"}


def test_no_heading_degree_first():
    fields, entries, _ = extract_profile_fields(
        "M.Tech 2025 - Present\nA University\nB.Tech Graduated 2024\nB College", []
    )
    assert [entry["institution"] for entry in entries] == ["A University", "B College"]
    assert fields["graduation_year"] is None


def test_review_boundaries():
    registry = get_taxonomy_registry()
    text = (
        "Core CS Concepts:\nWidgetX; WidgetY\nRelevant Courses: Grafana, Cryptography\n"
        "Key Subjects: Planning to learn QuantumSim, WebGPU.\n"
        "Developer Tools: PostmanX; not familiar with HelmChartX, NomadX\n"
        "Projects\nWidgetZ, AnotherX"
    )
    suggestions = extract_unmatched_skill_suggestions(text, [], [], registry)
    assert [row["name"] for row in suggestions] == ["WidgetX", "WidgetY", "PostmanX"]


def test_social_hosts():
    fields, _, _ = extract_profile_fields(
        "https://example.org/p/linkedin.com/in/bad\n"
        "github.com/real-dev linkedin.com/in/real-dev",
        [],
    )
    assert fields["github_url"] == "https://github.com/real-dev"
    assert fields["linkedin_url"] == "https://linkedin.com/in/real-dev"
