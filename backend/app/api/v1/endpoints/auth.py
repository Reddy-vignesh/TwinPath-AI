"""
Decision Twin AI — Authentication Endpoints.

Handles user registration, login, token refresh, logout,
and current user retrieval.

All endpoints return consistent response envelopes.
"""

from __future__ import annotations

import hmac
import secrets
import ssl
from datetime import UTC, datetime
from typing import Any

import jwt
import structlog
from fastapi import APIRouter, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.core.bot_protection import verify_bot_shield
from app.core.disposable_email import is_disposable_email
from app.core.exceptions import (
    BadRequestException,
    ServiceUnavailableException,
    UnauthorizedException,
)
from app.core.response import success_response
from app.core.security import TokenPayload, get_current_user, hash_password
from app.db.session import get_db
from app.models.auth_limit import AuthLimit
from app.models.otp import OTPVerification
from app.repositories.user_repository import RefreshTokenRepository, UserRepository
from app.schemas.auth import (
    GuestLoginRequest,
    LoginRequest,
    RefreshTokenRequest,
    RegisterRequest,
    ResetPasswordRequest,
    SendOTPRequest,
)
from app.schemas.google_auth import GoogleLoginRequest
from app.schemas.user import UserRead, UserUpdate
from app.services.auth_limits import reserve
from app.services.auth_service import AuthService


