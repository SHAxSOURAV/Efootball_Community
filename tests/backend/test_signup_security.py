from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from src.app.module.auth import auth_service
from src.app.module.auth.auth_validation import Register
from src.util.enum import EnumUserRole


def test_register_schema_omits_and_strips_role() -> None:
    """Public signup schema allows optional name, requires consent, and strips role."""
    parsed = Register.model_validate(
        {
            "body": {
                "email": "Jane@Example.com",
                "role": "SUPER_ADMIN",
                "password": "StrongPassword123",
                "confirmPassword": "StrongPassword123",
                "acceptedTerms": True,
                "acceptedPrivacy": True,
                "termsVersion": "1.0.0",
                "privacyVersion": "1.0.0",
            }
        }
    )
    dumped = parsed.body.model_dump()
    assert "role" not in dumped
    assert dumped["name"] is None
    assert dumped["email"] == "jane@example.com"


@pytest.mark.asyncio
async def test_registration_forces_user_role_and_hashes_otp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Signup always assigns USER role, hashes OTP, logs consent, and emails after DB inserts."""
    created_auth_kwargs: dict[str, object] = {}
    consent_logs: list[object] = []
    events: list[str] = []

    class FakeAuth:
        def __init__(self, **kwargs: object) -> None:
            created_auth_kwargs.update(kwargs)
            self.id = "auth_123"

        async def insert(self) -> None:
            events.append("auth_insert")

        async def delete(self) -> None:
            events.append("auth_delete")

    class FakeUser:
        def __init__(self, **kwargs: object) -> None:
            self.kwargs = kwargs

        async def insert(self) -> None:
            events.append("user_insert")

    class FakeConsentLog:
        def __init__(self, **kwargs: object) -> None:
            self.kwargs = kwargs

        @staticmethod
        async def insert_many(docs: list[object]) -> None:
            consent_logs.extend(docs)
            events.append("consent_insert")

    monkeypatch.setattr(auth_service, "Auth", FakeAuth)
    monkeypatch.setattr(auth_service, "User", FakeUser)
    monkeypatch.setattr(auth_service, "UserConsentLog", FakeConsentLog)
    monkeypatch.setattr(
        auth_service,
        "validate_signup_email_guard",
        AsyncMock(return_value="jane@example.com"),
    )
    monkeypatch.setattr(
        auth_service.LegalService,
        "get_active_bundle",
        AsyncMock(
            return_value={
                "terms_and_conditions": {"version": "1.0.0"},
                "privacy_policy": {"version": "1.0.0"},
            }
        ),
    )
    monkeypatch.setattr(
        auth_service, "code_generator", lambda _mins=5: ("654321", 9999999999000.0)
    )
    monkeypatch.setattr(
        auth_service,
        "fire_and_forget",
        lambda coro: (events.append("email_dispatched"), coro.close()),
    )
    monkeypatch.setattr(
        auth_service.EmailHelpers,
        "send_activation_email",
        AsyncMock(),
    )
    monkeypatch.setattr(
        auth_service,
        "validate_signup_email_guard",
        AsyncMock(return_value="jane@example.com"),
    )

    result = await auth_service.registration_account(
        {
            "email": "jane@example.com",
            "role": "SUPER_ADMIN",
            "password": "StrongPassword123",
            "confirmPassword": "StrongPassword123",
            "acceptedTerms": True,
            "acceptedPrivacy": True,
            "termsVersion": "1.0.0",
            "privacyVersion": "1.0.0",
        }
    )

    assert result["isActive"] is False
    assert result["nextStep"] == "VERIFY_OTP"
    assert created_auth_kwargs["name"] == "jane"
    assert created_auth_kwargs["role"] == EnumUserRole.USER
    assert created_auth_kwargs["activationCode"] != "654321"
    assert created_auth_kwargs["activationCode"] == auth_service.hash_token("654321")
    assert len(consent_logs) == 2
    assert events == [
        "auth_insert",
        "user_insert",
        "consent_insert",
        "email_dispatched",
    ]


@pytest.mark.asyncio
async def test_registration_rejects_outdated_legal_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Signup returns 409 LEGAL_VERSION_OUTDATED when policy versions do not match active."""
    monkeypatch.setattr(
        auth_service,
        "validate_signup_email_guard",
        AsyncMock(return_value="jane@example.com"),
    )
    monkeypatch.setattr(
        auth_service.LegalService,
        "get_active_bundle",
        AsyncMock(
            return_value={
                "terms_and_conditions": {"version": "1.1.0"},
                "privacy_policy": {"version": "1.0.0"},
            }
        ),
    )
    with pytest.raises(auth_service.ApiError) as exc_info:
        await auth_service.registration_account(
            {
                "email": "jane@example.com",
                "password": "StrongPassword123",
                "confirmPassword": "StrongPassword123",
                "acceptedTerms": True,
                "acceptedPrivacy": True,
                "termsVersion": "1.0.0",
                "privacyVersion": "1.0.0",
            }
        )
    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "LEGAL_VERSION_OUTDATED"
    assert exc_info.value.details == {
        "latestTermsVersion": "1.1.0",
        "latestPrivacyVersion": "1.0.0",
    }


