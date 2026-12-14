import asyncio
import hmac
from datetime import UTC, datetime, timedelta
from typing import Any

from pymongo.errors import DuplicateKeyError

from src.app.module.admin.admin_model import Admin
from src.app.module.auth.auth_model import (
    AUTH_PUBLIC_PROJECTION,
    Auth,
    hash_password,
)
from src.app.module.auth.auth_social_service import (
    apple_sign_in,
    google_sign_in,
)
from src.app.module.auth.session_service import SessionService
from src.app.module.auth.session_utils import hash_token
from src.app.module.legal.legal_model import LegalDocType, UserConsentLog
from src.app.module.legal.legal_service import LegalService
from src.app.module.referral.email_guard_service import validate_signup_email_guard
from src.app.module.referral.referral_service import (
    confirm_referral_if_eligible,
    ensure_user_referral_code,
    register_referral_on_signup,
)
from src.app.module.user.user_model import User
from src.config import config
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.code_generator import code_generator
from src.util.email_helpers import EmailHelpers
from src.util.enum import EnumUserRole
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.jwt_helpers import jwt_helpers
from src.util.logger import error_logger
from src.util.text_validators import reject_emojis
from src.util.validate_fields import validate_fields

MAX_OTP_ATTEMPTS = 5
OTP_EXPIRY_MINUTES = 5


def _now() -> datetime:
    return datetime.now(UTC)


def _expiry(expired_at_ms: float) -> datetime:
    return datetime.fromtimestamp(expired_at_ms / 1000, tz=UTC)


def _minutes_left(expire: datetime) -> int:
    return round((expire.timestamp() * 1000 - _now().timestamp() * 1000) / (60 * 1000))


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


async def invalidate_activation_code(email: str) -> None:
    await Auth.get_pymongo_collection().update_one(
        {"email": email},
        {
            "$unset": {
                "activationCode": "",
                "activationCodeExpire": "",
                "activationAttempts": "",
            }
        },
    )


async def invalidate_verification_code(email: str) -> None:
    await Auth.get_pymongo_collection().update_one(
        {"email": email},
        {
            "$unset": {
                "isVerified": "",
                "verificationCode": "",
                "verificationCodeExpire": "",
                "verificationAttempts": "",
            }
        },
    )


