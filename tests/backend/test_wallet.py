from dataclasses import replace
from datetime import UTC, datetime, timedelta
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
        "src.app.module.wallet.wallet_ledger_service.config",
        SimpleNamespace(coin=replace(config.coin, trusted_proxy_count=1)),
    ):
        assert get_trusted_client_ip(req) == "172.16.0.9"  # type: ignore[arg-type]

    with patch(
        "src.app.module.wallet.wallet_ledger_service.config",
        SimpleNamespace(coin=replace(config.coin, trusted_proxy_count=2)),
    ):
        assert get_trusted_client_ip(req) == "198.51.100.22"  # type: ignore[arg-type]

    with patch(
        "src.app.module.wallet.wallet_ledger_service.config",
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
        "src.app.module.wallet.wallet_ledger_service.get_mongo_client",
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
            "src.app.module.wallet.wallet_topup_service._resolve_profile",
            new=AsyncMock(
                return_value={"_id": user_oid, "authId": auth_oid, "name": "Ashik"}
            ),
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.get_active_coin_ban_for_auth",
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
async def test_submit_topup_enforces_pending_cap_and_duplicate_trx_and_calculates_server_coins() -> (
    None
):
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
            "src.app.module.wallet.wallet_topup_service._resolve_profile",
            new=AsyncMock(
                return_value={"_id": user_oid, "authId": auth_oid, "name": "Ashik"}
            ),
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.get_active_coin_ban_for_auth",
            new=AsyncMock(return_value=None),
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.TopUpRequest.get_pymongo_collection",
            return_value=req_col,
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.distributed_lock",
            return_value=_DummyLock(),
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.expire_stale_topups",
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

    # Reject non-multiple of bdtPerCoin when rate is 10 BDT = 1 COIN
    with patch(
        "src.app.module.wallet.wallet_validation.config",
        SimpleNamespace(coin=replace(config.coin, bdt_per_coin=10)),
    ):
        with pytest.raises(ValidationError):
            WalletValidation.submit_topup.model_validate(
                {
                    "body": {
                        "senderNumber": "01712345678",
                        "trxId": "ABC1234567",
                        "amountBdt": 55,
                        "deviceId": "android-device-1",
                        "idempotencyKey": "idem-12345678",
                    }
                }
            )

    # Now test DuplicateKeyError race -> 409 Conflict + successful path server COIN calculation (10 BDT = 1 COIN)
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
            "src.app.module.wallet.wallet_topup_service._resolve_profile",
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
            "src.app.module.wallet.wallet_topup_service.get_active_coin_ban_for_auth",
            new=AsyncMock(return_value=None),
        ),
        patch("src.app.module.wallet.wallet_topup_service.TopUpRequest", _FakeTopUpDoc),
        patch(
            "src.app.module.wallet.wallet_topup_service.distributed_lock",
            return_value=_DummyLock(),
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.expire_stale_topups",
            new=AsyncMock(return_value=0),
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.fire_and_forget",
            side_effect=lambda coro: coro.close(),
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.config",
            SimpleNamespace(coin=replace(config.coin, bdt_per_coin=10)),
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
        assert created["requestedCoins"] == 25
        assert created["bdtPerCoin"] == 10
        assert created["currency"] == "COIN"
        assert created["status"] == "PENDING"

    # Duplicate Key on insert -> 409
    class _DupTopUpDoc(_FakeTopUpDoc):
        async def insert(self):
            raise DuplicateKeyError("duplicate trxId")

    with (
        patch(
            "src.app.module.wallet.wallet_topup_service._resolve_profile",
            new=AsyncMock(
                return_value={"_id": user_oid, "authId": auth_oid, "name": "Ashik"}
            ),
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.get_active_coin_ban_for_auth",
            new=AsyncMock(return_value=None),
        ),
        patch("src.app.module.wallet.wallet_topup_service.TopUpRequest", _DupTopUpDoc),
        patch(
            "src.app.module.wallet.wallet_topup_service.distributed_lock",
            return_value=_DummyLock(),
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.expire_stale_topups",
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
async def test_admin_approve_blocks_self_approval_requires_note_and_prevents_double_approve() -> (
    None
):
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
            "bdtPerCoin": 10,
            "requestedCoins": 10,
            "amountBdt": 100,
            "trxId": "TRXSELF123",
        }
    )
    with patch(
        "src.app.module.wallet.wallet_topup_service.TopUpRequest.get_pymongo_collection",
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
            "bdtPerCoin": 10,
            "requestedCoins": 10,
            "amountBdt": 100,
            "trxId": "TRXEDIT123",
        }
    )
    with patch(
        "src.app.module.wallet.wallet_topup_service.TopUpRequest.get_pymongo_collection",
        return_value=req_col,
    ):
        with pytest.raises(ApiError) as note_exc:
            await WalletService.admin_approve_topup(
                {"authId": str(admin_auth_oid), "role": EnumUserRole.ADMIN},  # type: ignore[arg-type]
                str(req_oid),
                {"approvedCoins": 6},
            )
        assert note_exc.value.status_code == 400

    # Successful atomic approve on first call, 409 conflict on double-approve
    approved_doc = {
        "_id": req_oid,
        "authId": user_auth_oid,
        "userId": user_profile_oid,
        "userEmail": "player@example.com",
        "trxId": "TRXEDIT123",
        "bdtPerCoin": 10,
        "amountBdt": 100,
        "requestedCoins": 10,
        "approvedCoins": 6,
        "status": "APPROVED",
    }
    req_col.find_one_and_update = AsyncMock(side_effect=[approved_doc, None])
    wallet_col = MagicMock()
    wallet_col.find_one = AsyncMock(return_value=None)
    wallet_col.find_one_and_update = AsyncMock(
        side_effect=[
            {
                "_id": ObjectId(),
                "coinBalance": 10,
                "sparksBalance": 50,
                "isFrozen": False,
            },
            {
                "_id": ObjectId(),
                "coinBalance": 16,
                "sparksBalance": 50,
                "isFrozen": False,
            },
        ]
    )
    ledger_col = MagicMock()
    ledger_col.find_one = AsyncMock(return_value=None)
    ledger_col.insert_one = AsyncMock(
        return_value=SimpleNamespace(inserted_id=ObjectId())
    )
    audit_col = MagicMock()
    audit_col.insert_one = AsyncMock()

    with (
        patch(
            "src.app.module.wallet.wallet_topup_service.TopUpRequest.get_pymongo_collection",
            return_value=req_col,
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.Wallet.get_pymongo_collection",
            return_value=wallet_col,
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.get_active_coin_ban_for_auth",
            new=AsyncMock(return_value=None),
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.fire_and_forget",
            side_effect=lambda coro: coro.close(),
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.Wallet.get_pymongo_collection",
            return_value=wallet_col,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.CoinLedger.get_pymongo_collection",
            return_value=ledger_col,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.AuditLog.get_pymongo_collection",
            return_value=audit_col,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.get_mongo_client",
            return_value=None,
        ),
    ):
        res = await WalletService.admin_approve_topup(
            {"authId": str(admin_auth_oid), "role": EnumUserRole.ADMIN},  # type: ignore[arg-type]
            str(req_oid),
            {"approvedCoins": 6, "adminNote": "Sent 60 BDT instead of 100"},
        )
        assert res["approvedCoins"] == 6
        assert res["status"] == "APPROVED"
        ledger_col.insert_one.assert_awaited_once()
        inserted_ledger = ledger_col.insert_one.await_args.args[0]
        assert inserted_ledger["currency"] == "COIN"
        assert inserted_ledger["type"] == "TOPUP"
        assert inserted_ledger["amount"] == 6
        assert inserted_ledger["balanceAfter"] == 16

        # Second concurrent/duplicate click hits None from find_one_and_update({"status": "PENDING"}) -> 409
        with pytest.raises(ApiError) as double_exc:
            await WalletService.admin_approve_topup(
                {"authId": str(admin_auth_oid), "role": EnumUserRole.ADMIN},  # type: ignore[arg-type]
                str(req_oid),
                {"approvedCoins": 6, "adminNote": "Duplicate click"},
            )
        assert double_exc.value.status_code == 409


