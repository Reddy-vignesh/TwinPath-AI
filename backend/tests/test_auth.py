"""Exercise actual HTTP authentication with isolated data and stubbed providers."""

import pytest
from sqlalchemy import select

from app.api.v1.endpoints import auth
from app.config import get_settings
from app.models.user import User

BASE = "/api/v1/auth/"
EMAIL = "stage2@gmail.com"
PASSWORD = "Testing!123"
ACCOUNT = {"email": EMAIL, "password": PASSWORD, "first_name": "Test", "last_name": "User"}


def bearer(response):
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


@pytest.fixture
def mailbox(monkeypatch):
    codes = []
    monkeypatch.setattr(get_settings(), "brevo_api_key", "stub")
    monkeypatch.setattr(auth, "send_email", lambda email, code, purpose: codes.append(code))
    return codes


async def signup(client, mailbox):
    sent = await client.post(BASE + "send-otp", json={"email": EMAIL})
    assert sent.status_code == 200 and mailbox[-1] not in sent.text
    result = await client.post(BASE + "register", json={**ACCOUNT, "otp_code": mailbox[-1]})
    assert result.status_code == 201, result.text
    assert "refresh_token" not in result.text and "HttpOnly" in result.headers["set-cookie"]
    return result


async def test_registration_and_recovery(client, mailbox):
    missing = await client.post(BASE + "register", json=ACCOUNT)
    assert missing.status_code == 422 and PASSWORD not in missing.text
    registered = await signup(client, mailbox)
    headers = bearer(registered)
    assert (await client.get(BASE + "me", headers=headers)).json()["data"]["email_verified"]
    body = {"email": EMAIL, "new_password": "Different!456", "otp_code": mailbox[-1]}
    assert (await client.post(BASE + "reset-password", json=body)).status_code == 400
    await client.post(BASE + "send-otp", json={"email": EMAIL, "purpose": "password_reset"})
    body["otp_code"] = mailbox[-1]
    assert (await client.post(BASE + "reset-password", json=body)).status_code == 200
    assert (await client.post(BASE + "reset-password", json=body)).status_code == 400
    assert (await client.get(BASE + "me", headers=headers)).status_code == 401
    assert (await client.post(BASE + "refresh")).status_code == 401
    login = {"email": EMAIL.upper(), "password": body["new_password"]}
    assert (await client.post(BASE + "login", json=login)).status_code == 200


async def test_replay_revokes_replacement(client):
    first = await client.post(BASE + "guest", json={"name": "Tester"})
    old = client.cookies["refresh_token"]
    rotated = await client.post(BASE + "refresh")
    assert rotated.status_code == 200
    assert (await client.get(BASE + "me", headers=bearer(first))).status_code == 401
    replay = await client.post(BASE + "refresh", json={"refresh_token": old})
    assert replay.status_code == 401
    assert (await client.post(BASE + "refresh")).status_code == 401
    assert (await client.get(BASE + "me", headers=bearer(rotated))).status_code == 401


async def test_logout_and_origin(client):
    guest = await client.post(BASE + "guest", json={"name": "Tester"})
    bad = await client.post(BASE + "logout", headers={"Origin": "https://attacker.onrender.com"})
    assert bad.status_code == 403
    assert (await client.post(BASE + "logout")).status_code == 200
    assert "refresh_token" not in client.cookies
    assert (await client.get(BASE + "me", headers=bearer(guest))).status_code == 401


async def test_live_account_status_and_role(client, db_session):
    guest = await client.post(BASE + "guest", json={"name": "Tester"})
    user = await db_session.scalar(select(User))
    user.role = "admin"
    await db_session.commit()
    assert (await client.get(BASE + "me", headers=bearer(guest))).json()["data"]["role"] == "admin"
    user.is_active = False
    await db_session.commit()
    assert (await client.get(BASE + "me", headers=bearer(guest))).status_code == 401
    assert (await client.post(BASE + "refresh")).status_code == 401


