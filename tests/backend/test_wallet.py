from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bson import ObjectId
from httpx import AsyncClient
from pydantic import ValidationError
from pymongo.errors import DuplicateKeyError

from src.app.module.wallet.wallet_service import (
    MAX_PENDING_TOPUPS_PER_USER,
    WalletService,
    _run_in_transaction,
    get_trusted_client_ip,
)
from src.app.module.wallet.wallet_validation import WalletValidation
from src.config import config
from src.error.api_error import ApiError
from src.util.base_document import utcnow
from src.util.enum import EnumUserRole
from src.util.jwt_helpers import jwt_helpers


def _make_async_cursor(rows: list[dict]) -> MagicMock:
    cursor = MagicMock()
    cursor.sort = MagicMock(return_value=cursor)
    cursor.skip = MagicMock(return_value=cursor)
    cursor.limit = MagicMock(return_value=cursor)
    cursor.to_list = AsyncMock(return_value=rows)
    return cursor


def _make_user_token(role: str = EnumUserRole.USER, auth_id: str | None = None) -> str:
    return jwt_helpers.create_token(
        {
            "authId": auth_id or str(ObjectId()),
            "userId": str(ObjectId()),
            "email": "player@example.com",
            "role": role,
        },
        config.jwt.secret,
        "1h",
    )


def test_submit_topup_normalization_and_money_safety() -> None:
    # Phone +880 / 880 / dashes -> 01XXXXXXXXX; TrxID trim + upper + remove spaces
    parsed = WalletValidation.submit_topup.model_validate(
        {
            "body": {
                "senderNumber": "+880 1712-345678",
                "trxId": " ab99 xYz123 ",
                "amountBdt": 100,
                "deviceId": "android_abc12345",
                "idempotencyKey": "idem-key-12345678",
            }
        }
    )
    assert parsed.body.senderNumber == "01712345678"
    assert parsed.body.trxId == "AB99XYZ123"
    assert parsed.body.amountBdt == 100

    parsed_880 = WalletValidation.submit_topup.model_validate(
        {
            "body": {
                "senderNumber": "8801812345678",
                "trxId": "9K8M7N6P",
                "amountBdt": 50,
                "deviceId": "dev-1234",
                "idempotencyKey": "idem-key-87654321",
            }
        }
    )
    assert parsed_880.body.senderNumber == "01812345678"

    # Reject float amountBdt (no float precision drift allowed)
    with pytest.raises(ValidationError):
        WalletValidation.submit_topup.model_validate(
            {
                "body": {
                    "senderNumber": "01712345678",
                    "trxId": "AB99XYZ123",
                    "amountBdt": 100.5,
                    "deviceId": "android_abc12345",
                    "idempotencyKey": "idem-key-12345678",
                }
            }
        )

    # Reject spoofed requestedCoins / ipAddress via extra="forbid"
    with pytest.raises(ValidationError):
        WalletValidation.submit_topup.model_validate(
            {
                "body": {
                    "senderNumber": "01712345678",
                    "trxId": "AB99XYZ123",
                    "amountBdt": 100,
                    "requestedCoins": 999999,
                    "deviceId": "android_abc12345",
                    "idempotencyKey": "idem-key-12345678",
                }
            }
        )

    # Reject invalid BD phone prefix (011...) and invalid TrxID length (<8 or >12)
    with pytest.raises(ValidationError):
        WalletValidation.submit_topup.model_validate(
            {
                "body": {
                    "senderNumber": "01112345678",
                    "trxId": "AB99XYZ123",
                    "amountBdt": 100,
                    "deviceId": "android_abc12345",
                    "idempotencyKey": "idem-key-12345678",
                }
            }
        )

    with pytest.raises(ValidationError):
        WalletValidation.submit_topup.model_validate(
            {
                "body": {
                    "senderNumber": "01712345678",
                    "trxId": "SHORT1",
                    "amountBdt": 100,
                    "deviceId": "android_abc12345",
                    "idempotencyKey": "idem-key-12345678",
                }
            }
        )


def test_approve_validation_rejects_float_and_excessive_coins() -> None:
    with pytest.raises(ValidationError):
        WalletValidation.approve_topup.model_validate(
            {"body": {"approvedCoins": 10.5, "adminNote": "float attempt"}}
        )

    with pytest.raises(ValidationError):
        WalletValidation.approve_topup.model_validate(
            {
                "body": {
                    "approvedCoins": config.coin.max_approved_coins + 1,
                    "adminNote": "typo guard",
                }
            }
        )


