"""
PDF Resume Parser Endpoint.
Extracts text, links, academic history, and skill mentions from PDF resumes,
and returns structured data for the user to review and verify before saving to their Digital Twin.
"""

import io
import re
from typing import Any
from urllib.parse import urlsplit

import structlog
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.response import success_response
from app.core.security import TokenPayload, get_current_user
from app.db.session import get_db
from app.models.skill import Skill

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/profiles/upload-resume", tags=["Resume Parser"])


MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_PAGES = 20
MAX_TEXT = 200_000


def extract_pdf_text(contents: bytes) -> str:
    """Bound ordinary resume workloads and keep PDF work off the event loop."""
    try:
        reader = PdfReader(io.BytesIO(contents))
        if reader.is_encrypted:
            raise HTTPException(400, "Password-protected PDFs are not supported.")
        if len(reader.pages) > MAX_PAGES:
            raise HTTPException(413, "Resume must contain at most 20 pages.")
        chunks = []
        total = 0
        for page in reader.pages:
            content = page.get_contents()
            if content is not None and len(content.get_data()) > 5 * 1024 * 1024:
                raise HTTPException(413, "PDF page content is too complex.")
            text = page.extract_text() or ""
            total += len(text)
            if total > MAX_TEXT:
                raise HTTPException(413, "Resume contains too much text.")
            chunks.append(text)
        return "\n".join(chunks)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            400, "Unable to read PDF. Upload an unencrypted text-based PDF."
        ) from None


