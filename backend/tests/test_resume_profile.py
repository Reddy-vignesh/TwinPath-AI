import io

import pytest
from pypdf import PdfWriter
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.v1.endpoints import resume
from app.schemas.profile import ProfileCreate, ProfileUpdate
from app.models.skill import Skill


@pytest.mark.parametrize("payload", [
    {"graduation_year": 100}, {"bio": "x" * 10000},
    {"github_url": "javascript:alert(1)"}, {"portfolio_url": "data:text/html,test"},
    {"coding_profiles": [{"platform": "X", "url": "file:///secret"}]},
    {"years_in_org": -1}, {"current_ctc_lpa": float("inf")}, {"unknown_field": "lost"},
])
def test_profile_create_update_constraints_match(payload):
    for schema in [ProfileCreate, ProfileUpdate]:
        with pytest.raises(ValidationError):
            schema(**payload)


def test_pdf_parser_rejects_malformed_encrypted_and_excess_pages():
    with pytest.raises(HTTPException) as failure:
        resume.extract_pdf_text(b"%PDF-invalid-private-document")
    assert failure.value.status_code == 400
    assert "private-document" not in failure.value.detail
    for pages, password, status in [(1, "secret", 400), (21, None, 413)]:
        writer = PdfWriter()
        for _ in range(pages):
            writer.add_blank_page(width=200, height=200)
        if password:
            writer.encrypt(password)
        stream = io.BytesIO()
        writer.write(stream)
        with pytest.raises(HTTPException) as failure:
            resume.extract_pdf_text(stream.getvalue())
        assert failure.value.status_code == status


async def guest_headers(client):
    response = await client.post("/api/v1/auth/guest", json={"name": "Review"})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


async def test_resume_only_suggests_and_handles_symbols_scales(client, db_session, monkeypatch):
    headers = await guest_headers(client)
    for name in ["C", "C++", "C#", "Python"]:
        db_session.add(Skill(name=name, category="programming_language"))
    await db_session.commit()
    monkeypatch.setattr(resume, "extract_pdf_text", lambda _: "Alex Person\nB.Tech 2019\nM.Tech\nGPA: 3.6/4\nGraduation: 2026\nC++ C# Python\nhttps://www.github.com/alex")
    result = await client.post("/api/v1/profiles/upload-resume", headers=headers,
                               files={"file": ("resume.pdf", b"%PDF-test", "application/pdf")})
    assert result.status_code == 200, result.text
    data = result.json()["data"]
    assert data["extracted_fields"]["highest_degree"] == "M.Tech"
    assert data["extracted_fields"]["current_cgpa"] == 9
    assert data["extracted_fields"]["graduation_year"] == 2026
    assert data["extracted_fields"]["portfolio_url"] is None
    assert {s["name"] for s in data["matched_skills"]} == {"C++", "C#", "Python"}
    assert all(s["proficiency_level"] is None for s in data["matched_skills"])
    assert (await client.get("/api/v1/skills", headers=headers)).json()["data"] == []
    monkeypatch.setattr(resume, "extract_pdf_text", lambda _: "Alex Person\nWork 2020\nGPA: 3.6")
    result = await client.post("/api/v1/profiles/upload-resume", headers=headers,
                               files={"file": ("resume.pdf", b"%PDF-test", "application/pdf")})
    fields = result.json()["data"]["extracted_fields"]
    assert fields["education_level"] is fields["graduation_year"] is fields["current_cgpa"] is None
    result = await client.post("/api/v1/profiles/upload-resume", headers=headers,
                               files={"file": ("resume.pdf", b"%PDF-" + b"x" * resume.MAX_FILE_SIZE, "application/pdf")})
    assert result.status_code == 413


async def test_profile_roundtrip_duplicate_skills_export_and_erase(client):
    headers = await guest_headers(client)
    payload = {"coding_profiles": [{"platform": "Code", "url": "https://example.com/me"}],
               "company_type": "Startup", "education_level": "Postgraduate",
               "preferred_job_location": "Remote", "location": "Pune",
               "career_stage": "Professional", "current_ctc_lpa": 12.5,
               "years_in_org": 2, "preferred_team_size": "Small"}
    result = await client.patch("/api/v1/profiles", json=payload, headers=headers)
    assert result.status_code == 200, result.text
    await client.patch("/api/v1/profiles", json={"bio": "Updated"}, headers=headers)
    loaded = (await client.get("/api/v1/profiles", headers=headers)).json()["data"]
    assert all(loaded[k] == v for k, v in payload.items())
    skill = {"skill_name": "Python", "proficiency_level": 7, "application_contexts": ["Academic"], "source": "Self-reported"}
    result = await client.post("/api/v1/skills", json=skill, headers=headers)
    assert result.status_code == 201, result.text
    assert result.json()["data"]["application_contexts"] == ["Academic"]
    duplicate = await client.post("/api/v1/skills", json={**skill, "proficiency_level": 1}, headers=headers)
    assert duplicate.status_code == 409
    stored = (await client.get("/api/v1/skills", headers=headers)).json()["data"][0]
    assert stored["proficiency_level"] == 7 and not stored["is_primary"]
    export = await client.get("/api/v1/profiles/export-data", headers=headers)
    assert export.status_code == 200, export.text
    assert export.json()["data"]["calibrated_skills"][0]["verified"] is False
    assert "academic_records" in export.json()["data"]
    erased = await client.delete("/api/v1/profiles/erase-data", headers=headers)
    assert erased.status_code == 200, erased.text
    assert (await client.get("/api/v1/profiles", headers=headers)).status_code == 404
    export = await client.get("/api/v1/profiles/export-data", headers=headers)
    assert export.status_code == 200 and export.json()["data"]["student_profile"] is None


def test_indian_phone_grouping_and_boundaries():
    from app.services.resume_parser import extract_profile_fields

    for phone in ("+91 90000 11111", "+91-98765-43210", "90000 11111", "415-555-0123"):
        assert extract_profile_fields("Phone: " + phone, [])[0]["phone"] == phone
    for text in ("90000\\n11111", "1234567890123456"):
        assert extract_profile_fields(text, [])[0]["phone"] is None