def test_get_trusted_client_ip_prevents_xff_spoofing() -> None:
    req = SimpleNamespace(
        client=SimpleNamespace(host="10.0.0.5"),
        headers={"x-forwarded-for": "1.2.3.4, 198.51.100.22, 172.16.0.9"},
    )
    with patch(
        "src.app.module.wallet.wallet_service.config",
        SimpleNamespace(coin=replace(config.coin, trusted_proxy_count=1)),
    ):
        assert get_trusted_client_ip(req) == "172.16.0.9"  # type: ignore[arg-type]

    with patch(
        "src.app.module.wallet.wallet_service.config",
        SimpleNamespace(coin=replace(config.coin, trusted_proxy_count=2)),
    ):
        assert get_trusted_client_ip(req) == "198.51.100.22"  # type: ignore[arg-type]

    with patch(
        "src.app.module.wallet.wallet_service.config",
        SimpleNamespace(coin=replace(config.coin, trusted_proxy_count=0)),
    ):
        assert get_trusted_client_ip(req) == "10.0.0.5"  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_run_in_transaction_invokes_session_with_transaction() -> None:
    fake_session = MagicMock()
    fake_session.__aenter__ = AsyncMock(return_value=fake_session)
    fake_session.__aexit__ = AsyncMock(return_value=None)

    async def _fake_with_tx(cb):
        return await cb(fake_session)

    fake_session.with_transaction = AsyncMock(side_effect=_fake_with_tx)
    fake_client = MagicMock()
    fake_client.start_session = MagicMock(return_value=fake_session)

    with patch(
        "src.app.module.wallet.wallet_service.get_mongo_client",
        return_value=fake_client,
    ):
        res = await _run_in_transaction(lambda s: AsyncMock(return_value=("ok", s))())  # type: ignore[arg-type]

    assert res[0] == "ok"
    assert res[1] is fake_session
    fake_client.start_session.assert_called_once()
    fake_session.with_transaction.assert_awaited_once()


@pytest.mark.asyncio
async def test_submit_topup_blocks_banned_user_and_device() -> None:
    auth_oid = ObjectId()
    user_oid = ObjectId()

    with (
        patch(
            "src.app.module.wallet.wallet_service._resolve_profile",
            new=AsyncMock(return_value={"_id": user_oid, "authId": auth_oid, "name": "Ashik"}),
        ),
        patch(
            "src.app.module.wallet.wallet_service.get_active_coin_ban",
            new=AsyncMock(
                return_value={
                    "_id": ObjectId(),
                    "reason": "Repeated fake TrxID",
                    "bannedUntil": utcnow() + timedelta(hours=24),
                }
            ),
        ),
    ):
        with pytest.raises(ApiError) as exc_info:
            await WalletService.submit_topup(
                {"authId": str(auth_oid), "role": EnumUserRole.USER},  # type: ignore[arg-type]
                {
                    "senderNumber": "01712345678",
                    "trxId": "ABC1234567",
                    "amountBdt": 100,
                    "deviceId": "banned-android-id",
                    "idempotencyKey": "idem-12345678",
                },
                "103.4.5.6",
            )
        assert exc_info.value.status_code == 403


