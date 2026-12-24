"""Context checks for unverified resume skill suggestions."""

from types import SimpleNamespace

import pytest

from app.ml.taxonomy_registry import get_taxonomy_registry
from app.services.resume_parser import separate_contact_and_content_lines

EXCEL = "Microsoft Excel"
PM = "Project Management"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Advanced Excel", {EXCEL}),
        ("MS Excel", {EXCEL}),
        ("Tools: excel", {EXCEL}),
        ("Used Excel on Linux", {EXCEL}),
        ("Word, Excel, Outlook", {EXCEL}),
        ("Portfolio | Excel | a@example.org", {EXCEL}),
        ("Skills: Excel and project management", {EXCEL, PM}),
        ("Project Management", {PM}),
        ("I excel at SQL", set()),
        ("Excel University", set()),
        ("Using Excel Academy materials", set()),
        ("No experience with Microsoft Excel", set()),
        ("Never used Excel spreadsheets", set()),
        ("Learning project management", set()),
        ("Course: Project Management", set()),
        ("Seeking a project management role", set()),
        ("excel@example.org", set()),
        ("a@example.org " + "reports " * 70 + "Word, Excel, Outlook", {EXCEL}),
    ],
)
def test_skill_context(text, expected):
    registry = get_taxonomy_registry()
    db = {
        n.casefold(): SimpleNamespace(id=i, name=n, category="Other")
        for i, n in enumerate([EXCEL, PM])
    }
    _, body = separate_contact_and_content_lines("Rina Rao\n" + text)
    matches, _ = registry.extract_skills_and_qualifications(body, db)
    assert {m["name"] for m in matches} == expected
    assert all(m["proficiency_level"] is None for m in matches)