async def registration_account(
    payload: dict[str, Any], ip: str = "unknown", user_agent: str = ""
) -> dict[str, Any]:
    validate_fields(payload, ["password", "confirmPassword", "email"])

    # Always force USER on public self-registration; never trust client role input.
    role = EnumUserRole.USER
    email = payload["email"].strip().lower()
    canonical_email = await validate_signup_email_guard(email)
    raw_name = payload.get("name")
    if isinstance(raw_name, str) and raw_name.strip():
        cleaned_name = reject_emojis(raw_name.strip(), "Name")
        if len(cleaned_name) > 24:
            raise ApiError(status.BAD_REQUEST, "Full name must be at most 24 characters")
        name = cleaned_name
    else:
        name = (email.split("@")[0][:24].strip()) or "Player"
    referral_code = (
        str(payload["referralCode"]).strip().upper()
        if payload.get("referralCode")
        else None
    )
    device_id = (
        str(payload["deviceId"]).strip() if payload.get("deviceId") else None
    )
    password = payload["password"]
    confirm_password = payload["confirmPassword"]

    if password != confirm_password:
        raise ApiError(status.BAD_REQUEST, "Password and Confirm Password didn't match")

    if (
        payload.get("acceptedTerms") is not True
        or payload.get("acceptedPrivacy") is not True
    ):
        raise ApiError(
            status.BAD_REQUEST,
            "You must accept both Terms & Conditions and Privacy Policy",
        )

    bundle = await LegalService.get_active_bundle()
    active_terms_version = str(
        bundle[LegalDocType.TERMS_AND_CONDITIONS.value]["version"]
    )
    active_privacy_version = str(bundle[LegalDocType.PRIVACY_POLICY.value]["version"])

    req_terms_version = str(payload.get("termsVersion") or "").strip()
    req_privacy_version = str(payload.get("privacyVersion") or "").strip()
    if (
        req_terms_version != active_terms_version
        or req_privacy_version != active_privacy_version
    ):
        raise ApiError(
            status.CONFLICT,
            "Our policies were just updated. Please review and accept again.",
            code="LEGAL_VERSION_OUTDATED",
            details={
                "latestTermsVersion": active_terms_version,
                "latestPrivacyVersion": active_privacy_version,
            },
        )

    activation_code, expired_at = code_generator(OTP_EXPIRY_MINUTES)
    activation_code_expire = _expiry(expired_at)
    activation_code_hash = hash_token(activation_code)
    data = {
        "user": name,
        "activationCode": activation_code,
        "activationCodeExpire": OTP_EXPIRY_MINUTES,
    }

    now = _now()
    hashed_password = await asyncio.to_thread(hash_password, password)
    auth = Auth(
        role=role,
        name=name,
        email=email,
        password=hashed_password,
        activationCode=activation_code_hash,
        activationCodeExpire=activation_code_expire,
        acceptedTermsVersion=active_terms_version,
        acceptedTermsAt=now,
        acceptedPrivacyVersion=active_privacy_version,
        acceptedPrivacyAt=now,
        canonicalEmail=canonical_email,
        signupDeviceId=device_id,
        signupIp=ip,
    )
    try:
        await auth.insert()
    except DuplicateKeyError as exc:
        existing = await Auth.get_pymongo_collection().find_one(
            {"email": email},
            {"_id": 1, "isActive": 1, "isDeleted": 1},
        )
        if not existing:
            error_logger.error(
                f"Unexpected DuplicateKeyError during registration for {email}: {exc}"
            )
            raise ApiError(
                status.CONFLICT,
                "Registration conflict occurred. Please try again.",
            ) from exc

        is_active = bool(existing.get("isActive"))
        if existing.get("isDeleted"):
            return {
                "isActive": is_active,
                "message": "This account is deactivated. Sign in to restore your account.",
            }
        if not is_active:
            # Do not overwrite existing password prior to OTP verification (anti-hijack)
            await Auth.get_pymongo_collection().update_one(
                {"_id": existing["_id"]},
                {
                    "$set": {
                        "activationCode": activation_code_hash,
                        "activationCodeExpire": activation_code_expire,
                        "activationAttempts": 0,
                        "updatedAt": now,
                    }
                },
            )
            fire_and_forget(EmailHelpers.send_otp_resend_email(email, data))
            return {
                "isActive": False,
                "nextStep": "VERIFY_OTP",
                "message": "Account pending verification. A new activation code has been sent.",
            }

        return {
            "isActive": is_active,
            "message": "Account active. Please Login",
        }

    try:
        await User(authId=auth.id, name=name, email=email).insert()
        await UserConsentLog.insert_many(
            [
                UserConsentLog(
                    user_id=auth.id,
                    doc_type=LegalDocType.TERMS_AND_CONDITIONS,
                    version=active_terms_version,
                    accepted_at=now,
                    ip_address=ip,
                    user_agent=user_agent,
                ),
                UserConsentLog(
                    user_id=auth.id,
                    doc_type=LegalDocType.PRIVACY_POLICY,
                    version=active_privacy_version,
                    accepted_at=now,
                    ip_address=ip,
                    user_agent=user_agent,
                ),
            ]
        )
        if referral_code and auth.id is not None:
            await register_referral_on_signup(
                invitee_auth_oid=auth.id,
                referral_code=referral_code,
                canonical_email=canonical_email,
                device_id=device_id,
                ip_address=ip,
                user_agent=user_agent,
            )
    except Exception:
        if auth.id is not None:
            await User.get_pymongo_collection().delete_many({"authId": auth.id})
            await UserConsentLog.get_pymongo_collection().delete_many({"user_id": auth.id})
        await auth.delete()
        raise

    fire_and_forget(EmailHelpers.send_activation_email(email, data))

    return {
        "isActive": False,
        "nextStep": "VERIFY_OTP",
        "message": "Account created successfully. Please check your email",
    }


