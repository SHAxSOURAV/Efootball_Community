"""OAuth (Google & Apple) Social Login & Account Linking Service."""

from datetime import UTC, datetime
from typing import Any, Literal

from src.app.module.admin.admin_model import Admin
from src.app.module.auth.auth_model import Auth
from src.app.module.auth.oauth_service import (
    verify_apple_identity_token,
    verify_google_id_token,
)
from src.app.module.auth.session_service import SessionService
from src.app.module.legal.legal_service import LegalService
from src.app.module.referral.email_guard_service import validate_signup_email_guard
from src.app.module.referral.referral_service import (
    confirm_referral_if_eligible,
    ensure_user_referral_code,
    register_referral_on_signup,
)
from src.app.module.user.author_sync_service import sync_author_profile_change
from src.app.module.user.user_model import User
from src.connection.connect_redis import RedisService
from src.error.api_error import ApiError
from src.util.enum import EnumUserRole
from src.util.http_status import status
from src.util.logger import error_logger
from src.util.text_validators import strip_emojis


async def _account_detail(auth: Auth) -> dict[str, Any] | None:
    if auth.role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN):
        return await Admin.get_pymongo_collection().find_one({"authId": auth.id})
    return await User.get_pymongo_collection().find_one({"authId": auth.id})


async def _handle_social_login(
    provider: Literal["google", "apple"],
    profile: dict[str, Any],
    ip: str = "unknown",
    user_agent: str = "",
    referral_code: str | None = None,
    device_id: str | None = None,
) -> dict[str, Any]:
    raw_email = profile.get("email")
    email = raw_email.strip().lower() if raw_email else None
    raw_name = profile.get("name")
    cleaned_oauth_name = (
        strip_emojis(raw_name)[:24].strip()
        if isinstance(raw_name, str) and raw_name.strip()
        else None
    )
    name = cleaned_oauth_name or None
    picture = profile.get("picture")
    google_id = profile.get("googleId")
    apple_id = profile.get("appleId")

    auth = None
    if provider == "google" and google_id:
        auth = await Auth.find_one({"googleId": google_id})
    elif provider == "apple" and apple_id:
        auth = await Auth.find_one({"appleId": apple_id})

    if not auth and email:
        auth = await Auth.find_one({"email": email})

    was_soft_deleted = False

    if auth:
        if auth.isBlocked:
            raise ApiError(status.FORBIDDEN, "You are blocked. Contact support")

        if auth.role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN):
            raise ApiError(
                status.FORBIDDEN,
                "Admin accounts cannot sign in to the mobile app. Please use the admin dashboard.",
                code="ADMIN_APP_LOGIN_BLOCKED",
            )

        was_soft_deleted = bool(getattr(auth, "isDeleted", False))
        now = datetime.now(UTC)
        set_fields: dict[str, Any] = {"updatedAt": now}

        if was_soft_deleted:
            set_fields["isDeleted"] = False
            set_fields["deletedAt"] = None
            set_fields["isActive"] = True

        if not auth.isActive:
            set_fields["password"] = ""
            set_fields["isActive"] = True
            set_fields["activationCode"] = None
            set_fields["activationCodeExpire"] = None
            set_fields["activationAttempts"] = 0
            set_fields["verificationCode"] = None
            set_fields["verificationCodeExpire"] = None
            set_fields["verificationAttempts"] = 0
            await SessionService.revoke_all_user_sessions(auth.id)
            await RedisService.unban_user(auth.id)

        if provider == "google" and not auth.googleId and google_id:
            set_fields["googleId"] = google_id
        elif provider == "apple" and not auth.appleId and apple_id:
            set_fields["appleId"] = apple_id

        if name and (not auth.name or auth.name == auth.email.split("@")[0]):
            set_fields["name"] = name

        await Auth.get_pymongo_collection().update_one(
            {"_id": auth.id},
            {"$set": set_fields},
        )

        if was_soft_deleted:
            await User.get_pymongo_collection().update_one(
                {"authId": auth.id},
                {"$set": {"isDeleted": False, "deletedAt": None, "updatedAt": now}},
            )
            await Admin.get_pymongo_collection().update_one(
                {"authId": auth.id},
                {"$set": {"isDeleted": False, "deletedAt": None, "updatedAt": now}},
            )

        if picture:
            backfilled_user = await User.get_pymongo_collection().find_one_and_update(
                {"authId": auth.id, "profile_image": {"$in": [None, ""]}},
                {"$set": {"profile_image": picture, "updatedAt": now}},
                return_document=True,
            )
            if backfilled_user and auth.id is not None:
                await sync_author_profile_change(auth.id, backfilled_user)

        detail = await _account_detail(auth)
        if not detail:
            fallback_name = (
                auth.name
                or name
                or (auth.email.split("@")[0][:24].strip() if auth.email else "User")
            )[:24].strip() or "User"
            user_doc = User(
                authId=auth.id,
                name=fallback_name,
                email=auth.email,
                profile_image=picture,
            )
            await user_doc.insert()
            detail = await _account_detail(auth)
    else:
        if not email:
            raise ApiError(
                status.BAD_REQUEST,
                "No existing account found for this Apple ID and no email address provided. Please authorize the app with email sharing enabled.",
            )

        canonical_email = await validate_signup_email_guard(email)
        resolved_name = (name or email.split("@")[0])[:24].strip() or "User"
        auth = Auth(
            name=resolved_name,
            email=email,
            password="",
            role=EnumUserRole.USER,
            isActive=True,
            isVerified=True,
            isDeleted=False,
            googleId=google_id,
            appleId=apple_id,
            canonicalEmail=canonical_email,
            signupDeviceId=device_id,
            signupIp=ip,
        )
        await auth.insert()

        user_doc = User(
            authId=auth.id,
            name=resolved_name,
            email=email,
            profile_image=picture,
        )
        await user_doc.insert()
        if auth.id is not None:
            try:
                await ensure_user_referral_code(auth.id)
                if referral_code:
                    await register_referral_on_signup(
                        invitee_auth_oid=auth.id,
                        referral_code=referral_code,
                        canonical_email=canonical_email,
                        device_id=device_id,
                        ip_address=ip,
                        user_agent=user_agent,
                    )
                    await confirm_referral_if_eligible(auth.id, "verified")
            except ApiError:
                await user_doc.delete()
                await auth.delete()
                raise
            except Exception as exc:
                error_logger.error(f"OAuth referral hook error: {exc}")
        detail = await _account_detail(auth)

    if not detail:
        raise ApiError(status.NOT_FOUND, "Account detail not found")

    token_payload = {
        "authId": str(auth.id),
        "userId": str(detail["_id"]),
        "email": auth.email,
        "role": auth.role,
    }
    tokens, session = await SessionService.create_user_session(
        auth.id, detail["_id"], ip=ip, user_agent=user_agent, base_payload=token_payload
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


async def google_sign_in(
    payload: dict[str, Any], ip: str = "unknown", user_agent: str = ""
) -> dict[str, Any]:
    id_token = payload.get("idToken")
    if not id_token:
        raise ApiError(status.BAD_REQUEST, "idToken is required")

    profile = await verify_google_id_token(id_token)
    return await _handle_social_login(
        "google",
        profile,
        ip=ip,
        user_agent=user_agent,
        referral_code=payload.get("referralCode"),
        device_id=payload.get("deviceId"),
    )


async def apple_sign_in(
    payload: dict[str, Any], ip: str = "unknown", user_agent: str = ""
) -> dict[str, Any]:
    identity_token = payload.get("identityToken")
    if not identity_token:
        raise ApiError(status.BAD_REQUEST, "identityToken is required")

    profile = await verify_apple_identity_token(identity_token)

    client_name = payload.get("name")
    if client_name and not profile.get("name"):
        profile["name"] = client_name

    return await _handle_social_login(
        "apple",
        profile,
        ip=ip,
        user_agent=user_agent,
        referral_code=payload.get("referralCode"),
        device_id=payload.get("deviceId"),
    )