@pytest.mark.asyncio
async def test_submit_topup_enforces_pending_cap_and_duplicate_trx_and_calculates_server_coins() -> None:
    auth_oid = ObjectId()
    user_oid = ObjectId()
    req_col = MagicMock()
    req_col.find_one = AsyncMock(return_value=None)
    req_col.count_documents = AsyncMock(return_value=MAX_PENDING_TOPUPS_PER_USER)

    class _DummyLock:
        async def __aenter__(self):
            return None

        async def __aexit__(self, *args):
            return None

    with (
        patch(
            "src.app.module.wallet.wallet_service._resolve_profile",
            new=AsyncMock(return_value={"_id": user_oid, "authId": auth_oid, "name": "Ashik"}),
        ),
        patch(
            "src.app.module.wallet.wallet_service.get_active_coin_ban",
            new=AsyncMock(return_value=None),
        ),
        patch(
            "src.app.module.wallet.wallet_service.TopUpRequest.get_pymongo_collection",
            return_value=req_col,
        ),
        patch(
            "src.app.module.wallet.wallet_service.distributed_lock",
            return_value=_DummyLock(),
        ),
        patch(
            "src.app.module.wallet.wallet_service.expire_stale_topups",
            new=AsyncMock(return_value=0),
        ),
    ):
        with pytest.raises(ApiError) as exc_info:
            await WalletService.submit_topup(
                {"authId": str(auth_oid), "role": EnumUserRole.USER},  # type: ignore[arg-type]
                {
                    "senderNumber": "01712345678",
                    "trxId": "ABC1234567",
                    "amountBdt": 100,
                    "deviceId": "android-device-1",
                    "idempotencyKey": "idem-12345678",
                },
                "103.4.5.6",
            )
        assert exc_info.value.status_code == 429

    # Now test DuplicateKeyError race -> 409 Conflict + successful path server calculation
    req_col.count_documents = AsyncMock(return_value=0)
    inserted_docs: list[dict] = []

    class _FakeTopUpDoc:
        @staticmethod
        def get_pymongo_collection():
            return req_col

        def __init__(self, **kwargs):
            self.id = ObjectId()
            self._kwargs = {**kwargs, "_id": self.id}
            self.userName = kwargs["userName"]

        async def insert(self):
            inserted_docs.append(self._kwargs)
            return self

        def model_dump(self, by_alias: bool = True):
            return self._kwargs

    with (
        patch(
            "src.app.module.wallet.wallet_service._resolve_profile",
            new=AsyncMock(
                return_value={
                    "_id": user_oid,
                    "authId": auth_oid,
                    "name": "Ashik",
                    "email": "ashik@example.com",
                }
            ),
        ),
        patch(
            "src.app.module.wallet.wallet_service.get_active_coin_ban",
            new=AsyncMock(return_value=None),
        ),
        patch("src.app.module.wallet.wallet_service.TopUpRequest", _FakeTopUpDoc),
        patch(
            "src.app.module.wallet.wallet_service.distributed_lock",
            return_value=_DummyLock(),
        ),
        patch(
            "src.app.module.wallet.wallet_service.expire_stale_topups",
            new=AsyncMock(return_value=0),
        ),
        patch(
            "src.app.module.wallet.wallet_service.fire_and_forget",
            side_effect=lambda coro: coro.close(),
        ),
        patch(
            "src.app.module.wallet.wallet_service.config",
            SimpleNamespace(coin=replace(config.coin, coins_per_bdt=2)),
        ),
    ):
        created = await WalletService.submit_topup(
            {"authId": str(auth_oid), "role": EnumUserRole.USER},  # type: ignore[arg-type]
            {
                "senderNumber": "01712345678",
                "trxId": "TRX99988877",
                "amountBdt": 250,
                "deviceId": "android-device-1",
                "idempotencyKey": "idem-unique-111",
            },
            "103.4.5.6",
        )
        assert created["requestedCoins"] == 500
        assert created["coinsPerBdt"] == 2
        assert created["status"] == "PENDING"

    # Duplicate Key on insert -> 409
    class _DupTopUpDoc(_FakeTopUpDoc):
        async def insert(self):
            raise DuplicateKeyError("duplicate trxId")

    with (
        patch(
            "src.app.module.wallet.wallet_service._resolve_profile",
            new=AsyncMock(return_value={"_id": user_oid, "authId": auth_oid, "name": "Ashik"}),
        ),
        patch(
            "src.app.module.wallet.wallet_service.get_active_coin_ban",
            new=AsyncMock(return_value=None),
        ),
        patch("src.app.module.wallet.wallet_service.TopUpRequest", _DupTopUpDoc),
        patch(
            "src.app.module.wallet.wallet_service.distributed_lock",
            return_value=_DummyLock(),
        ),
        patch(
            "src.app.module.wallet.wallet_service.expire_stale_topups",
            new=AsyncMock(return_value=0),
        ),
    ):
        with pytest.raises(ApiError) as dup_exc:
            await WalletService.submit_topup(
                {"authId": str(auth_oid), "role": EnumUserRole.USER},  # type: ignore[arg-type]
                {
                    "senderNumber": "01712345678",
                    "trxId": "TRX99988877",
                    "amountBdt": 250,
                    "deviceId": "android-device-1",
                    "idempotencyKey": "idem-unique-222",
                },
                "103.4.5.6",
            )
        assert dup_exc.value.status_code == 409