def _set_refresh_cookie(response: Response, refresh_token: str, is_production: bool) -> None:
    """Sets a secure httpOnly cookie for the long-lived refresh token (Option C: Zero Cons)."""
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=is_production,
        samesite="none" if is_production else "lax",
        max_age=get_settings().refresh_token_expire_days * 86400,
        path="/api/v1/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    """Clears the refresh token httpOnly cookie upon logout."""
    response.delete_cookie(
        key="refresh_token",
        path="/api/v1/auth",
        httponly=True,
        secure=get_settings().is_production,
        samesite="none" if get_settings().is_production else "lax",
    )


_google_keys = jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs", timeout=6)


def verify_google(credential: str, client_id: str) -> dict[str, Any]:
    key = _google_keys.get_signing_key_from_jwt(credential)
    return jwt.decode(
        credential,
        key.key,
        algorithms=["RS256"],
        audience=client_id,
        issuer=["https://accounts.google.com", "accounts.google.com"],
        options={"require": ["exp", "iat", "sub", "email", "aud", "iss"]},
    )


logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _get_auth_service(
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthService:
    """Dependency injection for AuthService."""
    user_repo = UserRepository(session)
    refresh_token_repo = RefreshTokenRepository(session)
    return AuthService(user_repo, refresh_token_repo, settings)


@router.post(
    "/google",
    summary="Google 1-Click OAuth Sign-In",
    description="Authenticate or register user via Google OAuth ID token.",
    status_code=200,
)
async def google_login(
    payload: GoogleLoginRequest,
    response: Response,
    settings: Settings = Depends(get_settings),
    auth_service: AuthService = Depends(_get_auth_service),
) -> dict[str, Any]:
    try:
        claims = await run_in_threadpool(
            verify_google, payload.credential, settings.google_client_id
        )
    except (jwt.PyJWTError, ValueError, OSError):
        raise UnauthorizedException(message="Google sign-in could not be verified.") from None
    email = str(claims.get("email", "")).strip().lower()
    if (
        claims.get("email_verified") is not True
        or not claims.get("sub")
        or claims.get("aud") != settings.google_client_id
        or not email
        or not (email.endswith("@gmail.com") or claims.get("hd"))
    ):
        raise UnauthorizedException(message="Use email verification for this address.")
    user = await auth_service._user_repo.get_by_email(email)
    if user:
        if not user.is_active:
            raise UnauthorizedException(message="Sign-in unavailable.")
        if not user.email_verified:
            # A legacy unverified registration may have been created by someone else.
            user.hashed_password = "!"
            user.email_verified = True
            await auth_service.logout_all(str(user.id))
        token_response = await auth_service._generate_token_pair(user)
    else:
        token_response = await auth_service.register(
            email=email,
            password=secrets.token_urlsafe(36),
            first_name=str(claims.get("given_name") or "Google")[:50],
            last_name=str(claims.get("family_name") or "User")[:50],
        )
    _set_refresh_cookie(response, token_response.refresh_token, settings.is_production)

    return success_response(
        data=token_response.model_dump(exclude={"refresh_token"}),
        message="Google OAuth login successful.",
    )


@router.post(
    "/register",
    summary="Register a new user",
    description="Create a new user account and return JWT tokens.",
    status_code=201,
)
async def register(
    request: Request,
    payload: RegisterRequest,
    response: Response,
    settings: Settings = Depends(get_settings),
    auth_service: AuthService = Depends(_get_auth_service),
) -> dict[str, Any]:
    """Register a new user and return an access/refresh token pair."""
    await verify_bot_shield(request, payload.model_dump())

    # Block disposable/temporary email addresses
    if await run_in_threadpool(is_disposable_email, payload.email):
        raise BadRequestException(
            message="Temporary or disposable email addresses are not allowed. "
            "Please use a permanent email address (e.g. Gmail, Outlook, or your institution email)."
        )
    await consume_code(
        auth_service._user_repo.session, payload.email, "registration", payload.otp_code
    )
    token_response = await auth_service.register(
        email=payload.email,
        password=payload.password,
        first_name=payload.first_name,
        last_name=payload.last_name,
    )
    _set_refresh_cookie(response, token_response.refresh_token, settings.is_production)
    return success_response(
        data=token_response.model_dump(exclude={"refresh_token"}),
        message="Registration successful.",
    )


@router.post(
    "/login",
    summary="Login",
    description="Authenticate with email and password. Returns JWT tokens.",
)
async def login(
    request: Request,
    payload: LoginRequest,
    response: Response,
    settings: Settings = Depends(get_settings),
    auth_service: AuthService = Depends(_get_auth_service),
) -> dict[str, Any]:
    """Authenticate user credentials and return tokens."""
    await verify_bot_shield(request, payload.model_dump())

    # Direct routing for Showcase Demo account credentials
    token_response = await auth_service.login(
        email=payload.email,
        password=payload.password,
    )
    _set_refresh_cookie(response, token_response.refresh_token, settings.is_production)
    return success_response(
        data=token_response.model_dump(exclude={"refresh_token"}),
        message="Login successful.",
    )


@router.post(
    "/guest",
    summary="Login as Guest",
    description="Authenticate a guest user with only a display name.",
)
async def guest_login(
    payload: GuestLoginRequest,
    response: Response,
    settings: Settings = Depends(get_settings),
    auth_service: AuthService = Depends(_get_auth_service),
) -> dict[str, Any]:
    """Create a guest user account and return JWT tokens."""
    token_response = await auth_service.guest_login(name=payload.name)
    _set_refresh_cookie(response, token_response.refresh_token, settings.is_production)
    return success_response(
        data=token_response.model_dump(exclude={"refresh_token"}),
        message="Guest login successful.",
    )


@router.post(
    "/demo",
    summary="Login to Showcase Demo Twin",
    description="Instantly authenticate into the pre-loaded 95% complete showcase twin profile.",
)
async def showcase_demo_login(
    response: Response,
    settings: Settings = Depends(get_settings),
    auth_service: AuthService = Depends(_get_auth_service),
) -> dict[str, Any]:
    """1-Click login to the pre-loaded Showcase Demo Twin profile."""
    token_response = await auth_service.showcase_demo_login()
    _set_refresh_cookie(response, token_response.refresh_token, settings.is_production)
    return success_response(
        data=token_response.model_dump(exclude={"refresh_token"}),
        message="Showcase Demo Twin login successful.",
    )


@router.post(
    "/refresh",
    summary="Refresh access token",
    description=(
        "Exchange a valid refresh token (from body or httpOnly cookie) " "for a new token pair."
    ),
)
async def refresh_token(
    request: Request,
    response: Response,
    payload: RefreshTokenRequest | None = None,
    settings: Settings = Depends(get_settings),
    auth_service: AuthService = Depends(_get_auth_service),
) -> dict[str, Any]:
    """Refresh the access token using a valid refresh token from JSON body or httpOnly cookie."""
    raw_token = (
        payload.refresh_token if payload and payload.refresh_token else None
    ) or request.cookies.get("refresh_token")
    if not raw_token:
        raise UnauthorizedException(message="Refresh token is required.")

    token_response = await auth_service.refresh(
        refresh_token=raw_token,
    )
    _set_refresh_cookie(response, token_response.refresh_token, settings.is_production)
    return success_response(
        data=token_response.model_dump(exclude={"refresh_token"}),
        message="Token refreshed successfully.",
    )


@router.post(
    "/logout",
    summary="Logout",
    description="Revoke the refresh token to end the session and clear cookies.",
)
async def logout(
    request: Request,
    response: Response,
    payload: RefreshTokenRequest | None = None,
    auth_service: AuthService = Depends(_get_auth_service),
) -> dict[str, Any]:
    """Logout by revoking the refresh token and clearing the httpOnly cookie."""
    raw_token = (
        payload.refresh_token if payload and payload.refresh_token else None
    ) or request.cookies.get("refresh_token")
    if raw_token:
        await auth_service.logout(refresh_token=raw_token)
    _clear_refresh_cookie(response)
    return success_response(
        data=None,
        message="Logged out successfully.",
    )


@router.get(
    "/me",
    summary="Get current user",
    description="Retrieve the authenticated user's profile information.",
)
async def get_me(
    current_user: TokenPayload = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Return the currently authenticated user's data."""
    user_repo = UserRepository(session)
    import uuid

    user = await user_repo.get_by_id(uuid.UUID(current_user.sub))
    if user is None:
        from app.core.exceptions import NotFoundException

        raise NotFoundException(message="User not found.")

    user_data = UserRead.model_validate(user)
    return success_response(
        data=user_data.model_dump(mode="json"),
        message="User retrieved successfully.",
    )