async def resend_activation_code(payload: dict[str, Any]) -> None:
    email = payload["email"].strip().lower()

    user = await Auth.is_auth_exist(email)
    if not user or user.isActive or getattr(user, "isDeleted", False):
        return

    activation_code, expired_at = code_generator(OTP_EXPIRY_MINUTES)
    activation_code_expire = _expiry(expired_at)
    data = {
        "user": user.name,
        "activationCode": activation_code,
        "activationCodeExpire": OTP_EXPIRY_MINUTES,
    }

    await Auth.get_pymongo_collection().update_one(
        {"_id": user.id},
        {
            "$set": {
                "activationCode": hash_token(activation_code),
                "activationCodeExpire": activation_code_expire,
                "activationAttempts": 0,
                "updatedAt": _now(),
            }
        },
    )

    fire_and_forget(EmailHelpers.send_otp_resend_email(email, data))


async def _account_detail(auth: Auth) -> dict[str, Any] | None:
    if auth.role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN):
        return await Admin.get_pymongo_collection().find_one({"authId": auth.id})
    return await User.get_pymongo_collection().find_one({"authId": auth.id})


def _issue_tokens(payload: dict[str, Any], refresh: bool = True) -> dict[str, str]:
    tokens = {
        "accessToken": jwt_helpers.create_token(
            payload, config.jwt.secret, config.jwt.expires_in
        )
    }
    if refresh:
        tokens["refreshToken"] = jwt_helpers.create_token(
            payload, config.jwt.refresh_secret, config.jwt.refresh_expires_in
        )
    return tokens


async def activate_account(
    payload: dict[str, Any], ip: str = "unknown", user_agent: str = ""
) -> dict[str, Any]:
    activation_code = payload["activationCode"]
    email = payload["email"].strip().lower()

    auth = await Auth.find_one({"email": email})
    if not auth:
        raise ApiError(status.NOT_FOUND, "User not found")
    if not auth.activationCode:
        raise ApiError(
            status.NOT_FOUND,
            "Activation code not found. Get a new activation code",
        )
    expire = _aware(auth.activationCodeExpire)
    if not expire or expire < _now():
        raise ApiError(
            status.BAD_REQUEST,
            "Activation code expired. Get a new activation code",
        )
    if (auth.activationAttempts or 0) >= MAX_OTP_ATTEMPTS:
        await invalidate_activation_code(email)
        raise ApiError(
            status.TOO_MANY_REQUESTS,
            "Too many attempts. Get a new activation code",
        )
    if not hmac.compare_digest(auth.activationCode, hash_token(str(activation_code))):
        await Auth.get_pymongo_collection().update_one(
            {"email": email}, {"$inc": {"activationAttempts": 1}}
        )
        raise ApiError(status.BAD_REQUEST, "Code didn't match!")

    await Auth.get_pymongo_collection().update_one(
        {"email": email},
        {
            "$set": {"isActive": True, "isVerified": True, "updatedAt": _now()},
            "$unset": {
                "activationCode": "",
                "activationCodeExpire": "",
                "activationAttempts": "",
            },
        },
    )

    if auth.id is not None:
        try:
            await ensure_user_referral_code(auth.id)
            await confirm_referral_if_eligible(auth.id, "verified")
        except Exception as exc:
            error_logger.error(f"Post-activation referral hook error: {exc}")

    if auth.role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN):
        raise ApiError(
            status.FORBIDDEN,
            "Admin accounts cannot sign in to the mobile app. Please use the admin dashboard.",
            code="ADMIN_APP_LOGIN_BLOCKED",
        )

    result = await _account_detail(auth)
    if not result:
        raise ApiError(status.NOT_FOUND, "Account detail not found")

    token_payload = {
        "authId": str(auth.id),
        "userId": str(result["_id"]),
        "email": email,
        "role": auth.role,
    }

    tokens, session = await SessionService.create_user_session(
        auth.id, result["_id"], ip=ip, user_agent=user_agent, base_payload=token_payload
    )
    return {**tokens, "sessionId": str(session.id)}