@pytest.mark.asyncio
async def test_admin_approve_blocks_self_approval_requires_note_and_prevents_double_approve() -> None:
    req_oid = ObjectId()
    user_auth_oid = ObjectId()
    user_profile_oid = ObjectId()
    admin_auth_oid = ObjectId()

    req_col = MagicMock()
    # Self-approval attempt -> 403
    req_col.find_one = AsyncMock(
        return_value={
            "_id": req_oid,
            "authId": admin_auth_oid,
            "userId": user_profile_oid,
            "requestedCoins": 100,
            "trxId": "TRXSELF123",
        }
    )
    with patch(
        "src.app.module.wallet.wallet_service.TopUpRequest.get_pymongo_collection",
        return_value=req_col,
    ):
        with pytest.raises(ApiError) as self_exc:
            await WalletService.admin_approve_topup(
                {"authId": str(admin_auth_oid), "role": EnumUserRole.ADMIN},  # type: ignore[arg-type]
                str(req_oid),
                {},
            )
        assert self_exc.value.status_code == 403

    # Editing coin amount without adminNote -> 400
    req_col.find_one = AsyncMock(
        return_value={
            "_id": req_oid,
            "authId": user_auth_oid,
            "userId": user_profile_oid,
            "requestedCoins": 100,
            "trxId": "TRXEDIT123",
        }
    )
    with patch(
        "src.app.module.wallet.wallet_service.TopUpRequest.get_pymongo_collection",
        return_value=req_col,
    ):
        with pytest.raises(ApiError) as note_exc:
            await WalletService.admin_approve_topup(
                {"authId": str(admin_auth_oid), "role": EnumUserRole.ADMIN},  # type: ignore[arg-type]
                str(req_oid),
                {"approvedCoins": 60},
            )
        assert note_exc.value.status_code == 400

    # Successful atomic approve on first call, 409 conflict on double-approve
    approved_doc = {
        "_id": req_oid,
        "authId": user_auth_oid,
        "userId": user_profile_oid,
        "userEmail": "player@example.com",
        "trxId": "TRXEDIT123",
        "requestedCoins": 100,
        "approvedCoins": 60,
        "status": "APPROVED",
    }
    req_col.find_one_and_update = AsyncMock(side_effect=[approved_doc, None])
    wallet_col = MagicMock()
    wallet_col.find_one_and_update = AsyncMock(return_value={"_id": ObjectId(), "balance": 160})
    ledger_col = MagicMock()
    ledger_col.insert_one = AsyncMock()
    audit_col = MagicMock()
    audit_col.insert_one = AsyncMock()

    with (
        patch(
            "src.app.module.wallet.wallet_service.TopUpRequest.get_pymongo_collection",
            return_value=req_col,
        ),
        patch(
            "src.app.module.wallet.wallet_service.Wallet.get_pymongo_collection",
            return_value=wallet_col,
        ),
        patch(
            "src.app.module.wallet.wallet_service.CoinLedger.get_pymongo_collection",
            return_value=ledger_col,
        ),
        patch(
            "src.app.module.wallet.wallet_service.AuditLog.get_pymongo_collection",
            return_value=audit_col,
        ),
        patch(
            "src.app.module.wallet.wallet_service.get_active_coin_ban",
            new=AsyncMock(return_value=None),
        ),
        patch("src.app.module.wallet.wallet_service.get_mongo_client", return_value=None),
        patch(
            "src.app.module.wallet.wallet_service.fire_and_forget",
            side_effect=lambda coro: coro.close(),
        ),
    ):
        res = await WalletService.admin_approve_topup(
            {"authId": str(admin_auth_oid), "role": EnumUserRole.ADMIN},  # type: ignore[arg-type]
            str(req_oid),
            {"approvedCoins": 60, "adminNote": "Sent 300 BDT instead of 500"},
        )
        assert res["approvedCoins"] == 60
        assert res["status"] == "APPROVED"
        ledger_col.insert_one.assert_awaited_once()
        inserted_ledger = ledger_col.insert_one.await_args.args[0]
        assert inserted_ledger["type"] == "TOPUP"
        assert inserted_ledger["amount"] == 60
        assert inserted_ledger["balanceAfter"] == 160

        # Second concurrent/duplicate click hits None from find_one_and_update({"status": "PENDING"}) -> 409
        with pytest.raises(ApiError) as double_exc:
            await WalletService.admin_approve_topup(
                {"authId": str(admin_auth_oid), "role": EnumUserRole.ADMIN},  # type: ignore[arg-type]
                str(req_oid),
                {"approvedCoins": 60, "adminNote": "Duplicate click"},
            )
        assert double_exc.value.status_code == 409


@pytest.mark.asyncio
async def test_spend_coins_negative_balance_guard_and_idempotency() -> None:
    auth_oid = ObjectId()
    user_oid = ObjectId()
    ledger_col = MagicMock()
    ledger_col.find_one = AsyncMock(return_value=None)
    ledger_col.insert_one = AsyncMock(return_value=SimpleNamespace(inserted_id=ObjectId()))

    wallet_col = MagicMock()
    # First call: balance >= amount fails -> None -> raises 400
    wallet_col.find_one_and_update = AsyncMock(return_value=None)

    with (
        patch(
            "src.app.module.wallet.wallet_service._resolve_profile",
            new=AsyncMock(return_value={"_id": user_oid, "authId": auth_oid}),
        ),
        patch(
            "src.app.module.wallet.wallet_service.get_active_coin_ban",
            new=AsyncMock(return_value=None),
        ),
        patch(
            "src.app.module.wallet.wallet_service.Wallet.get_pymongo_collection",
            return_value=wallet_col,
        ),
        patch(
            "src.app.module.wallet.wallet_service.CoinLedger.get_pymongo_collection",
            return_value=ledger_col,
        ),
        patch("src.app.module.wallet.wallet_service.get_mongo_client", return_value=None),
    ):
        with pytest.raises(ApiError) as low_exc:
            await WalletService.spend_coins(
                {"authId": str(auth_oid), "role": EnumUserRole.USER},  # type: ignore[arg-type]
                50,
                "auction:123",
                "spend-idem-1",
            )
        assert low_exc.value.status_code == 400

        # Idempotency retry returns existing ledger row without touching wallet
        existing_row = {
            "_id": ObjectId(),
            "type": "SPEND",
            "amount": -50,
            "balanceAfter": 150,
            "idempotencyKey": "spend-idem-1",
        }
        ledger_col.find_one = AsyncMock(return_value=existing_row)
        replay = await WalletService.spend_coins(
            {"authId": str(auth_oid), "role": EnumUserRole.USER},  # type: ignore[arg-type]
            50,
            "auction:123",
            "spend-idem-1",
        )
        assert replay["amount"] == -50
        assert replay["balanceAfter"] == 150


