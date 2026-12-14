import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from src.app.module.admin.admin_user_service import ROLE_WEIGHTS
from src.app.module.admin.admin_validation import ManageUserStatusPayload
from src.util.enum import EnumAccountStatus, EnumUserRole


def test_validation_valid_payload() -> None:
    payload = ManageUserStatusPayload(
        action="BAN",
        reason="Terms of service violation",
        internal_note="Investigated by safety team",
        revoke_sessions=True,
        notify_user=True,
    )
    assert payload.action == "BAN"
    assert payload.revoke_sessions is True
    assert payload.notify_user is True


def test_validation_invalid_action() -> None:
    with pytest.raises(ValidationError):
        ManageUserStatusPayload(action="INVALID_ACTION")  # type: ignore[arg-type]


def test_validation_duration_hours_limits() -> None:
    # Valid duration
    payload = ManageUserStatusPayload(action="SUSPEND", duration_hours=48)
    assert payload.duration_hours == 48

    # Below minimum (ge=1)
    with pytest.raises(ValidationError):
        ManageUserStatusPayload(action="SUSPEND", duration_hours=0)

    # Above maximum (le=8760)
    with pytest.raises(ValidationError):
        ManageUserStatusPayload(action="SUSPEND", duration_hours=9000)


def test_role_hierarchy_weights() -> None:
    """Verifies privilege escalation prevention weights."""
    assert (
        ROLE_WEIGHTS[EnumUserRole.SUPER_ADMIN]
        > ROLE_WEIGHTS[EnumUserRole.ADMIN]
    )
    assert ROLE_WEIGHTS[EnumUserRole.ADMIN] > ROLE_WEIGHTS[EnumUserRole.DRIVER]
    assert ROLE_WEIGHTS[EnumUserRole.ADMIN] > ROLE_WEIGHTS[EnumUserRole.USER]
    assert ROLE_WEIGHTS[EnumUserRole.DRIVER] > ROLE_WEIGHTS[EnumUserRole.USER]


def test_enum_account_statuses() -> None:
    assert EnumAccountStatus.BANNED == "BANNED"
    assert EnumAccountStatus.SUSPENDED == "SUSPENDED"
    assert EnumAccountStatus.UNAPPROVED == "UNAPPROVED"
    assert EnumAccountStatus.ACTIVE == "ACTIVE"


@pytest.mark.asyncio
async def test_patch_user_status_route_validates_request_body_envelope(
    async_client: AsyncClient,
) -> None:
    """PATCH /api/v1/admin/users/{id}/status must validate JSON under `body`."""
    from unittest.mock import AsyncMock, patch

    from src.config import config
    from src.util.jwt_helpers import jwt_helpers

    token = jwt_helpers.create_token(
        {
            "authId": "67c000000000000000000001",
            "role": EnumUserRole.ADMIN,
        },
        config.jwt.secret,
        "15m",
    )

    mock_manage = AsyncMock(
        return_value={
            "authId": "67c000000000000000000002",
            "status": EnumAccountStatus.BANNED,
            "isBlocked": True,
            "message": "User status successfully updated to BANNED.",
        }
    )

    with (
        patch(
            "src.app.middleware.auth.RedisService.is_revoked",
            new=AsyncMock(return_value=(False, False)),
        ),
        patch(
            "src.app.module.admin.admin_controller.AdminService.manage_user_status",
            new=mock_manage,
        ),
    ):
        ok_res = await async_client.patch(
            "/api/v1/admin/users/67c000000000000000000002/status",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "action": "BAN",
                "reason": "Marketplace trade fraud detected during admin review",
                "revoke_sessions": True,
                "notify_user": True,
            },
        )
        assert ok_res.status_code == 200
        mock_manage.assert_awaited_once()
        assert mock_manage.await_args.kwargs["payload"]["action"] == "BAN"

        bad_res = await async_client.patch(
            "/api/v1/admin/users/67c000000000000000000002/status",
            headers={"Authorization": f"Bearer {token}"},
            json={"action": "INVALID_ACTION"},
        )
        assert bad_res.status_code == 400