async def _authenticate_and_issue_session(
    payload: dict[str, Any],
    ip: str = "unknown",
    user_agent: str = "",
    *,
    allow_admin: bool = False,
    require_admin: bool = False,
) -> dict[str, Any]:
    email = payload["email"].strip().lower()
    password = payload["password"]
    now = _now()

    auth = await Auth.is_auth_exist(email)

    # 1. Check if account is temporarily locked
    if auth and auth.lockUntil:
        lock_until = _aware(auth.lockUntil)
        if lock_until and lock_until > now:
            remaining_seconds = int((lock_until - now).total_seconds())
            remaining_minutes = max(1, (remaining_seconds + 59) // 60)
            raise ApiError(
                status.FORBIDDEN,
                f"Account is temporarily locked due to multiple failed login attempts. Please try again after {remaining_minutes} minute(s) or reset your password.",
            )

    # 2. Check password validity
    is_password_valid = False
    if auth and auth.password:
        is_password_valid = await Auth.is_password_matched(password, auth.password)

    if not auth:
        raise ApiError(status.UNAUTHORIZED, "Invalid email or password")

    if not is_password_valid:
        failed_count = (auth.failedLoginAttempts or 0) + 1
        if failed_count >= 5:
            lock_until_time = now + timedelta(minutes=15)
            await Auth.get_pymongo_collection().update_one(
                {"_id": auth.id},
                {
                    "$set": {
                        "failedLoginAttempts": failed_count,
                        "lockUntil": lock_until_time,
                        "updatedAt": now,
                    }
                },
            )
            raise ApiError(
                status.FORBIDDEN,
                "Account has been temporarily locked for 15 minutes due to 5 consecutive failed login attempts. You can also reset your password to regain access.",
            )
        else:
            await Auth.get_pymongo_collection().update_one(
                {"_id": auth.id},
                {
                    "$set": {
                        "failedLoginAttempts": failed_count,
                        "updatedAt": now,
                    }
                },
            )
            remaining_attempts = 5 - failed_count
            raise ApiError(
                status.UNAUTHORIZED,
                f"Invalid email or password. You have {remaining_attempts} attempt(s) remaining before your account is temporarily locked.",
            )

    # 3. Successful password match - reset failed attempts and unlock state
    if (auth.failedLoginAttempts or 0) > 0 or auth.lockUntil is not None:
        await Auth.get_pymongo_collection().update_one(
            {"_id": auth.id},
            {
                "$set": {
                    "failedLoginAttempts": 0,
                    "lockUntil": None,
                    "updatedAt": now,
                }
            },
        )

    if auth.isBlocked:
        raise ApiError(status.FORBIDDEN, "You are blocked. Contact support")

    is_admin_role = auth.role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN)
    if require_admin and not is_admin_role:
        raise ApiError(
            status.FORBIDDEN,
            "Admin or Super Admin privileges are required.",
        )
    if not allow_admin and is_admin_role:
        raise ApiError(
            status.FORBIDDEN,
            "Admin accounts cannot sign in to the mobile app. Please use the admin dashboard.",
            code="ADMIN_APP_LOGIN_BLOCKED",
        )

    was_soft_deleted = bool(getattr(auth, "isDeleted", False))
    if was_soft_deleted:
        # Signing in cancels the scheduled 30-day deletion and reactivates account
        now = _now()
        await Auth.get_pymongo_collection().update_one(
            {"_id": auth.id},
            {
                "$set": {
                    "isDeleted": False,
                    "deletedAt": None,
                    "isActive": True,
                    "updatedAt": now,
                }
            },
        )
        await User.get_pymongo_collection().update_one(
            {"authId": auth.id},
            {"$set": {"isDeleted": False, "deletedAt": None, "updatedAt": now}},
        )
        await Admin.get_pymongo_collection().update_one(
            {"authId": auth.id},
            {"$set": {"isDeleted": False, "deletedAt": None, "updatedAt": now}},
        )
    elif not auth.isActive:
        raise ApiError(
            status.BAD_REQUEST,
            "Please activate your account then try to login",
            code="ACCOUNT_NOT_ACTIVATED",
        )

    result = await _account_detail(auth)
    if not result:
        raise ApiError(status.NOT_FOUND, "Account detail not found")

    token_payload = {
        "authId": str(auth.id),
        "userId": str(result["_id"]),
        "email": email,
        "role": auth.role,
    }

    tokens, session = await SessionService.create_user_session(
        auth.id, result["_id"], ip=ip, user_agent=user_agent, base_payload=token_payload
    )
    reconsent = await LegalService.check_user_reconsent(
        auth.acceptedTermsVersion, auth.acceptedPrivacyVersion
    )
    return {
        **tokens,
        "sessionId": str(session.id),
        "isSoftDeleted": was_soft_deleted,
        **reconsent,
    }