@router.post("", status_code=status.HTTP_200_OK)
async def upload_resume(
    file: UploadFile = File(...),
    current_user: TokenPayload = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Parse an uploaded PDF resume, extract links, academics, bio, and matching skills.
    Returns structured data for the user to verify, edit, and save freely.
    """
    # 1. Extension Check & Filename Sanitization
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        await file.close()
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    sanitized_name = re.sub(r"[^a-zA-Z0-9_.-]", "_", file.filename)

    try:
        contents = await file.read(MAX_FILE_SIZE + 1)

        # 2. Maximum File Size Limit (10MB ceiling)
        if len(contents) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=413,
                detail="File too large. Maximum allowed size is 10MB.",
            )

        # 3. Magic-Byte Header Verification (must start with %PDF-)
        if not contents.startswith(b"%PDF-"):
            logger.warning(
                "invalid_pdf_magic_bytes_detected", filename=sanitized_name, size=len(contents)
            )
            raise HTTPException(
                status_code=400,
                detail="Invalid file content. The uploaded file is not a valid PDF document.",
            )

        extracted_text = await run_in_threadpool(extract_pdf_text, contents)

        if not extracted_text.strip():
            raise HTTPException(
                status_code=400, detail="Could not extract readable text from PDF resume."
            )

        text_clean = extracted_text.strip()
        lines = [line.strip() for line in text_clean.split("\n") if line.strip()]

        # ── 1. Extract Links (GitHub, LinkedIn, Portfolio) ─────────────────
        github_match = re.search(
            r"(?:https?://)?(?:www\.)?github\.com/([a-zA-Z0-9_\-]+)", text_clean, re.IGNORECASE
        )
        github_url = f"https://github.com/{github_match.group(1)}" if github_match else None

        linkedin_match = re.search(
            r"(?:https?://)?(?:www\.)?linkedin\.com/in/([a-zA-Z0-9_\-%]+)",
            text_clean,
            re.IGNORECASE,
        )
        linkedin_url = (
            f"https://linkedin.com/in/{linkedin_match.group(1)}" if linkedin_match else None
        )

        portfolio_url = None
        for candidate in re.findall(r"https?://[^\s<>]+", text_clean, re.IGNORECASE):
            candidate = candidate.rstrip(".,;)")
            host = (urlsplit(candidate).hostname or "").lower().removeprefix("www.")
            if host and not any(
                host == blocked or host.endswith("." + blocked)
                for blocked in ["github.com", "linkedin.com", "google.com", "gmail.com"]
            ):
                portfolio_url = candidate
                break

        # ── 2. Extract Personal Info ──────────────────────────────────────
        email_match = re.search(r"[\w\.-]+@[\w\.-]+\.[a-zA-Z]{2,}", text_clean)
        extracted_email = email_match.group(0) if email_match else None

        phone_match = re.search(
            r"(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}", text_clean
        )
        extracted_phone = phone_match.group(0) if phone_match else None

        # Try to infer name from first line if it looks like a person's name
        extracted_first_name = None
        extracted_last_name = None
        if lines:
            first_line = lines[0]
            words = first_line.split()
            if 1 <= len(words) <= 4 and not any(
                w in first_line.lower()
                for w in ["resume", "curriculum", "page", "email", "phone", "http"]
            ):
                extracted_first_name = words[0]
                extracted_last_name = " ".join(words[1:]) if len(words) > 1 else ""

        # ── 3. Extract Academic Profile ───────────────────────────────────
        # Degree identification
        highest_degree = None
        degree_patterns = [
            (
                (
                    "\\b(b\\.?tech(?:nology)?|b\\.?e\\.?|bachelor of technology|bachelor "
                    "of engineering)\\b"
                ),
                "B.Tech",
                "Undergraduate",
            ),
            (r"\b(b\.?sc|bachelor of science)\b", "B.Sc", "Undergraduate"),
            (r"\b(bca|bachelor of computer applications)\b", "BCA", "Undergraduate"),
            (r"\b(bba|bachelor of business administration)\b", "BBA", "Undergraduate"),
            (
                r"\b(m\.?tech(?:nology)?|m\.?e\.?|master of technology|master of engineering)\b",
                "M.Tech",
                "Postgraduate",
            ),
            (r"\b(mca|master of computer applications)\b", "MCA", "Postgraduate"),
            (r"\b(mba|master of business administration)\b", "MBA", "Postgraduate"),
            (r"\b(m\.?sc|master of science)\b", "M.Sc", "Postgraduate"),
            (r"\b(ph\.?d|doctor of philosophy)\b", "Ph.D", "PhD"),
            (r"\b(diploma)\b", "Polytechnic Diploma", "Diploma"),
        ]

        education_level = None
        degree_rank = {"Diploma": 1, "Undergraduate": 2, "Postgraduate": 3, "PhD": 4}
        degree_patterns.sort(key=lambda item: degree_rank[item[2]], reverse=True)
        for pattern, deg_name, lvl in degree_patterns:
            if re.search(pattern, text_clean, re.IGNORECASE):
                highest_degree = deg_name
                education_level = lvl
                break

        # Major extraction
        major = None
        major_patterns = [
            (r"\bcomputer science(?: and engineering)?\b", "Computer Science and Engineering"),
            (r"\bdata science\b", "Data Science & Analytics"),
            (r"\bartificial intelligence\b", "Artificial Intelligence & Machine Learning"),
            (r"\binformation technology\b", "Information Technology"),
            (r"\belectronics(?: and communication)?\b", "Electronics & Communication Engineering"),
            (r"\belectrical(?: and electronics)?\b", "Electrical & Electronics Engineering"),
            (r"\bmechanical engineering\b", "Mechanical Engineering"),
        ]
        for pattern, maj_name in major_patterns:
            if re.search(pattern, text_clean, re.IGNORECASE):
                major = maj_name
                break

        # CGPA extraction
        cgpa = None
        cgpa_match = re.search(
            r"\b(?:cgpa|gpa)[:\s]*([0-9]+(?:\.[0-9]+)?)\s*/\s*(10|4)(?![\d.])",
            text_clean,
            re.IGNORECASE,
        )
        if cgpa_match:
            val, scale = map(float, cgpa_match.groups())
            if 0 <= val <= scale:
                cgpa = round(val / scale * 10, 2)

        # Avoid turning an arbitrary employment/start date into graduation year.
        grad_year = None
        year_match = re.search(
            r"\b(?:graduation|graduated|expected graduation)\s*[:\-]?\s*(20\d{2})\b",
            text_clean,
            re.IGNORECASE,
        )
        if year_match:
            grad_year = int(year_match.group(1))

        # ── 4. Match Taxonomy Skills ──────────────────────────────────────
        result = await db.execute(select(Skill))
        all_skills = result.scalars().all()

        extracted_text_lower = text_clean.lower()
        matched_skills_data: list[dict[str, Any]] = []

        for skill in all_skills:
            pattern = r"(?<![\w+#])" + re.escape(skill.name.lower()) + r"(?![\w+#])"
            if re.search(pattern, extracted_text_lower):
                matched_skills_data.append(
                    {
                        "skill_id": str(skill.id),
                        "name": skill.name,
                        "category": skill.category,
                        "proficiency_level": None,  # A mention is not proficiency evidence
                        "source": "Resume mention (unverified)",
                    }
                )

        logger.info(
            "Resume Parsed For Verification",
            user_id=str(current_user.sub),
            matched_skills_count=len(matched_skills_data),
            has_github=bool(github_url),
            has_linkedin=bool(linkedin_url),
        )

        return success_response(
            data={
                "extracted_fields": {
                    "first_name": extracted_first_name,
                    "last_name": extracted_last_name,
                    "email": extracted_email,
                    "phone": extracted_phone,
                    "github_url": github_url,
                    "linkedin_url": linkedin_url,
                    "portfolio_url": portfolio_url,
                    "education_level": education_level,
                    "highest_degree": highest_degree,
                    "current_major": major,
                    "current_cgpa": cgpa,
                    "graduation_year": grad_year,
                },
                "matched_skills": matched_skills_data,
                "matched_count": len(matched_skills_data),
                "warnings": [
                    "Extraction is unverified. Confirm each field and skill before saving.",
                    "Explicit GPA scales are normalized to 10; scores without a scale are omitted.",
                ],
            },
            message=(
                f"Resume parsed! Found {len(matched_skills_data)} skill mentions. "
                "Review and verify all suggestions before saving."
            ),
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Resume parse error", error_type=type(e).__name__)
        raise HTTPException(
            status_code=500, detail="Unable to process resume. Please try again."
        ) from None
    finally:
        await file.close()