async def test_google_requires_verified_identity(client, monkeypatch):
    payload = {"credential": "google_oauth_token_verified"}
    assert (await client.post(BASE + "google", json={**payload, "email": EMAIL})).status_code == 422
    assert (await client.post(BASE + "google", json=payload)).status_code == 401
    claims = {"sub": "123", "email": EMAIL, "aud": "wrong", "email_verified": True}
    monkeypatch.setattr(auth, "verify_google", lambda *_: claims)
    assert (await client.post(BASE + "google", json=payload)).status_code == 401
    claims.update(aud=get_settings().google_client_id, email_verified=False)
    assert (await client.post(BASE + "google", json=payload)).status_code == 401
    claims.update(email_verified=True)
    assert (await client.post(BASE + "google", json=payload)).status_code == 200


async def test_demo_isolation(client):
    login = {"email": "demo@decisiontwin.ai", "password": "anything"}
    assert (await client.post(BASE + "login", json=login)).status_code == 401
    one = await client.post(BASE + "demo")
    two = await client.post(BASE + "demo")
    assert one.json()["data"]["user"]["id"] != two.json()["data"]["user"]["id"]


async def test_reset_throttle(client):
    body = {"email": EMAIL, "new_password": PASSWORD, "otp_code": "012345"}
    for _ in range(5):
        assert (await client.post(BASE + "reset-password", json=body)).status_code == 400
    assert (await client.post(BASE + "reset-password", json=body)).status_code == 429


async def test_delivery_failure(client, monkeypatch, mailbox):
    def fail(*args):
        raise OSError("provider failed")

    monkeypatch.setattr(auth, "send_email", fail)
    result = await client.post(BASE + "send-otp", json={"email": EMAIL})
    assert result.status_code == 503 and "provider failed" not in result.text


async def test_code_replacement_and_dispatch_limit(client, mailbox, monkeypatch):
    sequence = iter([123456, 234567, 345678])
    monkeypatch.setattr(auth.secrets, "randbelow", lambda _: next(sequence))
    for _ in range(3):
        assert (await client.post(BASE + "send-otp", json={"email": EMAIL})).status_code == 200
    assert (await client.post(BASE + "send-otp", json={"email": EMAIL})).status_code == 429
    stale = await client.post(BASE + "register", json={**ACCOUNT, "otp_code": mailbox[0]})
    assert stale.status_code == 400


