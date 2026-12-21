"""
PDF Resume Parser Endpoint.
Extracts text, links, academic history, and skill mentions from PDF resumes,
and returns structured data for the user to review and verify before saving to their Digital Twin.
"""

import io
import re
from typing import Any

import structlog
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.response import success_response
from app.core.security import TokenPayload, get_current_user
from app.db.session import get_db
from app.ml.taxonomy_registry import get_taxonomy_registry
from app.models.skill import Skill
from app.services.resume_parser import (
    extract_pdf_links,
    extract_profile_fields,
    extract_unmatched_skill_suggestions,
    separate_contact_and_content_lines,
)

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
        pdf_links = await run_in_threadpool(extract_pdf_links, contents)

        if not extracted_text.strip() and not pdf_links:
            raise HTTPException(
                status_code=400, detail="Could not extract readable text from PDF resume."
            )

        text_clean = extracted_text.strip()

        # -- 1-3. Extract Links (text + embedded PDF /URI), Identity & Multi-Entry Education --
        extracted_fields, education_entries, link_sources = extract_profile_fields(
            text_clean, pdf_links
        )

        # Separate contact/header lines and mask URLs/emails before matching skills
        _, skill_text = separate_contact_and_content_lines(text_clean)

        # ── 4. Match Taxonomy Skills (Shared Registry) ──────────────────
        registry = get_taxonomy_registry()
        result = await db.execute(select(Skill))
        all_skills = result.scalars().all()
        db_by_name = {s.name.casefold(): s for s in all_skills}
        matched_skills_data, extracted_qualifications = registry.extract_skills_and_qualifications(
            skill_text, db_by_name
        )
        unmatched_skill_suggestions = extract_unmatched_skill_suggestions(
            skill_text, matched_skills_data, extracted_qualifications, registry
        )

        logger.info(
            "Resume Parsed For Verification",
            user_id=str(current_user.sub),
            matched_skills_count=len(matched_skills_data),
            unmatched_suggestions_count=len(unmatched_skill_suggestions),
            education_entries_count=len(education_entries),
            extracted_qualifications_count=len(extracted_qualifications),
            has_github=bool(extracted_fields["github_url"]),
            has_linkedin=bool(extracted_fields["linkedin_url"]),
        )

        return success_response(
            data={
                "extracted_fields": extracted_fields,
                "education_entries": education_entries,
                "link_sources": link_sources,
                "matched_skills": matched_skills_data,
                "matched_count": len(matched_skills_data),
                "unmatched_skill_suggestions": unmatched_skill_suggestions,
                "extracted_qualifications": extracted_qualifications,
                "warnings": [
                    "Extraction is unverified. Confirm each field and skill before saving.",
                    "Explicit GPA scales are normalized to 10; scores without a scale are omitted.",
                    "Percentages are preserved on a 100-point scale and never converted to CGPA.",
                    "Embedded PDF hyperlinks are validated as HTTP/HTTPS only and never visited.",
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