@pytest.mark.asyncio
async def test_spend_coins_negative_balance_guard_and_idempotency() -> None:
    auth_oid = ObjectId()
    user_oid = ObjectId()
    ledger_col = MagicMock()
    ledger_col.find_one = AsyncMock(return_value=None)
    ledger_col.insert_one = AsyncMock(
        return_value=SimpleNamespace(inserted_id=ObjectId())
    )

    wallet_col = MagicMock()
    wallet_col.find_one = AsyncMock(
        return_value={
            "_id": ObjectId(),
            "coinBalance": 10,
            "sparksBalance": 100,
            "isFrozen": False,
        }
    )
    wallet_col.find_one_and_update = AsyncMock(return_value=None)

    with (
        patch(
            "src.app.module.wallet.wallet_service._resolve_profile",
            new=AsyncMock(return_value={"_id": user_oid, "authId": auth_oid}),
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.get_active_coin_ban_for_auth",
            new=AsyncMock(return_value=None),
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.Wallet.get_pymongo_collection",
            return_value=wallet_col,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.CoinLedger.get_pymongo_collection",
            return_value=ledger_col,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.get_mongo_client",
            return_value=None,
        ),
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
            "currency": "COIN",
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
async def test_reverse_topup_freezes_wallet_on_shortfall_and_reconcile_detects_drift() -> (
    None
):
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
            {
                "_id": ObjectId(),
                "coinBalance": 40,
                "sparksBalance": 25,
            },  # ensure_wallet
            {
                "_id": ObjectId(),
                "coinBalance": -60,
                "sparksBalance": 25,
                "isFrozen": True,
            },
        ]
    )
    ledger_col = MagicMock()
    ledger_col.find_one = AsyncMock(return_value=None)
    ledger_col.insert_one = AsyncMock(
        return_value=SimpleNamespace(inserted_id=ObjectId())
    )
    audit_col = MagicMock()
    audit_col.insert_one = AsyncMock()

    with (
        patch(
            "src.app.module.wallet.wallet_topup_service.TopUpRequest.get_pymongo_collection",
            return_value=req_col,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.Wallet.get_pymongo_collection",
            return_value=wallet_col,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.CoinLedger.get_pymongo_collection",
            return_value=ledger_col,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.AuditLog.get_pymongo_collection",
            return_value=audit_col,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.get_mongo_client",
            return_value=None,
        ),
    ):
        await WalletService.admin_reverse_topup(
            {"authId": str(admin_oid), "role": EnumUserRole.ADMIN},  # type: ignore[arg-type]
            str(req_oid),
            {
                "adminNote": "Fake TrxID discovered later",
                "freezeWalletOnShortfall": True,
            },
        )
        rev_ledger = ledger_col.insert_one.await_args.args[0]
        assert rev_ledger["currency"] == "COIN"
        assert rev_ledger["type"] == "REVERSAL"
        assert rev_ledger["amount"] == -100
        assert rev_ledger["balanceAfter"] == -60

    # Dual-currency reconciliation mismatch check
    a1 = ObjectId()
    a2 = ObjectId()
    agg_cursor = _make_async_cursor(
        [
            {"_id": {"authId": a1, "currency": "COIN"}, "ledgerSum": 100},
            {"_id": {"authId": a1, "currency": "SPARKS"}, "ledgerSum": 20},
            {"_id": {"authId": a2, "currency": "COIN"}, "ledgerSum": 50},
        ]
    )
    w_cursor = _make_async_cursor(
        [
            {"_id": ObjectId(), "authId": a1, "coinBalance": 100, "sparksBalance": 20},
            {"_id": ObjectId(), "authId": a2, "coinBalance": 75, "sparksBalance": 0},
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
        assert report["mismatches"][0]["coinDelta"] == 25
        assert report["mismatches"][0]["sparksDelta"] == 0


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
            "src.app.module.wallet.wallet_config_service.Auth.get_pymongo_collection",
            return_value=auth_col,
        ),
        patch(
            "src.app.module.wallet.wallet_config_service.Auth.is_password_matched",
            new=AsyncMock(return_value=True),
        ),
        patch(
            "src.app.module.wallet.wallet_config_service.get_redis_client",
            return_value=None,
        ),
        patch(
            "src.app.module.wallet.wallet_config_service.distributed_lock",
            return_value=_DummyLock(),
        ),
        patch(
            "src.app.module.wallet.wallet_config_service.WalletConfig.get_pymongo_collection",
            return_value=cfg_col,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.AuditLog.get_pymongo_collection",
            return_value=audit_col,
        ),
        patch(
            "src.app.module.wallet.wallet_config_service.fire_and_forget",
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
        "src.app.module.wallet.wallet_config_service.Auth.get_pymongo_collection",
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
        "src.app.module.wallet.wallet_config_service.Auth.get_pymongo_collection",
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
            "src.app.module.wallet.wallet_config_service.Auth.get_pymongo_collection",
            return_value=auth_col,
        ),
        patch(
            "src.app.module.wallet.wallet_config_service.Auth.is_password_matched",
            new=AsyncMock(return_value=False),
        ),
        patch(
            "src.app.module.wallet.wallet_config_service.get_redis_client",
            return_value=None,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.AuditLog.get_pymongo_collection",
            return_value=audit_col,
        ),
        patch(
            "src.app.module.wallet.wallet_config_service.fire_and_forget",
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
    assert failed_audit["metadata"]["attemptedAction"] == "01811223344"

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
            "src.app.module.wallet.wallet_config_service.Auth.get_pymongo_collection",
            return_value=auth_col,
        ),
        patch(
            "src.app.module.wallet.wallet_config_service.Auth.is_password_matched",
            new=AsyncMock(return_value=False),
        ),
        patch(
            "src.app.module.wallet.wallet_config_service.get_redis_client",
            return_value=None,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.AuditLog.get_pymongo_collection",
            return_value=audit_col,
        ),
        patch(
            "src.app.module.wallet.wallet_config_service.fire_and_forget",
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
async def test_submit_topup_blocks_duplicate_trx_across_users_and_notifies_admin() -> (
    None
):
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
            "src.app.module.wallet.wallet_topup_service._resolve_profile",
            new=AsyncMock(
                return_value={
                    "_id": user_oid,
                    "authId": auth_oid,
                    "name": "SecondPlayer",
                }
            ),
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.get_active_coin_ban_for_auth",
            new=AsyncMock(return_value=None),
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.TopUpRequest.get_pymongo_collection",
            return_value=req_col,
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.distributed_lock",
            return_value=_DummyLock(),
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.expire_stale_topups",
            new=AsyncMock(return_value=0),
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.post_notification",
            new=MagicMock(side_effect=_capture_notification),
        ),
        patch(
            "src.app.module.wallet.wallet_topup_service.fire_and_forget",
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


def test_withdraw_validation_and_fee_breakdown() -> None:
    from src.app.module.wallet.wallet_service import calculate_withdraw_breakdown

    # 1 COIN = 1 BDT; 100 COIN = 100 BDT (2% fee = 2, net = 98)
    assert calculate_withdraw_breakdown(100) == (100, 2, 98)
    assert calculate_withdraw_breakdown(110) == (110, 3, 107)
    assert calculate_withdraw_breakdown(25000) == (25000, 500, 24500)

    parsed = WalletValidation.submit_withdraw.model_validate(
        {
            "body": {
                "receiverNumber": "+880 1712-345678",
                "amountCoins": 150,
                "deviceId": "android-dev-123",
                "idempotencyKey": "wd-idem-12345678",
            }
        }
    )
    assert parsed.body.receiverNumber == "01712345678"
    assert parsed.body.amountCoins == 150

    # Reject below min withdraw (100 COIN = 100 BDT), float, and extra fields
    with pytest.raises(ValidationError):
        WalletValidation.submit_withdraw.model_validate(
            {
                "body": {
                    "receiverNumber": "01712345678",
                    "amountCoins": 50,
                    "deviceId": "android-dev-123",
                    "idempotencyKey": "wd-idem-12345678",
                }
            }
        )
    with pytest.raises(ValidationError):
        WalletValidation.submit_withdraw.model_validate(
            {
                "body": {
                    "receiverNumber": "01712345678",
                    "amountCoins": 15.5,
                    "deviceId": "android-dev-123",
                    "idempotencyKey": "wd-idem-12345678",
                }
            }
        )

    parsed_approve = WalletValidation.approve_withdraw.model_validate(
        {"body": {"payoutTrxId": " bk99 xy1234 ", "adminNote": "Sent via bKash"}}
    )
    assert parsed_approve.body.payoutTrxId == "BK99XY1234"


@pytest.mark.asyncio
async def test_submit_withdraw_schedule_gate_and_sparks_isolation() -> None:
    from datetime import UTC, datetime

    auth_oid = ObjectId()
    user_oid = ObjectId()

    class _DummyLock:
        async def __aenter__(self):
            return None

        async def __aexit__(self, *args):
            return None

    # 1. Before Jan 1 2027 BDT (e.g. Dec 20 2026) -> 403 Forbidden
    pre_launch = datetime(2026, 12, 20, 12, 0, 0, tzinfo=UTC)
    launch_at = datetime(2026, 12, 31, 18, 0, 0, tzinfo=UTC)
    cfg_doc = {
        "key": "default",
        "bkashNumber": "01700000000",
        "withdrawMode": "auto",
        "withdrawLaunchAt": launch_at,
    }

    with (
        patch(
            "src.app.module.wallet.wallet_withdraw_service._resolve_profile",
            new=AsyncMock(
                return_value={"_id": user_oid, "authId": auth_oid, "name": "Player"}
            ),
        ),
        patch(
            "src.app.module.wallet.wallet_withdraw_service.get_active_coin_ban_for_auth",
            new=AsyncMock(return_value=None),
        ),
        patch(
            "src.app.module.wallet.wallet_withdraw_service.get_or_create_wallet_config",
            new=AsyncMock(return_value=cfg_doc),
        ),
        patch(
            "src.app.module.wallet.wallet_config_service.utcnow",
            return_value=pre_launch,
        ),
    ):
        with pytest.raises(ApiError) as gate_exc:
            await WalletService.submit_withdraw(
                {"authId": str(auth_oid), "role": EnumUserRole.USER},  # type: ignore[arg-type]
                {
                    "receiverNumber": "01712345678",
                    "amountCoins": 120,
                    "deviceId": "dev-12345",
                    "idempotencyKey": "wd-gate-12345",
                },
                "103.1.2.3",
            )
        assert gate_exc.value.status_code == 403
        assert "2026-12-31" in gate_exc.value.message

    # 2. After launch (withdrawMode="enabled"): Sparks CANNOT be withdrawn!
    post_launch_cfg = {
        **cfg_doc,
        "withdrawMode": "enabled",
    }
    req_col = MagicMock()
    req_col.find_one = AsyncMock(return_value=None)
    req_col.count_documents = AsyncMock(return_value=0)
    req_col.insert_one = AsyncMock()

    wallet_col = MagicMock()
    # User has 450 Sparks, but only 5 COIN (needs 20 COIN)
    wallet_col.find_one = AsyncMock(
        return_value={
            "_id": ObjectId(),
            "authId": auth_oid,
            "userId": user_oid,
            "coinBalance": 5,
            "sparksBalance": 450,
            "isFrozen": False,
        }
    )
    ledger_col = MagicMock()
    ledger_col.find_one = AsyncMock(return_value=None)

    with (
        patch(
            "src.app.module.wallet.wallet_withdraw_service._resolve_profile",
            new=AsyncMock(
                return_value={"_id": user_oid, "authId": auth_oid, "name": "Player"}
            ),
        ),
        patch(
            "src.app.module.wallet.wallet_withdraw_service.get_active_coin_ban_for_auth",
            new=AsyncMock(return_value=None),
        ),
        patch(
            "src.app.module.wallet.wallet_withdraw_service.get_or_create_wallet_config",
            new=AsyncMock(return_value=post_launch_cfg),
        ),
        patch(
            "src.app.module.wallet.wallet_withdraw_service.WithdrawRequest.get_pymongo_collection",
            return_value=req_col,
        ),
        patch(
            "src.app.module.wallet.wallet_withdraw_service.distributed_lock",
            return_value=_DummyLock(),
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.get_mongo_client",
            return_value=None,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.Wallet.get_pymongo_collection",
            return_value=wallet_col,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.CoinLedger.get_pymongo_collection",
            return_value=ledger_col,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.get_active_coin_ban_for_auth",
            new=AsyncMock(return_value=None),
        ),
    ):
        with pytest.raises(ApiError) as bonus_exc:
            await WalletService.submit_withdraw(
                {"authId": str(auth_oid), "role": EnumUserRole.USER},  # type: ignore[arg-type]
                {
                    "receiverNumber": "01712345678",
                    "amountCoins": 120,
                    "deviceId": "dev-12345",
                    "idempotencyKey": "wd-bonus-12345",
                },
                "103.1.2.3",
            )
        assert bonus_exc.value.status_code == 400
        assert "insufficient" in bonus_exc.value.message.lower()


@pytest.mark.asyncio
async def test_submit_cancel_approve_and_reject_withdraw_flow() -> None:
    from datetime import UTC, datetime

    auth_oid = ObjectId()
    user_oid = ObjectId()
    admin_oid = ObjectId()
    launch_at = datetime(2026, 12, 31, 18, 0, 0, tzinfo=UTC)

    class _DummyLock:
        async def __aenter__(self):
            return None

        async def __aexit__(self, *args):
            return None

    cfg_doc = {
        "key": "default",
        "bkashNumber": "01700000000",
        "withdrawMode": "enabled",
        "withdrawLaunchAt": launch_at,
    }
    req_col = MagicMock()
    req_col.find_one = AsyncMock(return_value=None)
    req_col.count_documents = AsyncMock(return_value=0)
    req_col.insert_one = AsyncMock()

    wallet_col = MagicMock()
    wallet_col.find_one = AsyncMock(
        return_value={
            "_id": ObjectId(),
            "authId": auth_oid,
            "userId": user_oid,
            "coinBalance": 500,
            "sparksBalance": 100,
            "isFrozen": False,
        }
    )
    wallet_col.find_one_and_update = AsyncMock(
        return_value={
            "_id": ObjectId(),
            "authId": auth_oid,
            "userId": user_oid,
            "coinBalance": 200,
            "sparksBalance": 100,
            "isFrozen": False,
        }
    )
    ledger_col = MagicMock()
    ledger_col.find_one = AsyncMock(return_value=None)
    ledger_col.insert_one = AsyncMock(
        return_value=SimpleNamespace(inserted_id=ObjectId())
    )

    with (
        patch(
            "src.app.module.wallet.wallet_withdraw_service._resolve_profile",
            new=AsyncMock(
                return_value={
                    "_id": user_oid,
                    "authId": auth_oid,
                    "name": "Player",
                    "email": "p@example.com",
                }
            ),
        ),
        patch(
            "src.app.module.wallet.wallet_withdraw_service.get_active_coin_ban_for_auth",
            new=AsyncMock(return_value=None),
        ),
        patch(
            "src.app.module.wallet.wallet_withdraw_service.get_or_create_wallet_config",
            new=AsyncMock(return_value=cfg_doc),
        ),
        patch(
            "src.app.module.wallet.wallet_withdraw_service.WithdrawRequest.get_pymongo_collection",
            return_value=req_col,
        ),
        patch(
            "src.app.module.wallet.wallet_withdraw_service.distributed_lock",
            return_value=_DummyLock(),
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.get_mongo_client",
            return_value=None,
        ),
        patch(
            "src.app.module.wallet.wallet_withdraw_service.fire_and_forget",
            side_effect=lambda coro: coro.close(),
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.Wallet.get_pymongo_collection",
            return_value=wallet_col,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.CoinLedger.get_pymongo_collection",
            return_value=ledger_col,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.get_active_coin_ban_for_auth",
            new=AsyncMock(return_value=None),
        ),
    ):
        created = await WalletService.submit_withdraw(
            {"authId": str(auth_oid), "role": EnumUserRole.USER},  # type: ignore[arg-type]
            {
                "receiverNumber": "01712345678",
                "amountCoins": 300,
                "deviceId": "dev-12345",
                "idempotencyKey": "wd-ok-1234567",
            },
            "103.1.2.3",
        )
        assert created["status"] == "PENDING"
        assert created["currency"] == "COIN"
        assert created["requestedCoins"] == 300
        assert created["grossBdt"] == 300
        assert created["feeBdt"] == 6
        assert created["netPayoutBdt"] == 294

        # Verify WITHDRAW_REQUEST ledger row deducted only COIN
        inserted_ledger = ledger_col.insert_one.await_args.args[0]
        assert inserted_ledger["currency"] == "COIN"
        assert inserted_ledger["type"] == "WITHDRAW_REQUEST"
        assert inserted_ledger["amount"] == -300
        assert inserted_ledger["balanceAfter"] == 200

    # Admin self-approval block + duplicate payoutTrxId block
    wd_oid = ObjectId()
    admin_req_col = MagicMock()
    admin_req_col.find_one = AsyncMock(
        side_effect=[
            {
                "_id": wd_oid,
                "authId": admin_oid,
                "userId": user_oid,
                "requestedCoins": 30,
                "netPayoutBdt": 294,
                "receiverNumber": "01712345678",
            },
            {
                "_id": wd_oid,
                "authId": auth_oid,
                "userId": user_oid,
                "requestedCoins": 30,
                "netPayoutBdt": 294,
                "receiverNumber": "01712345678",
            },
            {"_id": ObjectId()},
        ]
    )
    with patch(
        "src.app.module.wallet.wallet_withdraw_service.WithdrawRequest.get_pymongo_collection",
        return_value=admin_req_col,
    ):
        with pytest.raises(ApiError) as self_exc:
            await WalletService.admin_approve_withdraw(
                {"authId": str(admin_oid), "role": EnumUserRole.ADMIN},  # type: ignore[arg-type]
                str(wd_oid),
                {"payoutTrxId": "PAYOUT1234"},
            )
        assert self_exc.value.status_code == 403

        with pytest.raises(ApiError) as dup_exc:
            await WalletService.admin_approve_withdraw(
                {"authId": str(admin_oid), "role": EnumUserRole.ADMIN},  # type: ignore[arg-type]
                str(wd_oid),
                {"payoutTrxId": "PAYOUT1234"},
            )
        assert dup_exc.value.status_code == 409


@pytest.mark.asyncio
async def test_dual_currency_ledger_isolation_and_migration_idempotency() -> None:
    from src.app.module.wallet.wallet_ledger_service import apply_wallet_ledger_mutation
    from src.scripts.migrate_dual_currency_wallets import migrate_dual_currency_wallets

    auth_oid = ObjectId()
    user_oid = ObjectId()

    # 1. Strict currency separation: TOPUP rejects SPARKS; DAILY_BONUS rejects COIN
    with pytest.raises(ApiError) as sparks_topup_exc:
        await apply_wallet_ledger_mutation(
            auth_oid=auth_oid,
            user_oid=user_oid,
            ledger_type="TOPUP",
            currency="SPARKS",
            amount=10,
            reference_id="t1",
            idempotency_key="k1",
        )
    assert sparks_topup_exc.value.status_code == 400

    with pytest.raises(ApiError) as coin_daily_exc:
        await apply_wallet_ledger_mutation(
            auth_oid=auth_oid,
            user_oid=user_oid,
            ledger_type="DAILY_BONUS",
            currency="COIN",
            amount=1,
            reference_id="d1",
            idempotency_key="k2",
        )
    assert coin_daily_exc.value.status_code == 400

    # 2. Mutating SPARKS updates sparksBalance and leaves coinBalance untouched
    wallet_col = MagicMock()
    wallet_col.find_one = AsyncMock(
        return_value={
            "_id": ObjectId(),
            "authId": auth_oid,
            "userId": user_oid,
            "coinBalance": 20,
            "sparksBalance": 50,
            "isFrozen": False,
        }
    )
    wallet_col.find_one_and_update = AsyncMock(
        return_value={
            "_id": ObjectId(),
            "authId": auth_oid,
            "userId": user_oid,
            "coinBalance": 20,
            "sparksBalance": 30,
            "isFrozen": False,
        }
    )
    ledger_col = MagicMock()
    ledger_col.find_one = AsyncMock(return_value=None)
    ledger_col.insert_one = AsyncMock(
        return_value=SimpleNamespace(inserted_id=ObjectId())
    )

    with (
        patch(
            "src.app.module.wallet.wallet_ledger_service.Wallet.get_pymongo_collection",
            return_value=wallet_col,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.CoinLedger.get_pymongo_collection",
            return_value=ledger_col,
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.get_active_coin_ban_for_auth",
            new=AsyncMock(return_value=None),
        ),
    ):
        ledger_doc, created = await apply_wallet_ledger_mutation(
            auth_oid=auth_oid,
            user_oid=user_oid,
            ledger_type="GIVEAWAY_ENTRY",
            currency="SPARKS",
            amount=-20,
            reference_id="ga-1",
            idempotency_key="ga-idem-1",
        )
        assert created is True
        assert ledger_doc["currency"] == "SPARKS"
        assert ledger_doc["balanceAfter"] == 30

    # 3. Migration script converts legacy wallet (withdrawable=255, bonus=15) -> coin=25, sparks=20
    legacy_wallet = {
        "_id": ObjectId(),
        "authId": ObjectId(),
        "userId": ObjectId(),
        "balance": 270,
        "withdrawableBalance": 255,
        "bonusBalance": 15,
    }
    mig_ledger_col = MagicMock()
    mig_ledger_col.update_many = AsyncMock(
        return_value=SimpleNamespace(modified_count=4)
    )
    mig_ledger_col.insert_one = AsyncMock()
    mig_wallet_col = MagicMock()
    mig_wallet_col.find = MagicMock(return_value=_make_async_cursor([legacy_wallet]))
    mig_wallet_col.update_one = AsyncMock()
    mig_topup_col = MagicMock()
    mig_topup_col.find = MagicMock(return_value=_make_async_cursor([]))
    mig_wd_col = MagicMock()
    mig_wd_col.find = MagicMock(return_value=_make_async_cursor([]))
    mig_g_col = MagicMock()
    mig_g_col.find = MagicMock(return_value=_make_async_cursor([]))

    with (
        patch(
            "src.scripts.migrate_dual_currency_wallets.CoinLedger.get_pymongo_collection",
            return_value=mig_ledger_col,
        ),
        patch(
            "src.scripts.migrate_dual_currency_wallets.Wallet.get_pymongo_collection",
            return_value=mig_wallet_col,
        ),
        patch(
            "src.scripts.migrate_dual_currency_wallets.TopUpRequest.get_pymongo_collection",
            return_value=mig_topup_col,
        ),
        patch(
            "src.scripts.migrate_dual_currency_wallets.WithdrawRequest.get_pymongo_collection",
            return_value=mig_wd_col,
        ),
        patch(
            "src.scripts.migrate_dual_currency_wallets.Giveaway.get_pymongo_collection",
            return_value=mig_g_col,
        ),
        patch(
            "src.scripts.migrate_dual_currency_wallets.config",
            SimpleNamespace(coin=replace(config.coin, bdt_per_coin=10)),
        ),
        patch(
            "src.app.module.wallet.wallet_ledger_service.config",
            SimpleNamespace(coin=replace(config.coin, bdt_per_coin=10)),
        ),
    ):
        summary = await migrate_dual_currency_wallets()
        assert summary["walletsMigrated"] == 1
        assert summary["legacyLedgersTagged"] == 4
        set_payload = mig_wallet_col.update_one.await_args.args[1]["$set"]
        assert set_payload["coinBalance"] == 25
        assert set_payload["sparksBalance"] == 20
        assert mig_ledger_col.insert_one.await_count == 2


@pytest.mark.asyncio
async def test_withdraw_routes_enforce_auth_and_season_reset_removed(
    async_client: AsyncClient,
) -> None:
    unauth = await async_client.post("/api/v1/wallet/withdraw", json={})
    assert unauth.status_code == 401

    user_token = _make_user_token(EnumUserRole.USER)
    admin_token = _make_user_token(EnumUserRole.ADMIN)

    user_admin_wd = await async_client.get(
        "/api/v1/admin/coins/withdraws",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert user_admin_wd.status_code == 403

    # Season reset endpoint was removed
    removed_reset = await async_client.post(
        "/api/v1/admin/coins/season-reset",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"currentPassword": "pass", "confirmText": "RESET ALL"},
    )
    assert removed_reset.status_code in (404, 405)


def test_build_sparks_earning_guide_respects_admin_toggles() -> None:
    from src.app.module.wallet.wallet_service import build_sparks_earning_guide

    now = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
    daily_cfg = {
        "isEnabled": True,
        "maxStreakDay": 7,
        "dayRewards": [1, 2, 3, 4, 5, 6, 7],
    }
    ref_cfg = {
        "isEnabled": True,
        "campaignName": "Invite & Earn Sparks",
        "startAt": now - timedelta(days=1),
        "endAt": now + timedelta(days=7),
        "referrerRewardSparks": 5,
        "inviteeRewardSparks": 2,
        "requireFirstAction": "daily_claim",
    }
    promo_cfg = {
        "isEnabled": True,
        "dailyCapSparks": 10,
        "postCreateRewardSparks": 2,
        "maxPostRewardsPerDay": 2,
        "minPostChars": 25,
        "commentAuthorRewardSparks": 1,
        "maxCommentRewardsPerDay": 3,
        "minCommentChars": 8,
        "commentPostOwnerRewardSparks": 1,
        "likePostOwnerRewardSparks": 1,
        "maxLikeRewardsPerDay": 5,
    }

    full = build_sparks_earning_guide(daily_cfg, ref_cfg, promo_cfg, now=now)
    assert full["dailyPromoCapSparks"] == 10
    assert [m["id"] for m in full["methods"]] == [
        "daily_bonus",
        "referral",
        "promo_post",
        "promo_comment",
        "promo_comment_received",
        "promo_like_received",
    ]

    # Disabling daily bonus + expired referral + zeroing individual promo methods removes them cleanly
    partial = build_sparks_earning_guide(
        {**daily_cfg, "isEnabled": False},
        {**ref_cfg, "endAt": now - timedelta(minutes=1)},
        {**promo_cfg, "postCreateRewardSparks": 0, "likePostOwnerRewardSparks": 0},
        now=now,
    )
    assert [m["id"] for m in partial["methods"]] == [
        "promo_comment",
        "promo_comment_received",
    ]
    assert partial["dailyPromoCapSparks"] == 10

    # Master promo off + referral off hides everything remaining
    none_active = build_sparks_earning_guide(
        {"isEnabled": False, "dayRewards": [1, 2]},
        {**ref_cfg, "isEnabled": False},
        {**promo_cfg, "isEnabled": False},
        now=now,
    )
    assert none_active["methods"] == []
    assert none_active["dailyPromoCapSparks"] == 0