def test_auth_migration_on_disposable_database(tmp_path):
    import importlib.util
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine, inspect

    path = Path(__file__).resolve().parents[1] / "alembic/versions/2026_12_08_auth_limits.py"
    spec = importlib.util.spec_from_file_location("auth_revision", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        module.op = Operations(MigrationContext.configure(conn))
        module.upgrade()
        assert {"auth_limits", "otp_verifications"} <= set(inspect(conn).get_table_names())
        module.downgrade()
        assert inspect(conn).has_table("otp_verifications")
        module.upgrade()
        assert inspect(conn).has_table("auth_limits")
    engine.dispose()


async def test_admin_revocation_and_audit(client, db_session):
    student = await client.post(BASE + "guest", json={"name": "Student"})
    student_id = student.json()["data"]["user"]["id"]
    logs = "/api/v1/admin/audit-logs"
    assert (await client.get(logs, headers=bearer(student))).status_code == 403
    admin = await client.post(BASE + "guest", json={"name": "Operator"})
    operator = await db_session.scalar(select(User).where(User.first_name == "Operator"))
    operator_id = str(operator.id)
    operator.role = "admin"
    await db_session.commit()
    change = await client.patch(
        "/api/v1/admin/users/" + student_id, json={"is_active": False}, headers=bearer(admin)
    )
    assert change.status_code == 200
    audit = await client.get(logs, headers=bearer(admin))
    assert audit.json()["data"]["logs"][0]["details"] == {"is_active": False}
    assert (await client.get(BASE + "me", headers=bearer(student))).status_code == 401
    own = await client.patch(
        "/api/v1/admin/users/" + operator_id, json={"is_active": False}, headers=bearer(admin)
    )
    assert own.status_code == 403


async def test_feedback_rejects_revoked_credentials(client):
    guest = await client.post(BASE + "guest", json={"name": "Tester"})
    await client.post(BASE + "logout")
    result = await client.post(
        "/api/v1/feedback", json={"message": "hello"}, headers=bearer(guest)
    )
    assert result.status_code == 401


async def test_send_otp_skips_ineligible_state_without_dispatch(client, mailbox):
    missing_reset = await client.post(
        BASE + "send-otp", json={"email": EMAIL, "purpose": "password_reset"}
    )
    assert missing_reset.status_code == 200 and mailbox == []
    await signup(client, mailbox)
    mailbox.clear()
    duplicate_reg = await client.post(
        BASE + "send-otp", json={"email": EMAIL, "purpose": "registration"}
    )
    assert duplicate_reg.status_code == 200 and mailbox == []


def test_send_email_strips_brevo_key_and_handles_http_errors(monkeypatch):
    import httpx

    captured = {}

    class StubResponse:
        def __init__(self, status_code: int, text: str) -> None:
            self.status_code = status_code
            self.text = text
            self.is_success = 200 <= status_code < 300
            self.request = httpx.Request("POST", "https://api.brevo.com/v3/smtp/email")

        def raise_for_status(self) -> None:
            if not self.is_success:
                raise httpx.HTTPStatusError(
                    "error",
                    request=self.request,
                    response=httpx.Response(self.status_code, request=self.request),
                )

    class StubClient:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None, timeout=15):
            captured["headers"] = headers
            captured["json"] = json
            return StubResponse(captured.get("status", 201), captured.get("body", "{}"))

    settings = get_settings()
    monkeypatch.setattr(settings, "brevo_api_key", ' "xkeysib-test-token"\n')
    monkeypatch.setattr(settings, "smtp_from_email", " sender@gmail.com ")
    monkeypatch.setattr(httpx, "Client", StubClient)
    auth.send_email("student@gmail.com", "123456", "registration")
    assert captured["headers"]["api-key"] == "xkeysib-test-token"
    assert captured["json"]["sender"]["email"] == "sender@gmail.com"
    captured["status"] = 401
    captured["body"] = '{"code":"unauthorized","message":"Key not found"}'
    with pytest.raises(RuntimeError, match="Email delivery failed"):
        auth.send_email("student@gmail.com", "123456", "registration")


async def test_admin_role_filter_validation(client, db_session):
    headers = bearer(await client.post(BASE + "guest", json={"name": "Tester"}))
    url = "/api/v1/admin/users"
    assert (await client.get(url, headers=headers)).status_code == 403
    user = await db_session.scalar(select(User))
    user.role = "admin"
    await db_session.commit()
    assert (await client.get(url + "?role=invalid", headers=headers)).status_code == 422
    for query in ("sort_by=metadata", "sort_order=random"):
        assert (await client.get(url + "?" + query, headers=headers)).status_code == 422
    assert (await client.get(url + "?role=admin", headers=headers)).status_code == 200


async def test_name_patch_strips_and_rejects_blank(client):
    headers = bearer(await client.post(BASE + "guest", json={"name": "Tester"}))
    for field in ("first_name", "last_name"):
        response = await client.patch(BASE + "me", headers=headers, json={field: "   "})
        assert response.status_code == 422
    response = await client.patch(BASE + "me", headers=headers, json={"first_name": "  Alex  "})
    assert response.status_code == 200
    assert (await client.get(BASE + "me", headers=headers)).json()["data"]["first_name"] == "Alex"


async def test_blank_feedback_envelope(client):
    response = await client.post("/api/v1/feedback", json={"message": "   "})
    assert response.status_code == 400
    assert response.json()["success"] is False
    assert response.json()["message"] == "Message cannot be empty"


@pytest.mark.parametrize("extra", [{"website_url": "filled"}, {"email": "reject@mailinator.com"}])
async def test_registration_rejects_invalid_sources(client, extra):
    assert (await client.post(BASE + "register", json={**ACCOUNT, **extra})).status_code == 422
