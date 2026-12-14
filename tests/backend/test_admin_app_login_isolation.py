"""Tests enforcing role separation between mobile app login and admin dashboard login."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bson import ObjectId
from httpx import AsyncClient

from src.app.module.auth import auth_service, auth_social_service
from src.error.api_error import ApiError
from src.util.enum import EnumUserRole


def _fake_auth(
    role: str,
    *,
    email: str = "account@example.com",
    active: bool = True,
    deleted: bool = False,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=ObjectId(),
        email=email,
        name="Test Account",
        password="hashed-password",
        role=role,
        isBlocked=False,
        isDeleted=deleted,
        isActive=active,
        isVerified=True,
        lockUntil=None,
        failedLoginAttempts=0,
        acceptedTermsVersion="1.0.0",
        acceptedPrivacyVersion="1.0.0",
        googleId=None,
        appleId=None,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("role", [EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN])
async def test_app_login_blocks_admin_and_super_admin(role: str) -> None:
    fake_auth = _fake_auth(role)
    create_session = AsyncMock()

    with (
        patch(
            "src.app.module.auth.auth_service.Auth.is_auth_exist",
            new=AsyncMock(return_value=fake_auth),
        ),
        patch(
            "src.app.module.auth.auth_service.Auth.is_password_matched",
            new=AsyncMock(return_value=True),
        ),
        patch(
            "src.app.module.auth.auth_service.SessionService.create_user_session",
            new=create_session,
        ),
    ):
        with pytest.raises(ApiError) as exc_info:
            await auth_service.login_account({"email": fake_auth.email, "password": "Password123!"})

    assert exc_info.value.status_code == 403
    assert exc_info.value.code == "ADMIN_APP_LOGIN_BLOCKED"
    create_session.assert_not_called()


@pytest.mark.asyncio
async def test_app_login_allows_regular_user() -> None:
    fake_auth = _fake_auth(EnumUserRole.USER)
    detail_oid = ObjectId()
    session_obj = SimpleNamespace(id=ObjectId())

    with (
        patch(
            "src.app.module.auth.auth_service.Auth.is_auth_exist",
            new=AsyncMock(return_value=fake_auth),
        ),
        patch(
            "src.app.module.auth.auth_service.Auth.is_password_matched",
            new=AsyncMock(return_value=True),
        ),
        patch(
            "src.app.module.auth.auth_service._account_detail",
            new=AsyncMock(return_value={"_id": detail_oid}),
        ),
        patch(
            "src.app.module.auth.auth_service.SessionService.create_user_session",
            new=AsyncMock(
                return_value=(
                    {"accessToken": "acc", "refreshToken": "ref"},
                    session_obj,
                )
            ),
        ),
        patch(
            "src.app.module.auth.auth_service.LegalService.check_user_reconsent",
            new=AsyncMock(
                return_value={
                    "requiresReconsent": False,
                    "latestTermsVersion": "1.0.0",
                    "latestPrivacyVersion": "1.0.0",
                }
            ),
        ),
    ):
        res = await auth_service.login_account(
            {"email": fake_auth.email, "password": "Password123!"}
        )

    assert res["accessToken"] == "acc"
    assert res["refreshToken"] == "ref"


@pytest.mark.asyncio
async def test_admin_login_endpoint_rejects_regular_user_and_allows_admin(
    async_client: AsyncClient,
) -> None:
    regular_auth = _fake_auth(EnumUserRole.USER, email="regular-user@example.com")
    admin_auth = _fake_auth(EnumUserRole.ADMIN, email="admin-panel@example.com")
    detail_oid = ObjectId()
    session_obj = SimpleNamespace(id=ObjectId())

    with (
        patch(
            "src.app.module.auth.auth_service.Auth.is_auth_exist",
            new=AsyncMock(return_value=regular_auth),
        ),
        patch(
            "src.app.module.auth.auth_service.Auth.is_password_matched",
            new=AsyncMock(return_value=True),
        ),
    ):
        res_user = await async_client.post(
            "/api/v1/admin/auth/sign-in",
            json={"email": regular_auth.email, "password": "Password123!"},
        )

    assert res_user.status_code == 403

    with (
        patch(
            "src.app.module.auth.auth_service.Auth.is_auth_exist",
            new=AsyncMock(return_value=admin_auth),
        ),
        patch(
            "src.app.module.auth.auth_service.Auth.is_password_matched",
            new=AsyncMock(return_value=True),
        ),
        patch(
            "src.app.module.auth.auth_service._account_detail",
            new=AsyncMock(return_value={"_id": detail_oid}),
        ),
        patch(
            "src.app.module.auth.auth_service.SessionService.create_user_session",
            new=AsyncMock(
                return_value=(
                    {"accessToken": "admin-acc", "refreshToken": "admin-ref"},
                    session_obj,
                )
            ),
        ),
        patch(
            "src.app.module.auth.auth_service.LegalService.check_user_reconsent",
            new=AsyncMock(return_value={"requiresReconsent": False}),
        ),
    ):
        res_admin = await async_client.post(
            "/api/v1/admin/auth/sign-in",
            json={"email": admin_auth.email, "password": "Password123!"},
        )

    assert res_admin.status_code == 200
    assert res_admin.json()["data"]["accessToken"] == "admin-acc"


@pytest.mark.asyncio
@pytest.mark.parametrize("role", [EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN])
async def test_social_login_and_reset_password_block_admin(role: str) -> None:
    fake_auth = _fake_auth(role)
    auth_col = MagicMock()
    auth_col.update_one = AsyncMock()
    create_session = AsyncMock()

    with (
        patch(
            "src.app.module.auth.auth_social_service.Auth.find_one",
            new=AsyncMock(return_value=fake_auth),
        ),
        patch(
            "src.app.module.auth.auth_social_service.Auth.get_pymongo_collection",
            return_value=auth_col,
        ),
        patch(
            "src.app.module.auth.auth_social_service.SessionService.create_user_session",
            new=create_session,
        ),
    ):
        with pytest.raises(ApiError) as exc_social:
            await auth_social_service._handle_social_login(
                "google",
                {"email": fake_auth.email, "googleId": "g-123", "name": "Admin"},
            )

    assert exc_social.value.status_code == 403
    assert exc_social.value.code == "ADMIN_APP_LOGIN_BLOCKED"
    auth_col.update_one.assert_not_called()
    create_session.assert_not_called()

    # reset_password should also never mint mobile sessions for admin accounts
    auth_col_reset = MagicMock()
    auth_col_reset.update_one = AsyncMock()
    with (
        patch(
            "src.app.module.auth.auth_service.Auth.is_auth_exist",
            new=AsyncMock(return_value=fake_auth),
        ),
        patch(
            "src.app.module.auth.auth_service.Auth.get_pymongo_collection",
            return_value=auth_col_reset,
        ),
        patch(
            "src.app.module.auth.auth_service.SessionService.create_user_session",
            new=create_session,
        ),
    ):
        with pytest.raises(ApiError) as exc_reset:
            await auth_service.reset_password({"email": fake_auth.email, "skip": True})

    assert exc_reset.value.status_code == 403
    assert exc_reset.value.code == "ADMIN_APP_LOGIN_BLOCKED"
    create_session.assert_not_called()