@pytest.mark.asyncio
async def test_reverse_topup_freezes_wallet_on_shortfall_and_reconcile_detects_drift() -> None:
    req_oid = ObjectId()
    admin_oid = ObjectId()
    user_auth_oid = ObjectId()
    user_oid = ObjectId()

    req_col = MagicMock()
    req_col.find_one_and_update = AsyncMock(
        return_value={
            "_id": req_oid,
            "authId": user_auth_oid,
            "userId": user_oid,
            "userEmail": "fraud@example.com",
            "requestedCoins": 100,
            "approvedCoins": 100,
            "status": "REJECTED",
        }
    )
    wallet_col = MagicMock()
    wallet_col.find_one_and_update = AsyncMock(
        side_effect=[
            {"_id": ObjectId(), "balance": 40},  # _ensure_wallet
            {"_id": ObjectId(), "balance": 0, "isFrozen": True},  # deduct 40 (shortfall 60)
        ]
    )
    ledger_col = MagicMock()
    ledger_col.insert_one = AsyncMock()
    audit_col = MagicMock()
    audit_col.insert_one = AsyncMock()

    with (
        patch(
            "src.app.module.wallet.wallet_service.TopUpRequest.get_pymongo_collection",
            return_value=req_col,
        ),
        patch(
            "src.app.module.wallet.wallet_service.Wallet.get_pymongo_collection",
            return_value=wallet_col,
        ),
        patch(
            "src.app.module.wallet.wallet_service.CoinLedger.get_pymongo_collection",
            return_value=ledger_col,
        ),
        patch(
            "src.app.module.wallet.wallet_service.AuditLog.get_pymongo_collection",
            return_value=audit_col,
        ),
        patch("src.app.module.wallet.wallet_service.get_mongo_client", return_value=None),
    ):
        await WalletService.admin_reverse_topup(
            {"authId": str(admin_oid), "role": EnumUserRole.ADMIN},  # type: ignore[arg-type]
            str(req_oid),
            {"adminNote": "Fake TrxID discovered later", "freezeWalletOnShortfall": True},
        )
        rev_ledger = ledger_col.insert_one.await_args.args[0]
        assert rev_ledger["type"] == "REVERSAL"
        assert rev_ledger["amount"] == -40
        assert "shortfall=60" in rev_ledger["note"]

    # Reconciliation mismatch check
    a1 = ObjectId()
    a2 = ObjectId()
    agg_cursor = _make_async_cursor([{"_id": a1, "ledgerSum": 100}, {"_id": a2, "ledgerSum": 50}])
    w_cursor = _make_async_cursor(
        [
            {"_id": ObjectId(), "authId": a1, "balance": 100},
            {"_id": ObjectId(), "authId": a2, "balance": 75},
        ]
    )
    rec_ledger_col = MagicMock()
    rec_ledger_col.aggregate = AsyncMock(return_value=agg_cursor)
    rec_wallet_col = MagicMock()
    rec_wallet_col.find = MagicMock(return_value=w_cursor)

    with (
        patch(
            "src.app.module.wallet.wallet_service.CoinLedger.get_pymongo_collection",
            return_value=rec_ledger_col,
        ),
        patch(
            "src.app.module.wallet.wallet_service.Wallet.get_pymongo_collection",
            return_value=rec_wallet_col,
        ),
    ):
        report = await WalletService.reconcile_wallets_and_ledgers()
        assert report["walletsChecked"] == 2
        assert report["mismatchCount"] == 1
        assert report["mismatches"][0]["delta"] == 25


@pytest.mark.asyncio
async def test_wallet_and_admin_endpoints_enforce_auth_roles_and_validation(
    async_client: AsyncClient,
) -> None:
    # Unauthenticated -> 401
    r1 = await async_client.get("/api/v1/wallet")
    r2 = await async_client.post(
        "/api/v1/wallet/topup",
        json={
            "senderNumber": "01712345678",
            "trxId": "TRX1234567",
            "amountBdt": 100,
            "deviceId": "dev-1234",
            "idempotencyKey": "idem-12345678",
        },
    )
    r3 = await async_client.get("/api/v1/admin/coins/topups")
    assert r1.status_code == 401
    assert r2.status_code == 401
    assert r3.status_code == 401

    # Normal USER calling admin route -> 403
    user_token = _make_user_token(EnumUserRole.USER)
    r4 = await async_client.get(
        "/api/v1/admin/coins/topups",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert r4.status_code == 403

    # Normal USER passing invalid float/extra field to /wallet/topup -> 400 validation error
    with patch(
        "src.app.middleware.auth.RedisService.is_revoked",
        new=AsyncMock(return_value=(False, False)),
    ):
        r5 = await async_client.post(
            "/api/v1/wallet/topup",
            headers={"Authorization": f"Bearer {user_token}"},
            json={
                "senderNumber": "01712345678",
                "trxId": "TRX1234567",
                "amountBdt": 10.5,
                "deviceId": "dev-1234",
                "idempotencyKey": "idem-12345678",
            },
        )
        assert r5.status_code == 400

    # Unauthenticated / USER access to admin wallet config -> 401 / 403
    r6 = await async_client.get("/api/v1/admin/coins/config")
    r7 = await async_client.patch(
        "/api/v1/admin/coins/config", json={"bkashNumber": "01700000000"}
    )
    assert r6.status_code == 401
    assert r7.status_code == 401

    r8 = await async_client.patch(
        "/api/v1/admin/coins/config",
        headers={"Authorization": f"Bearer {user_token}"},
        json={"bkashNumber": "01700000000", "currentPassword": "any-password"},
    )
    assert r8.status_code == 403

    # Regular ADMIN cannot update bKash config either -> 403
    admin_token = _make_user_token(EnumUserRole.ADMIN)
    r9 = await async_client.patch(
        "/api/v1/admin/coins/config",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"bkashNumber": "01811223344", "currentPassword": "admin-password"},
    )
    assert r9.status_code == 403


