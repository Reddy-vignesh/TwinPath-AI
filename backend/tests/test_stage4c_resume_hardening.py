"""Stage 4C regression tests for resume parsing, PDF links, education, and CS catalog."""

from __future__ import annotations

import io
from types import SimpleNamespace

import pytest
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
    StreamObject,
    TextStringObject,
)
from sqlalchemy import select

from app.db.catalog import (
    build_seed_manifest_chunks,
    reconstruct_seed_manifest,
    seed_skills,
    seed_skills_with_report,
)
from app.ml.taxonomy_registry import get_taxonomy_registry
from app.models.skill import Skill
from app.services.resume_parser import (
    extract_education_entries,
    extract_pdf_links,
    separate_contact_and_content_lines,
    validate_safe_link_url,
)


def _make_pdf_bytes(text: str, uris: list[str] | None = None) -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
    )
    ops = ["BT", "/F1 9 Tf", "36 760 Td", "11 TL"]
    for idx, line in enumerate(text.split("\n")):
        safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        ops.append(f"({safe}) Tj" if idx == 0 else f"T* ({safe}) Tj")
    ops.append("ET")
    stream = StreamObject()
    stream._data = "\n".join(ops).encode("latin-1")
    page[NameObject("/Contents")] = writer._add_object(stream)
    if uris:
        annots = ArrayObject()
        for i, uri in enumerate(uris):
            annot = DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Annot"),
                    NameObject("/Subtype"): NameObject("/Link"),
                    NameObject("/Rect"): ArrayObject(
                        [
                            FloatObject(36),
                            FloatObject(740 - i * 14),
                            FloatObject(240),
                            FloatObject(752 - i * 14),
                        ]
                    ),
                    NameObject("/Border"): ArrayObject(
                        [NumberObject(0), NumberObject(0), NumberObject(0)]
                    ),
                    NameObject("/A"): DictionaryObject(
                        {
                            NameObject("/S"): NameObject("/URI"),
                            NameObject("/URI"): TextStringObject(uri),
                        }
                    ),
                }
            )
            annots.append(writer._add_object(annot))
        page[NameObject("/Annots")] = annots
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