async def login_account(
    payload: dict[str, Any], ip: str = "unknown", user_agent: str = ""
) -> dict[str, Any]:
    return await _authenticate_and_issue_session(
        payload, ip=ip, user_agent=user_agent, allow_admin=False, require_admin=False
    )


async def admin_login_account(
    payload: dict[str, Any], ip: str = "unknown", user_agent: str = ""
) -> dict[str, Any]:
    return await _authenticate_and_issue_session(
        payload, ip=ip, user_agent=user_agent, allow_admin=True, require_admin=True
    )


async def forgot_pass(payload: dict[str, Any]) -> None:
    raw_email = payload.get("email")

    if not raw_email:
        raise ApiError(status.BAD_REQUEST, "Missing email")
    email = raw_email.strip().lower()

    user = await Auth.is_auth_exist(email)
    if not user or getattr(user, "isDeleted", False):
        return

    activation_code, expired_at = code_generator(OTP_EXPIRY_MINUTES)
    activation_code_expire = _expiry(expired_at)

    await Auth.get_pymongo_collection().update_one(
        {"_id": user.id},
        {
            "$set": {
                "verificationCode": hash_token(activation_code),
                "verificationCodeExpire": activation_code_expire,
                "verificationAttempts": 0,
                "updatedAt": _now(),
            }
        },
    )

    data = {
        "user": user.name,
        "verificationCode": activation_code,
        "verificationCodeExpire": OTP_EXPIRY_MINUTES,
    }

    fire_and_forget(EmailHelpers.send_reset_password_email(email, data))


async def forget_pass_otp_verify(payload: dict[str, Any]) -> Any:
    raw_email = payload.get("email")
    code = payload.get("code")

    if not raw_email:
        raise ApiError(status.BAD_REQUEST, "Missing email")
    email = raw_email.strip().lower()

    auth = await Auth.find_one({"email": email})
    if not auth:
        raise ApiError(status.NOT_FOUND, "Account does not exist!")
    if not auth.verificationCode:
        raise ApiError(
            status.NOT_FOUND,
            "No verification code. Get a new verification code",
        )
    expire = _aware(auth.verificationCodeExpire)
    if not expire or expire < _now():
        raise ApiError(
            status.BAD_REQUEST,
            "Verification code expired. Get a new verification code",
        )
    if (auth.verificationAttempts or 0) >= MAX_OTP_ATTEMPTS:
        await invalidate_verification_code(email)
        raise ApiError(
            status.TOO_MANY_REQUESTS,
            "Too many attempts. Get a new verification code",
        )
    if not hmac.compare_digest(auth.verificationCode, hash_token(str(code))):
        await Auth.get_pymongo_collection().update_one(
            {"email": email}, {"$inc": {"verificationAttempts": 1}}
        )
        raise ApiError(status.BAD_REQUEST, "Invalid verification code!")

    await Auth.get_pymongo_collection().update_one(
        {"email": auth.email},
        {
            "$set": {"isVerified": True, "updatedAt": _now()},
            "$unset": {"verificationCode": "", "verificationAttempts": ""},
        },
    )