@router.patch(
    "/me",
    summary="Update current user",
    description="Update the authenticated user's name or personal attributes.",
)
async def update_me(
    payload: UserUpdate,
    current_user: TokenPayload = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Update first and last name for current user."""
    user_repo = UserRepository(session)
    import uuid

    user = await user_repo.get_by_id(uuid.UUID(current_user.sub))
    if user is None:
        from app.core.exceptions import NotFoundException

        raise NotFoundException(message="User not found.")

    if payload.first_name is not None:
        user.first_name = payload.first_name.strip()
    if payload.last_name is not None:
        user.last_name = payload.last_name.strip()

    await session.commit()
    await session.refresh(user)

    user_data = UserRead.model_validate(user)
    return success_response(
        data=user_data.model_dump(mode="json"),
        message="User details updated successfully.",
    )


def hash_otp(email: str, purpose: str, code: str) -> str:
    return hmac.digest(
        get_settings().jwt_secret_key.encode(), f"{purpose}:{email}:{code}".encode(), "sha256"
    ).hex()


async def consume_code(session: AsyncSession, email: str, purpose: str, code: str) -> None:
    key = await reserve(session, "verify:" + purpose, email, 5, 600)
    result = await session.execute(
        update(OTPVerification)
        .where(
            OTPVerification.email == email,
            OTPVerification.purpose == purpose,
            OTPVerification.otp_code == hash_otp(email, purpose, code),
            OTPVerification.is_used.is_(False),
            OTPVerification.expires_at > datetime.now(UTC),
        )
        .values(is_used=True)
        .returning(OTPVerification.id)
        .execution_options(synchronize_session="fetch")
    )
    if result.first() is None:
        raise BadRequestException(message="Invalid or expired verification code.")
    await session.execute(delete(AuthLimit).where(AuthLimit.key == key))


def _clean_secret(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = value.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {'"', "'"}:
        cleaned = cleaned[1:-1].strip()
    return cleaned or None


def send_email(email_to: str, otp_code: str, purpose: str) -> None:
    """Sends OTP code to the recipient email address via Brevo API or SMTP."""
    import smtplib
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText

    import httpx

    from app.config import get_settings

    settings = get_settings()

    sender_email = (
        _clean_secret(settings.smtp_from_email)
        or _clean_secret(settings.smtp_user)
        or "noreply@twinpath.com"
    )
    subject = "TwinPath AI - Your Verification Code"

    if purpose == "password_reset":
        body_text = (
            f"Hello,\n\nYou requested a password reset. Your 6-digit code is: {otp_code}"
            "\n\nThis code expires in 10 minutes.\n\nBest regards,\nTwinPath AI Team"
        )
    else:
        body_text = (
            f"Welcome to TwinPath AI!\n\nYour 6-digit email verification code is: {otp_code}"
            "\n\nThis code expires in 10 minutes.\n\nBest regards,\nTwinPath AI Team"
        )

    # 1. Try Brevo API first (Bypasses SMTP port blocking)
    brevo_api_key = _clean_secret(settings.brevo_api_key)
    if brevo_api_key:
        url = "https://api.brevo.com/v3/smtp/email"
        headers = {
            "accept": "application/json",
            "api-key": brevo_api_key,
            "content-type": "application/json",
        }
        payload = {
            "sender": {"name": "TwinPath AI", "email": sender_email},
            "to": [{"email": email_to}],
            "subject": subject,
            "textContent": body_text,
        }

        try:
            with httpx.Client() as client:
                response = client.post(url, headers=headers, json=payload, timeout=15)
                if not response.is_success:
                    logger.error(
                        "Failed to send email via Brevo API",
                        status_code=response.status_code,
                        detail=response.text[:300],
                        sender=sender_email,
                        email=email_to,
                    )
                    response.raise_for_status()
            logger.info("Brevo API Email sent successfully", email=email_to, sender=sender_email)
            return
        except Exception as e:
            if not isinstance(e, httpx.HTTPStatusError):
                logger.error("Failed to send email via Brevo API", error=str(e), email=email_to)
            raise RuntimeError("Email delivery failed") from e

    # 2. Fallback to SMTP if no Brevo API key is provided
    if not settings.smtp_user or not settings.smtp_password:
        raise RuntimeError("Email delivery is not configured.")

    msg = MIMEMultipart()
    msg["From"] = sender_email
    msg["To"] = email_to
    msg["Subject"] = subject
    msg.attach(MIMEText(body_text, "plain"))

    try:
        if settings.smtp_port == 465:
            with smtplib.SMTP_SSL(
                settings.smtp_host, 465, timeout=15, context=ssl.create_default_context()
            ) as server:
                server.login(settings.smtp_user, settings.smtp_password)
                server.sendmail(sender_email, email_to, msg.as_string())
        else:
            try:
                with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
                    server.starttls(context=ssl.create_default_context())
                    server.login(settings.smtp_user, settings.smtp_password)
                    server.sendmail(sender_email, email_to, msg.as_string())
            except Exception:
                with smtplib.SMTP_SSL(
                    settings.smtp_host, 465, timeout=15, context=ssl.create_default_context()
                ) as server:
                    server.login(settings.smtp_user, settings.smtp_password)
                    server.sendmail(sender_email, email_to, msg.as_string())
        logger.info("SMTP Email sent successfully", email=email_to)
    except Exception as e:
        logger.error("Failed to send SMTP email", error=str(e), email=email_to)
        raise e


@router.post("/send-otp")
async def send_otp(
    payload: SendOTPRequest, session: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    email, purpose = payload.email.lower(), payload.purpose
    key = await reserve(session, "send", email, 3, 300)
    if purpose == "registration" and await run_in_threadpool(is_disposable_email, email):
        raise BadRequestException(message="Please use a permanent email address.")
    response = success_response(data=None, message="If eligible, you will receive a code.")
    settings = get_settings()
    if not (
        _clean_secret(settings.brevo_api_key)
        or (_clean_secret(settings.smtp_user) and _clean_secret(settings.smtp_password))
    ):
        raise ServiceUnavailableException(message="Email verification is unavailable.")
    exists = await UserRepository(session).email_exists(email)
    if exists != (purpose == "password_reset"):
        logger.info(
            "OTP dispatch skipped for ineligible account state",
            purpose=purpose,
            reason="already_registered" if exists else "account_not_found",
        )
        return response
    code = f"{secrets.randbelow(1000000):06d}"
    # Serialize resends for the same mailbox across workers.
    await session.execute(
        update(AuthLimit).where(AuthLimit.key == key).values(until=AuthLimit.until)
    )
    await session.execute(
        delete(OTPVerification).where(
            OTPVerification.email == email, OTPVerification.purpose == purpose
        )
    )
    session.add(
        OTPVerification(email=email, purpose=purpose, otp_code=hash_otp(email, purpose, code))
    )
    await session.flush()
    try:
        await run_in_threadpool(send_email, email, code, purpose)
    except Exception:
        raise ServiceUnavailableException(message="Email delivery failed. Please retry.") from None
    return response


@router.post("/reset-password")
async def reset_password(
    payload: ResetPasswordRequest, session: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    email = payload.email.lower()
    await consume_code(session, email, "password_reset", payload.otp_code)
    user = await UserRepository(session).get_by_email(email)
    if not user or not user.is_active:
        raise BadRequestException(message="Invalid or expired verification code.")
    user.hashed_password = await run_in_threadpool(hash_password, payload.new_password)
    user.email_verified = True
    await RefreshTokenRepository(session).revoke_all_for_user(user.id)
    return success_response(data=None, message="Password reset. Please sign in again.")


@router.delete("/me", summary="Delete user account", status_code=200)
async def delete_account(
    response: Response,
    current_user: TokenPayload = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Permanently delete the authenticated user account and all associated data."""
    import uuid

    from app.core.exceptions import NotFoundException
    from app.repositories.user_repository import UserRepository

    user_repo = UserRepository(session)
    user = await user_repo.get_by_id(uuid.UUID(current_user.sub))
    if not user:
        raise NotFoundException(message="User account not found.")

    await RefreshTokenRepository(session).revoke_all_for_user(user.id)
    await user_repo.delete(user)
    _clear_refresh_cookie(response)
    await session.commit()
    logger.info("User Account Deleted", user_id=current_user.sub)

    return success_response(
        data=None,
        message="Account permanently deleted.",
    )
