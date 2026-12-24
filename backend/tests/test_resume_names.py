"""Header suggestions from fresh layouts and Experiment B regression cases."""

import pytest

from app.services.resume_parser import extract_profile_fields


@pytest.mark.parametrize(
    ("header", "first", "last"),
    [
        ("Candidate Beta", "Candidate", "Beta"),
        ("Dr. S. K. Menon", "S.", "K. Menon"),
        ("Full Name: Asha D\u2019Souza | Mobile: 9876543210", "Asha", "D\u2019Souza"),
        ("Resume\nName: Jean-Luc O'Neill", "Jean-Luc", "O'Neill"),
        ("नाम: रिया जोशी", "रिया", "जोशी"),
        ("శ్రీయ రెడ్డి", "శ్రీయ", "రెడ్డి"),
        ("शिवानी", "शिवानी", ""),
        ("姓名\uff1a周雨晴", "周雨晴", ""),
        ("N. Noor\nEducation\nName: Other Person", "N.", "Noor"),
        ("Áine Byrne", "Áine", "Byrne"),
    ],
)
def test_suggest_header_name(header, first, last):
    fields = extract_profile_fields(header + "\nuser@example.org\nSkills: Python", [])[0]
    assert (fields["first_name"], fields["last_name"]) == (first, last)
    assert fields["email"] == "user@example.org"


@pytest.mark.parametrize(
    "header",
    [
        "Risk Assessment",
        "Areas Of Interest",
        "Coimbatore Tamil Nadu",
        "Kochi Kerala",
        "Design Patterns",
        "API",
        "PERSON",
        "旅行\n刘畅\n求职意向",
        "Candidate",
        "References\n姓名: 王明",
        "कौशल",
        "个人信息",
        "References\nName: Rahul Das",
        "Skills\nName: Priya Sen",
        "Resume\n" + "Other\n" * 260 + "姓名\uff1a陈明",
        "Name: Jo--Ann Smith",
        "Name: Raj 2026",
        "Name: Software Engineer",
        "Name: A. B.",
        "Emergency Contact\nName: Asha Rao",
        "M Tech",
    ],
)
def test_reject_non_names(header):
    fields = extract_profile_fields(header + "\nuser@example.org", [])[0]
    assert fields["first_name"] is None and fields["last_name"] is None


def test_contact_card_after_pdf_columns():
    body = "2018-2022\n" * 20
    fields = extract_profile_fields(body + "姓名: 周明\nuser@example.org", [])[0]
    assert fields["first_name"] == "周明"
    assert fields["last_name"] == ""


@pytest.mark.parametrize(
    "section",
    [
        "Professional References\nName: Other Person",
        "Personal References:\n姓名: 周明",
        "Emergency Contact Details\nName: Sara Jones",
    ],
)
def test_reference_fields_cannot_replace_the_applicant(section):
    fields = extract_profile_fields("Asha Das\nuser@example.org\n" + section, [])[0]
    assert (fields["first_name"], fields["last_name"]) == ("Asha", "Das")


def test_applicant_name_is_kept_without_borrowing_a_reference_email():
    text = "Maya Roy\nReferences\nName: Someone Else\nuser@example.org\nSkills: Python"
    fields = extract_profile_fields(text, [])[0]
    assert (fields["first_name"], fields["last_name"]) == ("Maya", "Roy")
    assert fields["email"] is None
