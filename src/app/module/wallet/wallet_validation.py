"""Validation schemas for bKash Top-Up (COIN), Withdraw (COIN), and Fraud Bans."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.config import config

_BD_PHONE_RE = re.compile(r"^01[3-9]\d{8}$")
_TRX_ID_RE = re.compile(r"^[A-Z0-9]{8,12}$")
_DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{4,128}$")


def normalize_bd_phone(raw: object, field_label: str = "Sender number") -> str:
    if not isinstance(raw, str):
        raise ValueError(f"{field_label} must be a string")
    digits = re.sub(r"[\s\-()]+", "", raw.strip())
    if digits.startswith("+880"):
        digits = "0" + digits[4:]
    elif digits.startswith("880"):
        digits = "0" + digits[3:]
    if not _BD_PHONE_RE.fullmatch(digits):
        raise ValueError(
            f"{field_label} must be a valid Bangladeshi mobile number (01XXXXXXXXX)"
        )
    return digits


def normalize_trx_id(raw: object) -> str:
    if not isinstance(raw, str):
        raise ValueError("TrxID must be a string")
    cleaned = re.sub(r"\s+", "", raw.strip()).upper()
    if not _TRX_ID_RE.fullmatch(cleaned):
        raise ValueError("bKash TrxID must be 8 to 12 alphanumeric characters")
    return cleaned


class SubmitTopUpBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    senderNumber: str
    trxId: str
    amountBdt: int = Field(
        ...,
        ge=config.coin.min_topup_bdt,
        le=config.coin.max_topup_bdt,
    )
    deviceId: str = Field(..., min_length=4, max_length=128)
    idempotencyKey: str = Field(..., min_length=8, max_length=64)

    @field_validator("senderNumber", mode="before")
    @classmethod
    def check_sender(cls, v: object) -> str:
        return normalize_bd_phone(v)

    @field_validator("trxId", mode="before")
    @classmethod
    def check_trx_id(cls, v: object) -> str:
        return normalize_trx_id(v)

    @field_validator("amountBdt", mode="before")
    @classmethod
    def reject_float_amount(cls, v: object) -> int:
        if isinstance(v, bool) or isinstance(v, float):
            raise ValueError("amountBdt must be a whole integer")
        if isinstance(v, str) and not v.strip().isdigit():
            raise ValueError("amountBdt must be a whole integer")
        if isinstance(v, (int, str)):
            val = int(v)
            bdt_per_coin = max(1, config.coin.bdt_per_coin)
            if val % bdt_per_coin != 0:
                raise ValueError(
                    f"amountBdt must be a multiple of {bdt_per_coin} BDT ({bdt_per_coin} BDT = 1 {config.coin.coin_name})"
                )
            return val
        raise ValueError("amountBdt must be a whole integer")

    @field_validator("deviceId", mode="before")
    @classmethod
    def clean_device_id(cls, v: object) -> str:
        if not isinstance(v, str):
            raise ValueError("deviceId is required")
        cleaned = v.strip()
        if not _DEVICE_ID_RE.fullmatch(cleaned):
            raise ValueError("Invalid deviceId format")
        return cleaned

    @field_validator("idempotencyKey", mode="before")
    @classmethod
    def clean_idempotency(cls, v: object) -> str:
        if not isinstance(v, str) or not v.strip():
            raise ValueError("idempotencyKey is required")
        return v.strip()


class SubmitTopUp(BaseModel):
    body: SubmitTopUpBody


class ApproveTopUpBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approvedCoins: int | None = Field(
        default=None, ge=1, le=config.coin.max_approved_coins
    )
    adminNote: str | None = Field(default=None, max_length=500)

    @field_validator("approvedCoins", mode="before")
    @classmethod
    def check_int_coins(cls, v: object) -> int | None:
        if v is None or v == "":
            return None
        if isinstance(v, bool) or isinstance(v, float):
            raise ValueError("approvedCoins must be a whole integer")
        if isinstance(v, (int, str)):
            return int(v)
        raise ValueError("approvedCoins must be a whole integer")

    @field_validator("adminNote")
    @classmethod
    def clean_note(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class ApproveTopUp(BaseModel):
    body: ApproveTopUpBody = Field(default_factory=ApproveTopUpBody)


class RejectTopUpBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    adminNote: str | None = Field(default=None, max_length=500)

    @field_validator("adminNote")
    @classmethod
    def clean_note(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class RejectTopUp(BaseModel):
    body: RejectTopUpBody = Field(default_factory=RejectTopUpBody)


class ReopenTopUpBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    adminNote: str | None = Field(default=None, max_length=500)


class ReopenTopUp(BaseModel):
    body: ReopenTopUpBody = Field(default_factory=ReopenTopUpBody)


class ReverseTopUpBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    adminNote: str = Field(..., min_length=3, max_length=500)
    freezeWalletOnShortfall: bool = True

    @field_validator("adminNote")
    @classmethod
    def clean_note(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("adminNote must be at least 3 characters")
        return cleaned


class ReverseTopUp(BaseModel):
    body: ReverseTopUpBody


class ReassignTopUpBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    targetUserId: str = Field(..., min_length=12, max_length=64)
    adminNote: str = Field(..., min_length=3, max_length=500)


class ReassignTopUp(BaseModel):
    body: ReassignTopUpBody


class CreateCoinBanBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    targetAuthId: str = Field(..., min_length=12, max_length=64)
    deviceId: str | None = Field(default=None, max_length=128)
    banDevice: bool = True
    durationHours: int | None = Field(default=24, ge=1, le=24 * 365 * 5)
    reason: str = Field(..., min_length=3, max_length=500)
    autoRejectPending: bool = True

    @model_validator(mode="after")
    def validate_device_ban(self) -> "CreateCoinBanBody":
        if not self.banDevice:
            self.deviceId = None
        elif self.deviceId is not None:
            self.deviceId = self.deviceId.strip() or None
        self.reason = self.reason.strip()
        if len(self.reason) < 3:
            raise ValueError("Reason must be at least 3 characters")
        return self


class CreateCoinBan(BaseModel):
    body: CreateCoinBanBody


class UnbanCoinBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revokeNote: str | None = Field(default=None, max_length=500)


class UnbanCoin(BaseModel):
    body: UnbanCoinBody = Field(default_factory=UnbanCoinBody)


class AdminAdjustBalanceBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    targetAuthId: str = Field(..., min_length=12, max_length=64)
    amount: int = Field(..., ge=-100000, le=100000)
    currency: Literal["COIN", "SPARKS"] = "COIN"
    unfreezeWallet: bool = False
    note: str = Field(..., min_length=3, max_length=500)
    idempotencyKey: str = Field(..., min_length=8, max_length=64)

    @model_validator(mode="after")
    def non_zero(self) -> "AdminAdjustBalanceBody":
        if self.amount == 0:
            raise ValueError("Adjustment amount cannot be zero")
        self.note = self.note.strip()
        return self


class AdminAdjustBalance(BaseModel):
    body: AdminAdjustBalanceBody


class UpdateWalletConfigBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bkashNumber: str | None = None
    withdrawMode: Literal["auto", "enabled", "paused"] | None = None
    currentPassword: str = Field(..., min_length=1, max_length=128)

    @field_validator("bkashNumber", mode="before")
    @classmethod
    def check_bkash_number(cls, v: object) -> str | None:
        if v is None or v == "":
            return None
        return normalize_bd_phone(v, "bKash number")

    @field_validator("currentPassword", mode="before")
    @classmethod
    def check_current_password(cls, v: object) -> str:
        if not isinstance(v, str) or not v:
            raise ValueError("Super Admin password is required to update wallet config")
        if len(v) > 128:
            raise ValueError("Password is too long")
        return v

    @model_validator(mode="after")
    def require_at_least_one_setting(self) -> "UpdateWalletConfigBody":
        if self.bkashNumber is None and self.withdrawMode is None:
            raise ValueError("Provide bkashNumber or withdrawMode to update")
        return self


class UpdateWalletConfig(BaseModel):
    body: UpdateWalletConfigBody


def _min_withdraw_coins() -> int:
    rate = max(1, config.coin.bdt_per_coin)
    return max(1, (config.coin.min_withdraw_bdt + rate - 1) // rate)


def _max_withdraw_coins() -> int:
    rate = max(1, config.coin.bdt_per_coin)
    return max(_min_withdraw_coins(), config.coin.max_withdraw_bdt // rate)


class SubmitWithdrawBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    receiverNumber: str
    amountCoins: int
    deviceId: str = Field(..., min_length=4, max_length=128)
    idempotencyKey: str = Field(..., min_length=8, max_length=64)

    @field_validator("receiverNumber", mode="before")
    @classmethod
    def check_receiver(cls, v: object) -> str:
        return normalize_bd_phone(v, "Receiving bKash number")

    @field_validator("amountCoins", mode="before")
    @classmethod
    def reject_float_coins(cls, v: object) -> int:
        if isinstance(v, bool) or isinstance(v, float):
            raise ValueError("amountCoins must be a whole integer")
        if isinstance(v, str) and not v.strip().isdigit():
            raise ValueError("amountCoins must be a whole integer")
        if isinstance(v, (int, str)):
            val = int(v)
            min_c = _min_withdraw_coins()
            max_c = _max_withdraw_coins()
            if val < min_c or val > max_c:
                raise ValueError(
                    f"amountCoins must be between {min_c} and {max_c} {config.coin.coin_name}"
                )
            return val
        raise ValueError("amountCoins must be a whole integer")

    @field_validator("deviceId", mode="before")
    @classmethod
    def clean_withdraw_device_id(cls, v: object) -> str:
        if not isinstance(v, str):
            raise ValueError("deviceId is required")
        cleaned = v.strip()
        if not _DEVICE_ID_RE.fullmatch(cleaned):
            raise ValueError("Invalid deviceId format")
        return cleaned

    @field_validator("idempotencyKey", mode="before")
    @classmethod
    def clean_withdraw_idempotency(cls, v: object) -> str:
        if not isinstance(v, str) or not v.strip():
            raise ValueError("idempotencyKey is required")
        return v.strip()


class SubmitWithdraw(BaseModel):
    body: SubmitWithdrawBody


class ApproveWithdrawBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payoutTrxId: str
    adminNote: str | None = Field(default=None, max_length=500)

    @field_validator("payoutTrxId", mode="before")
    @classmethod
    def check_payout_trx_id(cls, v: object) -> str:
        return normalize_trx_id(v)

    @field_validator("adminNote")
    @classmethod
    def clean_approve_note(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class ApproveWithdraw(BaseModel):
    body: ApproveWithdrawBody


class RejectWithdrawBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    adminNote: str = Field(..., min_length=3, max_length=500)

    @field_validator("adminNote")
    @classmethod
    def clean_reject_note(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("adminNote must be at least 3 characters")
        return cleaned


class RejectWithdraw(BaseModel):
    body: RejectWithdrawBody


class WalletValidation:
    submit_topup = SubmitTopUp
    approve_topup = ApproveTopUp
    reject_topup = RejectTopUp
    reopen_topup = ReopenTopUp
    reverse_topup = ReverseTopUp
    reassign_topup = ReassignTopUp
    create_ban = CreateCoinBan
    unban = UnbanCoin
    adjust_balance = AdminAdjustBalance
    update_config = UpdateWalletConfig
    submit_withdraw = SubmitWithdraw
    approve_withdraw = ApproveWithdraw
    reject_withdraw = RejectWithdraw