def test_update_wallet_config_validation() -> None:
    parsed = WalletValidation.update_config.model_validate(
        {
            "body": {
                "bkashNumber": "+880 1700-000000",
                "currentPassword": "SuperSecretPassword123",
            }
        }
    )
    assert parsed.body.bkashNumber == "01700000000"
    assert parsed.body.currentPassword == "SuperSecretPassword123"

    # Missing currentPassword -> ValidationError
    with pytest.raises(ValidationError):
        WalletValidation.update_config.model_validate(
            {"body": {"bkashNumber": "01700000000"}}
        )

    # Empty currentPassword -> ValidationError
    with pytest.raises(ValidationError):
        WalletValidation.update_config.model_validate(
            {"body": {"bkashNumber": "01700000000", "currentPassword": ""}}
        )

    with pytest.raises(ValidationError):
        WalletValidation.update_config.model_validate(
            {
                "body": {
                    "bkashNumber": "01112345678",
                    "currentPassword": "SuperSecretPassword123",
                }
            }
        )

    with pytest.raises(ValidationError):
        WalletValidation.update_config.model_validate(
            {
                "body": {
                    "bkashNumber": "01700000000",
                    "currentPassword": "SuperSecretPassword123",
                    "coinsPerBdt": 999,
                }
            }
        )


@pytest.mark.asyncio
async def test_admin_update_config_persists_and_audits() -> None:
    super_admin_auth_id = ObjectId()
    now = utcnow()

    auth_col = MagicMock()
    auth_col.find_one = AsyncMock(
        return_value={
            "_id": super_admin_auth_id,
            "email": "superadmin@example.com",
            "role": EnumUserRole.SUPER_ADMIN,
            "password": "$2b$12$hashedpassword",
            "isActive": True,
            "isBlocked": False,
            "isDeleted": False,
            "status": "ACTIVE",
        }
    )
    cfg_col = MagicMock()
    cfg_col.find_one_and_update = AsyncMock(
        side_effect=[
            {"key": "default", "bkashNumber": "01700000000", "updatedAt": now},
            {"key": "default", "bkashNumber": "01811223344", "updatedAt": now},
        ]
    )
    audit_col = MagicMock()
    audit_col.insert_one = AsyncMock()

    class _DummyLock:
        async def __aenter__(self):
            return True

        async def __aexit__(self, *args):
            return None

    with (
        patch(
            "src.app.module.wallet.wallet_admin_service.Auth.get_pymongo_collection",
            return_value=auth_col,
        ),
        patch(
            "src.app.module.wallet.wallet_admin_service.Auth.is_password_matched",
            new=AsyncMock(return_value=True),
        ),
        patch(
            "src.app.module.wallet.wallet_admin_service.get_redis_client",
            return_value=None,
        ),
        patch(
            "src.app.module.wallet.wallet_admin_service.distributed_lock",
            return_value=_DummyLock(),
        ),
        patch(
            "src.app.module.wallet.wallet_admin_service.WalletConfig.get_pymongo_collection",
            return_value=cfg_col,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.AuditLog.get_pymongo_collection",
            return_value=audit_col,
        ),
        patch(
            "src.app.module.wallet.wallet_admin_service.fire_and_forget",
            side_effect=lambda coro: coro.close(),
        ),
    ):
        result = await WalletService.admin_update_config(
            {
                "authId": str(super_admin_auth_id),
                "userId": str(ObjectId()),
                "email": "superadmin@example.com",
                "role": EnumUserRole.SUPER_ADMIN,
            },
            {"bkashNumber": "01811223344", "currentPassword": "SuperSecretPassword123"},
            ip_address="203.0.113.10",
            user_agent="Mozilla/5.0",
        )

    assert result["bkashNumber"] == "01811223344"
    audit_doc = audit_col.insert_one.await_args.args[0]
    assert audit_doc["action"] == "COIN_CONFIG_UPDATE"
    assert audit_doc["oldStatus"] == "01700000000"
    assert audit_doc["newStatus"] == "01811223344"
    assert audit_doc["targetRole"] == EnumUserRole.SUPER_ADMIN
    assert audit_doc["ip"] == "203.0.113.10"
    assert audit_doc["userAgent"] == "Mozilla/5.0"


