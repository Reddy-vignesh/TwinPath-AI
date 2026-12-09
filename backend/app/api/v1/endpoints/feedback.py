"""
API Endpoint for Feedback & Bug Reports.
"""

from typing import Any
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.exceptions import UnauthorizedException
from app.core.security import get_current_user
from app.db.session import get_db
from app.models.feedback import FeedbackReport
from app.models.user import User

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/feedback", tags=["Feedback"])


class FeedbackCreateRequest(BaseModel):
    report_type: str = "feedback"  # feedback, bug_report, feature_request
    category: str | None = "general"
    rating: int | None = 5
    message: str
    email: str | None = None
    page_url: str | None = None


@router.post("", status_code=status.HTTP_201_CREATED)
async def submit_feedback(
    body: FeedbackCreateRequest,
    db: AsyncSession = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict[str, Any]:
    """
    Submit user feedback, bug report, or feature request.
    Stores in Supabase database and logs entry for email notification.
    """
    if not body.message or len(body.message.strip()) == 0:
        raise HTTPException(status_code=400, detail="Message cannot be empty")

    user_email = body.email
    user_id = None

    if authorization is not None:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise UnauthorizedException(message="Invalid credentials.")
        current = await get_current_user(
            HTTPAuthorizationCredentials(scheme=scheme, credentials=token), get_settings(), db
        )
        user_id = UUID(current.sub)
        user = await db.get(User, user_id)
        if user is None:
            raise UnauthorizedException(message="User no longer exists.")
        user_email = user.email

    if not user_email:
        user_email = "Guest User"

    report = FeedbackReport(
        user_id=user_id,
        user_email=user_email,
        report_type=body.report_type,
        category=body.category,
        rating=body.rating,
        message=body.message,
        page_url=body.page_url,
    )

    db.add(report)
    await db.commit()
    await db.refresh(report)

    logger.info(
        "Feedback submitted",
        report_id=str(report.id),
        type=body.report_type,
        user_email=user_email,
    )

    return {
        "success": True,
        "message": "Thank you! Your feedback has been received and saved.",
        "data": {
            "report_id": str(report.id),
            "type": report.report_type,
            "created_at": report.created_at.isoformat() if report.created_at else None,
        },
    }
