"""
SQLAlchemy Model for Email OTP Verifications.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import Boolean, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDMixin


def default_otp_expiry() -> datetime:
    return datetime.now(UTC) + timedelta(minutes=10)


class OTPVerification(Base, UUIDMixin, TimestampMixin):
    """
    Stores 6-digit OTP codes for email registration and password resets.
    """

    __tablename__ = "otp_verifications"

    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    otp_code: Mapped[str] = mapped_column(String(255), nullable=False)
    purpose: Mapped[str] = mapped_column(
        String(50), nullable=False, default="registration"
    )  # registration, password_reset
    is_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=default_otp_expiry, nullable=False
    )

    def is_valid(self) -> bool:
        from datetime import datetime

        now = datetime.now(UTC)
        expires_at = self.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        return not self.is_used and expires_at > now

    def __repr__(self) -> str:
        return (
            f"<OTPVerification email='{self.email}' purpose='{self.purpose}' used={self.is_used}>"
        )