@pytest.mark.asyncio
async def test_update_config_blocks_non_super_admin_stale_jwt_and_wrong_password(
    async_client: AsyncClient,
) -> None:
    super_admin_auth_id = ObjectId()

    # 1. Direct service call with ADMIN role -> 403
    with pytest.raises(ApiError) as role_exc:
        await WalletService.admin_update_config(
            {
                "authId": str(super_admin_auth_id),
                "userId": str(ObjectId()),
                "email": "admin@example.com",
                "role": EnumUserRole.ADMIN,
            },
            {"bkashNumber": "01811223344", "currentPassword": "any"},
        )
    assert role_exc.value.status_code == 403

    # 2. Stale JWT claiming SUPER_ADMIN when DB role was downgraded to ADMIN -> 403
    auth_col = MagicMock()
    auth_col.find_one = AsyncMock(
        return_value={
            "_id": super_admin_auth_id,
            "email": "downgraded@example.com",
            "role": EnumUserRole.ADMIN,
            "password": "$2b$12$hashedpassword",
            "isActive": True,
            "isBlocked": False,
            "isDeleted": False,
            "status": "ACTIVE",
        }
    )
    with patch(
        "src.app.module.wallet.wallet_admin_service.Auth.get_pymongo_collection",
        return_value=auth_col,
    ):
        with pytest.raises(ApiError) as db_role_exc:
            await WalletService.admin_update_config(
                {
                    "authId": str(super_admin_auth_id),
                    "userId": str(ObjectId()),
                    "email": "downgraded@example.com",
                    "role": EnumUserRole.SUPER_ADMIN,
                },
                {"bkashNumber": "01811223344", "currentPassword": "pass"},
            )
        assert db_role_exc.value.status_code == 403

    # 3. JWT issued before passwordChangedAt -> 401
    now = utcnow()
    auth_col.find_one = AsyncMock(
        return_value={
            "_id": super_admin_auth_id,
            "email": "superadmin@example.com",
            "role": EnumUserRole.SUPER_ADMIN,
            "password": "$2b$12$hashedpassword",
            "isActive": True,
            "isBlocked": False,
            "isDeleted": False,
            "status": "ACTIVE",
            "passwordChangedAt": now,
        }
    )
    with patch(
        "src.app.module.wallet.wallet_admin_service.Auth.get_pymongo_collection",
        return_value=auth_col,
    ):
        with pytest.raises(ApiError) as stale_exc:
            await WalletService.admin_update_config(
                {
                    "authId": str(super_admin_auth_id),
                    "userId": str(ObjectId()),
                    "email": "superadmin@example.com",
                    "role": EnumUserRole.SUPER_ADMIN,
                    "iat": int((now - timedelta(minutes=10)).timestamp()),
                },
                {"bkashNumber": "01811223344", "currentPassword": "pass"},
            )
        assert stale_exc.value.status_code == 401

    # 4. Wrong currentPassword -> 403 + COIN_CONFIG_UPDATE_FAILED audit log
    auth_col.find_one = AsyncMock(
        return_value={
            "_id": super_admin_auth_id,
            "email": "superadmin@example.com",
            "role": EnumUserRole.SUPER_ADMIN,
            "password": "$2b$12$hashedpassword",
            "isActive": True,
            "isBlocked": False,
            "isDeleted": False,
            "status": "ACTIVE",
        }
    )
    audit_col = MagicMock()
    audit_col.insert_one = AsyncMock()
    with (
        patch(
            "src.app.module.wallet.wallet_admin_service.Auth.get_pymongo_collection",
            return_value=auth_col,
        ),
        patch(
            "src.app.module.wallet.wallet_admin_service.Auth.is_password_matched",
            new=AsyncMock(return_value=False),
        ),
        patch(
            "src.app.module.wallet.wallet_admin_service.get_redis_client",
            return_value=None,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.AuditLog.get_pymongo_collection",
            return_value=audit_col,
        ),
        patch(
            "src.app.module.wallet.wallet_admin_service.fire_and_forget",
            side_effect=lambda coro: coro.close(),
        ),
    ):
        with pytest.raises(ApiError) as bad_pwd_exc:
            await WalletService.admin_update_config(
                {
                    "authId": str(super_admin_auth_id),
                    "userId": str(ObjectId()),
                    "email": "superadmin@example.com",
                    "role": EnumUserRole.SUPER_ADMIN,
                },
                {"bkashNumber": "01811223344", "currentPassword": "wrong-password"},
                ip_address="198.51.100.77",
                user_agent="AttackClient/1.0",
            )
        assert bad_pwd_exc.value.status_code == 403

    failed_audit = audit_col.insert_one.await_args.args[0]
    assert failed_audit["action"] == "COIN_CONFIG_UPDATE_FAILED"
    assert failed_audit["ip"] == "198.51.100.77"
    assert failed_audit["userAgent"] == "AttackClient/1.0"
    assert failed_audit["metadata"]["attemptedBkashNumber"] == "01811223344"

    # 5. Rate limiter blocks brute-force on PATCH /api/v1/admin/coins/config -> 429
    from src.app.middleware import limiter as limiter_mod

    sa_auth_id = str(ObjectId())
    sa_token = _make_user_token(EnumUserRole.SUPER_ADMIN, auth_id=sa_auth_id)
    limiter_mod._windows.pop(("wallet_config_update_user", sa_auth_id), None)
    limiter_mod._windows.pop(("wallet_config_update_ip", "unknown"), None)
    limiter_mod._windows.pop(("wallet_config_update_ip", "127.0.0.1"), None)

    with (
        patch(
            "src.app.middleware.auth.RedisService.is_revoked",
            new=AsyncMock(return_value=(False, False)),
        ),
        patch(
            "src.app.middleware.limiter.get_redis_client",
            return_value=None,
        ),
        patch(
            "src.app.module.wallet.wallet_admin_service.Auth.get_pymongo_collection",
            return_value=auth_col,
        ),
        patch(
            "src.app.module.wallet.wallet_admin_service.Auth.is_password_matched",
            new=AsyncMock(return_value=False),
        ),
        patch(
            "src.app.module.wallet.wallet_admin_service.get_redis_client",
            return_value=None,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.AuditLog.get_pymongo_collection",
            return_value=audit_col,
        ),
        patch(
            "src.app.module.wallet.wallet_admin_service.fire_and_forget",
            side_effect=lambda coro: coro.close(),
        ),
    ):
        statuses = []
        for _ in range(6):
            resp = await async_client.patch(
                "/api/v1/admin/coins/config",
                headers={"Authorization": f"Bearer {sa_token}"},
                json={"bkashNumber": "01811223344", "currentPassword": "wrong"},
            )
            statuses.append(resp.status_code)
        assert statuses[:5] == [403, 403, 403, 403, 403]
        assert statuses[5] == 429