@pytest.mark.asyncio
async def test_signup_response_does_not_duplicate_message(
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Controller strips service message from data so it appears only once."""
    monkeypatch.setattr(
        auth_service.AuthService,
        "registration_account",
        AsyncMock(
            return_value={
                "isActive": False,
                "message": "Account created successfully. Please check your email",
            }
        ),
    )
    res = await async_client.post(
        "/api/v1/auth/sign-up",
        json={
            "name": "Sadim Hasan",
            "email": "x1@yopmail.com",
            "password": "Secure123",
            "confirmPassword": "Secure123",
            "acceptedTerms": True,
            "acceptedPrivacy": True,
            "termsVersion": "1.0.0",
            "privacyVersion": "1.0.0",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["message"] == "Account created successfully. Please check your email"
    assert body["data"] == {"isActive": False}
    assert "message" not in body["data"]


@pytest.mark.asyncio
async def test_resend_and_forgot_pass_prevent_email_enumeration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing emails must return silently instead of leaking account existence."""
    monkeypatch.setattr(
        auth_service.Auth,
        "is_auth_exist",
        AsyncMock(return_value=None),
    )
    fire_mock = MagicMock()
    monkeypatch.setattr(auth_service, "fire_and_forget", fire_mock)

    await auth_service.resend_activation_code({"email": "missing@example.com"})
    await auth_service.forgot_pass({"email": "missing@example.com"})

    assert fire_mock.call_count == 0


@pytest.mark.asyncio
async def test_error_response_excludes_stack(
    async_client: AsyncClient,
) -> None:
    """API error responses must never leak internal stack traces."""
    res = await async_client.post(
        "/api/v1/auth/sign-up",
        json={"name": "", "email": "not-an-email", "password": "123"},
    )
    assert res.status_code == 400
    body = res.json()
    assert body["success"] is False
    assert "stack" not in body


def test_otp_expiry_is_five_minutes() -> None:
    """All OTP generators default to 5 minutes and produce 6-digit numeric codes."""
    import time

    from src.util.code_generator import code_generator

    assert auth_service.OTP_EXPIRY_MINUTES == 5
    before_ms = time.time() * 1000
    code, expired_at = code_generator()
    assert len(code) == 6 and code.isdigit()
    delta_minutes = (expired_at - before_ms) / (60 * 1000)
    assert 4.9 <= delta_minutes <= 5.1


def test_email_templates_use_efootball_branding_and_escape_html() -> None:
    """Redesigned templates include Efootball logos, 5-min text, and HTML escaping."""
    from src.mail.account_status_email_temp import account_status_email_temp
    from src.mail.new_device_login_email_temp import new_device_login_email_temp
    from src.mail.otp_resend_temp import otp_resend_temp
    from src.mail.reset_pass_email_temp import reset_pass_email_temp
    from src.mail.sign_up_email_temp import sign_up_email_temp

    signup_html = sign_up_email_temp(
        {
            "user": "<script>alert(1)</script>",
            "activationCode": "123456",
            "activationCodeExpire": 5,
        }
    )
    assert "efootball-landscape" in signup_html
    assert "efootball-icon" in signup_html
    assert "5 minutes" in signup_html
    assert "<script>" not in signup_html
    assert "&lt;script&gt;" in signup_html
    assert "Mount Fuji" not in signup_html

    resend_html = otp_resend_temp({"user": "Sadim", "code": "654321", "expiresIn": 5})
    assert "654321" in resend_html and "5 minutes" in resend_html

    reset_html = reset_pass_email_temp(
        {"name": "Sadim", "verificationCode": "999888", "verificationCodeExpire": 5}
    )
    assert "999888" in reset_html and "5 minutes" in reset_html

    device_html = new_device_login_email_temp(
        {"name": "Sadim", "device": "Chrome", "ip": "1.2.3.4", "time": "Now"}
    )
    assert "Chrome" in device_html and "1.2.3.4" in device_html

    status_html = account_status_email_temp(
        {"name": "Sadim", "action": "BAN", "reason": "Spam"}
    )
    assert "Account Banned" in status_html and "Spam" in status_html


def test_auth_referral_code_index_uses_partial_filter_not_sparse() -> None:
    """Nullable referralCode unique index must use partialFilterExpression so null values don't collide."""
    from src.app.module.auth.auth_model import Auth

    ref_idx = next(
        idx
        for idx in Auth.Settings.indexes
        if idx.document["key"].get("referralCode") == 1
    )
    assert ref_idx.document.get("unique") is True
    assert ref_idx.document.get("sparse") is not True
    assert ref_idx.document.get("partialFilterExpression") == {
        "referralCode": {"$type": "string"}
    }


@pytest.mark.asyncio
async def test_registration_non_email_duplicate_key_raises_conflict(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DuplicateKeyError when email does not exist must raise 409 instead of claiming account is active."""
    from pymongo.errors import DuplicateKeyError

    from src.error.api_error import ApiError

    class FakeAuth:
        def __init__(self, **_kwargs: object) -> None:
            self.id = "auth_dup"

        async def insert(self) -> None:
            raise DuplicateKeyError("E11000 dup key")

    fake_collection = MagicMock()
    fake_collection.find_one = AsyncMock(return_value=None)
    FakeAuth.get_pymongo_collection = staticmethod(lambda: fake_collection)  # type: ignore[attr-defined]

    monkeypatch.setattr(auth_service, "Auth", FakeAuth)
    monkeypatch.setattr(
        auth_service,
        "validate_signup_email_guard",
        AsyncMock(return_value="newplayer@example.com"),
    )
    monkeypatch.setattr(
        auth_service.LegalService,
        "get_active_bundle",
        AsyncMock(
            return_value={
                "terms_and_conditions": {"version": "1.0.0"},
                "privacy_policy": {"version": "1.0.0"},
            }
        ),
    )

    with pytest.raises(ApiError) as exc_info:
        await auth_service.registration_account(
            {
                "email": "newplayer@example.com",
                "password": "StrongPassword123",
                "confirmPassword": "StrongPassword123",
                "acceptedTerms": True,
                "acceptedPrivacy": True,
                "termsVersion": "1.0.0",
                "privacyVersion": "1.0.0",
            }
        )
    assert exc_info.value.status_code == 409
    assert "Account active" not in exc_info.value.message


@pytest.mark.asyncio
async def test_login_unactivated_account_returns_activation_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Signing in to an unactivated account returns 400 with ACCOUNT_NOT_ACTIVATED."""
    fake_auth = MagicMock(
        id="auth_inactive",
        password="hashed_password",
        lockUntil=None,
        failedLoginAttempts=0,
        isBlocked=False,
        isDeleted=False,
        isActive=False,
    )
    monkeypatch.setattr(
        auth_service.Auth,
        "is_auth_exist",
        AsyncMock(return_value=fake_auth),
    )
    monkeypatch.setattr(
        auth_service.Auth,
        "is_password_matched",
        AsyncMock(return_value=True),
    )

    with pytest.raises(auth_service.ApiError) as exc_info:
        await auth_service.login_account(
            {"email": "kalu.01.zip@gmail.com", "password": "Secure123"}
        )

    assert exc_info.value.status_code == 400
    assert exc_info.value.code == "ACCOUNT_NOT_ACTIVATED"
    assert "activate your account" in exc_info.value.message.lower()


def test_register_rejects_full_name_over_24_chars() -> None:
    """Register schema permits <= 24 chars and rejects > 24 chars."""
    valid = Register.model_validate(
        {
            "body": {
                "name": "A" * 24,
                "email": "player@example.com",
                "password": "StrongPassword123",
                "confirmPassword": "StrongPassword123",
                "acceptedTerms": True,
                "acceptedPrivacy": True,
                "termsVersion": "1.0.0",
                "privacyVersion": "1.0.0",
            }
        }
    )
    assert valid.body.name == "A" * 24

    with pytest.raises(ValidationError):
        Register.model_validate(
            {
                "body": {
                    "name": "A" * 25,
                    "email": "player@example.com",
                    "password": "StrongPassword123",
                    "confirmPassword": "StrongPassword123",
                    "acceptedTerms": True,
                    "acceptedPrivacy": True,
                    "termsVersion": "1.0.0",
                    "privacyVersion": "1.0.0",
                }
            }
        )
