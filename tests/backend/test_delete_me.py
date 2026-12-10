from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bson import ObjectId

from src.app.module.auth.auth_service import AuthService
from src.error.api_error import ApiError
from src.util.enum import EnumUserRole


@pytest.mark.asyncio
async def test_delete_me_requires_password_when_account_has_password() -> None:
    auth_oid = ObjectId()
    user_payload = {
        "userId": str(ObjectId()),
        "authId": str(auth_oid),
        "role": EnumUserRole.USER,
    }
    mock_auth_col = MagicMock()
    mock_auth_col.find_one = AsyncMock(
        return_value={
            "_id": auth_oid,
            "email": "player@example.com",
            "password": "hashed-password",
            "isDeleted": False,
        }
    )

    with (
        patch(
            "src.app.module.auth.auth_service.Auth.get_pymongo_collection",
            return_value=mock_auth_col,
        ),
        pytest.raises(ApiError) as exc_info,
    ):
        await AuthService.delete_me(user_payload, {})  # type: ignore[arg-type]

    assert exc_info.value.status_code == 400
    assert exc_info.value.message == "Password is required to delete account"


@pytest.mark.asyncio
async def test_delete_me_rejects_incorrect_password() -> None:
    auth_oid = ObjectId()
    user_payload = {
        "userId": str(ObjectId()),
        "authId": str(auth_oid),
        "role": EnumUserRole.USER,
    }
    mock_auth_col = MagicMock()
    mock_auth_col.find_one = AsyncMock(
        return_value={
            "_id": auth_oid,
            "email": "player@example.com",
            "password": "hashed-password",
            "isDeleted": False,
        }
    )

    with (
        patch(
            "src.app.module.auth.auth_service.Auth.get_pymongo_collection",
            return_value=mock_auth_col,
        ),
        patch(
            "src.app.module.auth.auth_service.Auth.is_password_matched",
            new=AsyncMock(return_value=False),
        ),
        pytest.raises(ApiError) as exc_info,
    ):
        await AuthService.delete_me(
            user_payload,  # type: ignore[arg-type]
            {"password": "wrong-password"},
        )

    assert exc_info.value.status_code == 400
    assert exc_info.value.message == "Password is incorrect"


@pytest.mark.asyncio
async def test_delete_me_succeeds_with_correct_password() -> None:
    auth_oid = ObjectId()
    user_payload = {
        "userId": str(ObjectId()),
        "authId": str(auth_oid),
        "role": EnumUserRole.USER,
    }
    mock_auth_col = MagicMock()
    mock_auth_col.find_one = AsyncMock(
        return_value={
            "_id": auth_oid,
            "email": "player@example.com",
            "password": "hashed-password",
            "isDeleted": False,
        }
    )
    mock_auth_col.update_one = AsyncMock()
    mock_user_col = MagicMock()
    mock_user_col.update_one = AsyncMock()
    mock_admin_col = MagicMock()
    mock_admin_col.update_one = AsyncMock()

    with (
        patch(
            "src.app.module.auth.auth_service.Auth.get_pymongo_collection",
            return_value=mock_auth_col,
        ),
        patch(
            "src.app.module.auth.auth_service.User.get_pymongo_collection",
            return_value=mock_user_col,
        ),
        patch(
            "src.app.module.auth.auth_service.Admin.get_pymongo_collection",
            return_value=mock_admin_col,
        ),
        patch(
            "src.app.module.auth.auth_service.Auth.is_password_matched",
            new=AsyncMock(return_value=True),
        ),
        patch(
            "src.app.module.auth.auth_service.SessionService.revoke_all_user_sessions",
            new=AsyncMock(),
        ) as mock_revoke,
    ):
        await AuthService.delete_me(
            user_payload,  # type: ignore[arg-type]
            {"password": "correct-password"},
        )

    mock_auth_col.update_one.assert_awaited_once()
    mock_user_col.update_one.assert_awaited_once()
    mock_admin_col.update_one.assert_awaited_once()
    mock_revoke.assert_awaited_once_with(auth_oid)