@pytest.mark.asyncio
async def test_submit_topup_blocks_duplicate_trx_across_users_and_notifies_admin() -> None:
    """Reusing another user's TrxID raises 409 Conflict and dispatches an admin alert."""
    auth_oid = ObjectId()
    other_auth_oid = ObjectId()
    user_oid = ObjectId()

    req_col = MagicMock()
    req_col.count_documents = AsyncMock(return_value=0)
    req_col.find_one = AsyncMock(
        side_effect=[
            None,  # idempotencyKey lookup
            {
                "_id": ObjectId(),
                "authId": other_auth_oid,
                "status": "APPROVED",
                "userName": "FirstPlayer",
            },  # trxId lookup
        ]
    )

    class _DummyLock:
        async def __aenter__(self):
            return None

        async def __aexit__(self, *args):
            return None

    posted_notifications: list[dict] = []

    def _capture_notification(**kwargs):
        posted_notifications.append(kwargs)
        coro = AsyncMock()()
        return coro

    with (
        patch(
            "src.app.module.wallet.wallet_service._resolve_profile",
            new=AsyncMock(return_value={"_id": user_oid, "authId": auth_oid, "name": "SecondPlayer"}),
        ),
        patch(
            "src.app.module.wallet.wallet_service.get_active_coin_ban",
            new=AsyncMock(return_value=None),
        ),
        patch(
            "src.app.module.wallet.wallet_service.TopUpRequest.get_pymongo_collection",
            return_value=req_col,
        ),
        patch(
            "src.app.module.wallet.wallet_service.distributed_lock",
            return_value=_DummyLock(),
        ),
        patch(
            "src.app.module.wallet.wallet_service.expire_stale_topups",
            new=AsyncMock(return_value=0),
        ),
        patch(
            "src.app.module.wallet.wallet_service.post_notification",
            new=MagicMock(side_effect=_capture_notification),
        ),
        patch(
            "src.app.module.wallet.wallet_service.fire_and_forget",
            side_effect=lambda coro: coro.close(),
        ),
    ):
        with pytest.raises(ApiError) as exc_info:
            await WalletService.submit_topup(
                {"authId": str(auth_oid), "role": EnumUserRole.USER},  # type: ignore[arg-type]
                {
                    "senderNumber": "01712345678",
                    "trxId": "DUPTRX12345",
                    "amountBdt": 100,
                    "deviceId": "android-device-2",
                    "idempotencyKey": "idem-dup-222",
                },
                "103.4.5.6",
            )
        assert exc_info.value.status_code == 409
        assert "another account" in exc_info.value.message
        assert len(posted_notifications) == 1
        assert posted_notifications[0]["to_id"] is None
        assert posted_notifications[0]["data"]["type"] == "coin_topup_duplicate_trx"
        assert posted_notifications[0]["data"]["trxId"] == "DUPTRX12345"