async def reset_password(
    payload: dict[str, Any], ip: str = "unknown", user_agent: str = ""
) -> dict[str, Any]:
    email = payload["email"].strip().lower()
    new_password = payload.get("newPassword") or ""
    confirm_password = payload.get("confirmPassword") or ""
    is_skip = bool(payload.get("skip")) or (not new_password and not confirm_password)

    if not is_skip:
        if not new_password or not confirm_password:
            raise ApiError(
                status.BAD_REQUEST, "Password and confirm password are required"
            )
        if new_password != confirm_password:
            raise ApiError(status.BAD_REQUEST, "Passwords do not match")

    auth = await Auth.is_auth_exist(email)
    if not auth:
        raise ApiError(status.NOT_FOUND, "User not found!")
    if not auth.isVerified:
        raise ApiError(status.FORBIDDEN, "Please complete OTP verification")

    now = _now()
    unset_fields = {
        "isVerified": "",
        "verificationCode": "",
        "verificationCodeExpire": "",
        "verificationAttempts": "",
    }

    if is_skip:
        await Auth.get_pymongo_collection().update_one(
            {"email": email},
            {"$set": {"updatedAt": now}, "$unset": unset_fields},
        )
    else:
        hashed_password = await asyncio.to_thread(hash_pass, new_password)
        await Auth.get_pymongo_collection().update_one(
            {"email": email},
            {
                "$set": {
                    "password": hashed_password,
                    "passwordChangedAt": now,
                    "failedLoginAttempts": 0,
                    "lockUntil": None,
                    "updatedAt": now,
                },
                "$unset": unset_fields,
            },
        )
        # Invalidate all active sessions across devices when password changes
        await SessionService.revoke_all_user_sessions(auth.id)

    if auth.role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN):
        raise ApiError(
            status.FORBIDDEN,
            "Admin accounts cannot sign in to the mobile app. Please use the admin dashboard.",
            code="ADMIN_APP_LOGIN_BLOCKED",
        )

    result = await _account_detail(auth)
    if not result:
        raise ApiError(status.NOT_FOUND, "Account detail not found")

    token_payload = {
        "authId": str(auth.id),
        "userId": str(result["_id"]),
        "email": email,
        "role": auth.role,
    }
    tokens, session = await SessionService.create_user_session(
        auth.id,
        result["_id"],
        ip=ip,
        user_agent=user_agent,
        base_payload=token_payload,
    )
    reconsent = await LegalService.check_user_reconsent(
        auth.acceptedTermsVersion, auth.acceptedPrivacyVersion
    )
    return {**tokens, "sessionId": str(session.id), **reconsent}


async def refresh_token(
    token: str | None, ip: str = "unknown", user_agent: str = ""
) -> dict[str, str]:
    new_tokens, session = await SessionService.rotate_refresh_token(
        token, ip, user_agent
    )
    return {
        **new_tokens,
        "sessionId": str(session.id),
    }


async def change_password(user_data: AuthUserPayload, payload: dict[str, Any]) -> None:
    email = user_data["email"].strip().lower()

    validate_fields(payload, ["oldPassword", "newPassword", "confirmPassword"])

    old_password = payload["oldPassword"]
    new_password = payload["newPassword"]
    confirm_password = payload["confirmPassword"]

    if new_password != confirm_password:
        raise ApiError(status.BAD_REQUEST, "Password and confirm password do not match")

    is_user_exist = await Auth.is_auth_exist(email)

    if not is_user_exist:
        raise ApiError(status.NOT_FOUND, "Account does not exist!")
    if is_user_exist.password and not await Auth.is_password_matched(
        old_password, is_user_exist.password
    ):
        raise ApiError(status.BAD_REQUEST, "Old password is incorrect")

    hashed_password = await asyncio.to_thread(hash_pass, new_password)
    now = _now()

    await Auth.get_pymongo_collection().update_one(
        {"email": email},
        {
            "$set": {
                "password": hashed_password,
                "passwordChangedAt": now,
                "failedLoginAttempts": 0,
                "lockUntil": None,
                "updatedAt": now,
            }
        },
    )

    # Invalidate all active sessions across devices
    await SessionService.revoke_all_user_sessions(is_user_exist.id)


def _oid(value: Any) -> Any:
    from bson import ObjectId

    return ObjectId(str(value))


