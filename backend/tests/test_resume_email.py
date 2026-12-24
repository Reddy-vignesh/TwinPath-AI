"""Applicant email suggestions for resume review."""

import pytest

from app.services.resume_parser import extract_profile_fields

EMAIL = "asha.k+jobs@example.org"
OTHER = "manager@example.net"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Email: " + EMAIL, EMAIL),
        ("Email <" + EMAIL + ">.", EMAIL),
        ("mailto:" + EMAIL, EMAIL),
        ("Phone /" + EMAIL, EMAIL),
        ("Email\uff1a" + EMAIL, EMAIL),
        ("o'neil@example.co.in", "o'neil@example.co.in"),
        ("a%b@example.org", "a%b@example.org"),
        ("References available upon request\n" + EMAIL, EMAIL),
        (EMAIL + "\nProfessional References\n" + OTHER, EMAIL),
        ("https://example.org/" + OTHER + "\n" + EMAIL, EMAIL),
        ("Contact | Recruiter: " + OTHER + "\nEmail: " + EMAIL, EMAIL),
        ("bad..address@example.org\n" + EMAIL, EMAIL),
        ("a" * 65 + "@example.org\n" + EMAIL, EMAIL),
    ],
)
def test_applicant_email(text, expected):
    assert extract_profile_fields(text, [])[0]["email"] == expected


@pytest.mark.parametrize(
    "text",
    [
        "Personal References:\n" + OTHER,
        "Academic Reference\n" + OTHER,
        "- Referee: " + OTHER,
        "Emergency Contacts\nEmail: " + OTHER,
        "推荐人\n" + OTHER,
        "https://example.org/?to=" + OTHER,
        "github.com/" + OTHER,
        "x@y@example.org",
        "a@example..org",
        "a@-lab.org",
        "a@example.org2",
        "a@example.org@other.net",
        ".a@example.org",
        "a@my_org.com",
        "asha @example.org",
    ],
)
def test_reject_third_party_or_invalid_email(text):
    assert extract_profile_fields(text, [])[0]["email"] is None


@pytest.mark.parametrize("label", ["HR:", "Supervisor email:", "Mentor contact:", "Recruiter:"])
def test_skip_third_party_address(label):
    line = f"{label} {OTHER}"
    assert extract_profile_fields(line, [])[0]["email"] is None
    assert extract_profile_fields(f"{line}\nPersonal email: {EMAIL}", [])[0]["email"] == EMAIL


@pytest.mark.parametrize("label", ["Reference ID", "Reference No.", "Reference Number"])
def test_reference_identifier_is_not_a_referee_section(label):
    assert extract_profile_fields(f"{label}: AB123\n{EMAIL}", [])[0]["email"] == EMAIL


@pytest.mark.parametrize("suffix", ["27 岁", "20 years", "123456789", "1234-5678-9012"])
def test_pdf_column_join_after_email(suffix):
    assert extract_profile_fields(EMAIL + suffix, [])[0]["email"] == EMAIL
