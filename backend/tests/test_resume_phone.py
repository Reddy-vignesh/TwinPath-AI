"""Résumé phone selection and boundaries."""

import pytest

from app.services.resume_parser import extract_profile_fields


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("+91\u00a098765\u201143210", "+91 98765-43210"),
        ("99887\u202f76655", "99887 76655"),
        ("+86 138-1234-5678", "+86 138-1234-5678"),
        ("156 1234 5678", "156 1234 5678"),
        ("+44 7700 900123", "+44 7700 900123"),
        ("+1 (415) 555-0123", "+1 (415) 555-0123"),
    ],
)
def test_phone_formats(value, expected):
    assert extract_profile_fields("Mobile: " + value, [])[0]["phone"] == expected


@pytest.mark.parametrize(
    "text",
    [
        "Student ID: 2023123456",
        "Roll No: 9876543210",
        "Registration No. 123456789012",
        "Certificate ID: 99999 00000",
        "Order ID: 138-1234-5678",
        "https://example.org/id/1234567890",
        "9876543210@example.org",
        "9876543210.team@example.org",
        "www.example.org/9876543210",
        "AB1234567890XY",
        "2019-2022-2024",
        "90000\n11111",
        "Phone: 1234567890-1234567890",
        "CGPA 9.5/10 | 2020-2024",
    ],
)
def test_non_phone_numbers(text):
    assert extract_profile_fields(text, [])[0]["phone"] is None


def test_labeled_phone_takes_priority():
    text = "Ref 9988776655\nMobile: 98765 43210\nPhone: 98765 43211"
    assert extract_profile_fields(text, [])[0]["phone"] == "98765 43210"


def test_phone_script_boundaries():
    assert extract_profile_fields("手机号13812345678", [])[0]["phone"] == "13812345678"
    assert extract_profile_fields("+86-13812345678", [])[0]["phone"] == "+86-13812345678"
    assert extract_profile_fields("ABC13812345678", [])[0]["phone"] is None