async def _guest_headers(client) -> dict[str, str]:
    resp = await client.post("/api/v1/auth/guest", json={"name": "Stage4C Test"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": "Bearer " + resp.json()["data"]["access_token"]}


@pytest.mark.parametrize(
    ("text", "forbidden"),
    [
        ("A. C. Example\nstudent@example.edu | +91 90000 11111", {"C"}),
        ("C. Kumar\nc.kumar@example.com\nhttps://github.com/c-dev", {"C", "GitHub"}),
        ("Section C lead, Vitamin C study, Grade C review, USB-C hub, C.V.", {"C"}),
        ("Visited Washington D.C. and met C.E.O. of R&D team.", {"C", "R"}),
        ("Ready to Go ahead and Go build a strong research career.", {"Go", "Research"}),
        ("Technical Skills: C++, C#, CSS, JavaScript", {"C"}),
        (
            "Used Microsoft Word and OS-level thoughts in general essay.",
            {"OS", "Operating Systems"},
        ),
    ],
)
def test_ambiguous_initials_and_prose_never_trigger_false_skills(
    text: str, forbidden: set[str]
) -> None:
    reg = get_taxonomy_registry()
    db_map = {
        c.name.casefold(): SimpleNamespace(
            id=f"00000000-0000-4000-8000-{i:012d}", name=c.name, category=c.category
        )
        for i, c in enumerate(reg.snapshot.concepts, 1)
        if not c.components
    }
    _, content = separate_contact_and_content_lines(text)
    matched, _ = reg.extract_skills_and_qualifications(content, db_map)
    names = {m["name"] for m in matched}
    assert names.isdisjoint(
        forbidden
    ), f"Unexpected false positives: {names & forbidden} in {text!r}"


def test_legitimate_c_csharp_go_r_os_dbms_and_excerpts_match() -> None:
    reg = get_taxonomy_registry()
    db_map = {
        c.name.casefold(): SimpleNamespace(
            id=f"00000000-0000-4000-8000-{i:012d}", name=c.name, category=c.category
        )
        for i, c in enumerate(reg.snapshot.concepts, 1)
        if not c.components
    }
    text = (
        "Technical Skills: C, C++, C#, Go, R, OS, DBMS, ER Diagrams, VS Code, GitHub\n"
        "Built an embedded kernel scheduler in C using pointers on Linux."
    )
    matched, _ = reg.extract_skills_and_qualifications(text, db_map)
    by_name = {m["name"]: m for m in matched}
    for expected in [
        "C",
        "C++",
        "C#",
        "Go",
        "R",
        "Operating Systems",
        "Database Management Systems",
        "Entity-Relationship Modeling",
        "VS Code",
        "GitHub",
        "Linux",
    ]:
        assert expected in by_name, f"Missing {expected}"
        assert by_name[expected]["source_excerpt"]
        assert by_name[expected]["proficiency_level"] is None


def test_pdf_link_extraction_and_safe_url_validation() -> None:
    assert validate_safe_link_url("javascript:alert(1)") is None
    assert validate_safe_link_url("file:///etc/passwd") is None
    assert validate_safe_link_url("https://user:pass@example.com") is None
    assert validate_safe_link_url("https://github.com/anon-dev") == "https://github.com/anon-dev"
    pdf = _make_pdf_bytes(
        "A. C. Demo\nEDUCATION\nApex Institute of Science and Technology",
        [
            "https://github.com/anon-dev",
            "https://www.linkedin.com/in/anon-dev",
            "javascript:alert(1)",
            "file:///secret",
        ],
    )
    links = extract_pdf_links(pdf)
    assert links == [
        "https://github.com/anon-dev",
        "https://www.linkedin.com/in/anon-dev",
    ]


def test_multi_entry_education_distinguishes_cgpa_percentage_and_status() -> None:
    text = (
        "EDUCATION\n"
        "Apex Institute of Science and Technology\n"
        "B.Tech in Computer Science and Engineering | CGPA: 8.86/10 | 2023 - 2027 (Pursuing)\n"
        "Deccan Public School\n"
        "Class XII (CBSE) | 91.4% | 2023\n"
    )
    entries = extract_education_entries(text)
    assert len(entries) == 2
    ug, school = entries[0], entries[1]
    assert ug["institution"] == "Apex Institute of Science and Technology"
    assert ug["degree"] == "B.Tech"
    assert ug["major"] == "Computer Science and Engineering"
    assert ug["score_scale"] == 10.0
    assert ug["normalized_cgpa_10"] == 8.86
    assert ug["start_year"] == 2023 and ug["end_year"] == 2027
    assert ug["status"] == "pursuing"

    assert school["institution"] == "Deccan Public School"
    assert school["degree"] == "Class XII"
    assert school["score_value"] == 91.4
    assert school["score_scale"] == 100.0
    assert school["normalized_cgpa_10"] is None
    assert school["status"] == "completed"


async def test_upload_resume_endpoint_end_to_end_and_non_persistence(client, db_session) -> None:
    await seed_skills(db_session)
    await db_session.commit()
    headers = await _guest_headers(client)

    pdf = _make_pdf_bytes(
        "A. C. Example\n"
        "student@example.edu | +91 90000 12345\n"
        "EDUCATION\n"
        "Apex Institute of Science and Technology\n"
        "B.Tech in Computer Science and Engineering | CGPA: 8.86/10 | 2023 - 2027 (Pursuing)\n"
        "TECHNICAL SKILLS\n"
        "Languages: C, C++, Python, SQL\n"
        "Core CS: Operating Systems, DBMS, Computer Organization\n"
        "Tools: Git, GitHub, VS Code, MySQL, Linux\n"
        "Coursework Topics: CPU Scheduling, ER Diagrams, Pipelining, BFS, DFS, A* Search\n",
        ["https://github.com/anon-example", "https://www.linkedin.com/in/anon-example"],
    )

    resp = await client.post(
        "/api/v1/profiles/upload-resume",
        headers=headers,
        files={"file": ("anon_resume.pdf", pdf, "application/pdf")},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    ef = data["extracted_fields"]
    assert ef["github_url"] == "https://github.com/anon-example"
    assert ef["linkedin_url"] == "https://linkedin.com/in/anon-example"
    assert data["link_sources"]["github_url"] == "pdf_annotation"
    assert data["link_sources"]["linkedin_url"] == "pdf_annotation"
    assert ef["current_university"] == "Apex Institute of Science and Technology"
    assert ef["current_cgpa"] == 8.86
    assert ef["graduation_year"] == 2027
    assert ef.get("location") is None
    assert ef.get("career_goal_primary") is None

    skill_names = {s["name"] for s in data["matched_skills"]}
    for expected in [
        "C",
        "C++",
        "Python",
        "SQL",
        "Operating Systems",
        "Database Management Systems",
        "Computer Organization",
        "Git",
        "GitHub",
        "VS Code",
        "MySQL",
        "Linux",
        "Entity-Relationship Modeling",
    ]:
        assert expected in skill_names

    unmatched = {u["name"] for u in data["unmatched_skill_suggestions"]}
    assert {"CPU Scheduling", "Pipelining", "BFS", "DFS", "A* Search"}.issubset(unmatched)

    # Zero auto-saved skills or profile mutations
    saved_skills = (await client.get("/api/v1/skills", headers=headers)).json()["data"]
    assert saved_skills == []
    profile = (await client.get("/api/v1/profiles", headers=headers)).json()["data"]
    assert profile["github_url"] is None
    assert profile["current_university"] is None


async def test_stage4c_seed_delta_manifest_and_non_synonymous_relations(db_session) -> None:
    report = await seed_skills_with_report(db_session)
    await db_session.commit()
    summary, chunks = build_seed_manifest_chunks(report)
    rebuilt = reconstruct_seed_manifest(
        chunks,
        expected_manifest_id=summary["manifest_id"],
        expected_sha256=summary["manifest_sha256"],
    )
    assert len(rebuilt["inserted_skill_ids"]) == len(report["inserted_skill_ids"])

    reg = get_taxonomy_registry()
    # Non-synonymous CS relations must NEVER auto_credit
    for src, tgt in [
        ("GitHub", "Git"),
        ("CPU Scheduling", "Operating Systems"),
        ("Pipelining", "Computer Organization"),
        ("BFS", "Algorithms"),
        ("SQL Query Optimization", "SQL"),
    ]:
        matches = [r for r in reg.snapshot.relations if r.source == src and r.target == tgt]
        assert len(matches) == 1 and matches[0].auto_credit is False

    # Verify all 10 new Stage 4C skills are in DB
    all_names = {s.name for s in (await db_session.execute(select(Skill))).scalars().all()}
    for name in [
        "C#",
        "Computer Organization",
        "Database Management Systems",
        "Database Normalization",
        "Entity-Relationship Modeling",
        "GitHub",
        "Operating Systems",
        "Relational Data Modeling",
        "SQL Query Optimization",
        "VS Code",
    ]:
        assert name in all_names