async def get_me(user_data: AuthUserPayload) -> dict[str, Any]:
    auth_oid = _oid(user_data["authId"])
    role_hint = user_data.get("role")
    profile_collection = (
        Admin.get_pymongo_collection()
        if role_hint in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN)
        else User.get_pymongo_collection()
    )

    # Fetch auth and profile concurrently to avoid sequential DB round-trips
    auth, profile = await asyncio.gather(
        Auth.get_pymongo_collection().find_one(
            {"_id": auth_oid, "isDeleted": {"$ne": True}},
            AUTH_PUBLIC_PROJECTION,
        ),
        profile_collection.find_one({"authId": auth_oid}),
    )
    if not auth:
        raise ApiError(status.NOT_FOUND, "User not found")
    if auth.get("isBlocked"):
        raise ApiError(status.FORBIDDEN, "You are blocked. Contact support")

    actual_role = auth.get("role")
    if actual_role != role_hint:
        fallback_collection = (
            Admin.get_pymongo_collection()
            if actual_role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN)
            else User.get_pymongo_collection()
        )
        profile = await fallback_collection.find_one({"authId": auth_oid})

    return {
        **auth,
        "profile": profile,
    }


async def delete_me(user_data: AuthUserPayload, payload: dict[str, Any]) -> None:
    auth_id = user_data["authId"]
    password = payload.get("password")

    auth = await Auth.get_pymongo_collection().find_one({"_id": _oid(auth_id)})
    if not auth or auth.get("isDeleted"):
        raise ApiError(status.NOT_FOUND, "Account does not exist")

    # If the account has a password configured, require password confirmation
    if auth.get("password"):
        if not password:
            raise ApiError(status.BAD_REQUEST, "Password is required to delete account")
        if not await Auth.is_password_matched(password, auth["password"]):
            raise ApiError(status.BAD_REQUEST, "Password is incorrect")

    now = _now()
    anonymized_email = f"deleted_{auth['_id']}_{auth['email']}"
    # Soft delete with immediate email anonymization so the original email can re-register anytime,
    # while UserConsentLog and audit history remain intact for compliance.
    await Auth.get_pymongo_collection().update_one(
        {"_id": auth["_id"]},
        {
            "$set": {
                "email": anonymized_email,
                "isDeleted": True,
                "deletedAt": now,
                "isActive": False,
                "googleId": None,
                "appleId": None,
                "updatedAt": now,
            }
        },
    )
    await User.get_pymongo_collection().update_one(
        {"authId": auth["_id"]},
        {
            "$set": {
                "email": anonymized_email,
                "isDeleted": True,
                "deletedAt": now,
                "updatedAt": now,
            }
        },
    )
    await Admin.get_pymongo_collection().update_one(
        {"authId": auth["_id"]},
        {
            "$set": {
                "email": anonymized_email,
                "isDeleted": True,
                "deletedAt": now,
                "updatedAt": now,
            }
        },
    )

    # Invalidate all active sessions and Redis tokens for deleted user
    await SessionService.revoke_all_user_sessions(auth["_id"])


def hash_pass(new_password: str) -> str:
    return hash_password(new_password)


class AuthService:
    get_me = staticmethod(get_me)
    delete_me = staticmethod(delete_me)
    registration_account = staticmethod(registration_account)
    login_account = staticmethod(login_account)
    admin_login_account = staticmethod(admin_login_account)
    google_sign_in = staticmethod(google_sign_in)
    apple_sign_in = staticmethod(apple_sign_in)
    change_password = staticmethod(change_password)
    forgot_pass = staticmethod(forgot_pass)
    reset_password = staticmethod(reset_password)
    activate_account = staticmethod(activate_account)
    forget_pass_otp_verify = staticmethod(forget_pass_otp_verify)
    resend_activation_code = staticmethod(resend_activation_code)
    refresh_token = staticmethod(refresh_token)
    list_sessions = staticmethod(SessionService.list_sessions)
    logout_current_session = staticmethod(SessionService.logout_current_session)
    revoke_single_session = staticmethod(SessionService.revoke_single_session)
    logout_other_sessions = staticmethod(SessionService.logout_other_sessions)
