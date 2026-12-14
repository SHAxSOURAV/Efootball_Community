"""Pydantic v2 Validation Schemas for Giveaway Endpoints."""

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.app.module.user.user_validation import validate_cloudinary_image_url
from src.config import config
from src.util.text_validators import reject_emojis

_DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{4,128}$")


def _clean_opt(v: str | None) -> str | None:
    if v is None:
        return None
    cleaned = v.strip()
    return cleaned or None


class CreateGiveawayBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=3, max_length=140)
    description: str | None = Field(default=None, max_length=2000)
    rules: str | None = Field(default=None, max_length=3000)
    prizeSummary: str = Field(..., min_length=2, max_length=200)
    efootballId: str | None = Field(default=None, max_length=64)
    gameplanScreenshot: str | None = None
    currencyMode: Literal["sparks_and_coin", "coin_only"] = "sparks_and_coin"
    entryPriceSparks: int = Field(default=10, ge=0, le=100000)
    entryPriceCoins: int | None = Field(default=None, ge=0, le=10000)
    maxEntriesPerUser: int | None = Field(default=None, ge=1, le=100000)
    maxEntriesPerRequest: int = Field(default=100, ge=1, le=100)
    winnerCount: int = Field(default=1, ge=1, le=20)
    requireVerifiedEmail: bool = True
    minAccountAgeHours: int = Field(default=0, ge=0, le=8760)
    allowMultipleWinsPerUser: bool = False
    startAt: datetime
    endAt: datetime
    publishNow: bool = False

    @field_validator("title", "prizeSummary")
    @classmethod
    def clean_required(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Field cannot be empty")
        return cleaned

    @field_validator("description", "rules", "efootballId")
    @classmethod
    def clean_optional(cls, v: str | None) -> str | None:
        return _clean_opt(v)

    @field_validator("gameplanScreenshot")
    @classmethod
    def check_screenshot(cls, v: str | None) -> str | None:
        cleaned = _clean_opt(v)
        if not cleaned:
            return None
        return validate_cloudinary_image_url(cleaned, "Gameplan screenshot")

    @model_validator(mode="after")
    def check_dates_and_caps(self) -> "CreateGiveawayBody":
        if self.endAt <= self.startAt:
            raise ValueError("endAt must be after startAt")
        if (
            self.maxEntriesPerUser is not None
            and self.maxEntriesPerRequest > self.maxEntriesPerUser
        ):
            self.maxEntriesPerRequest = self.maxEntriesPerUser

        sparks_per_coin = max(1, config.coin.sparks_per_coin)
        if self.currencyMode == "coin_only":
            if self.entryPriceCoins is None or self.entryPriceCoins < 1:
                raise ValueError(
                    "COIN-only giveaways require entryPriceCoins >= 1"
                )
            self.entryPriceSparks = 0
        else:
            if self.entryPriceSparks == 0:
                if self.entryPriceCoins is not None and self.entryPriceCoins > 0:
                    self.entryPriceSparks = self.entryPriceCoins * sparks_per_coin
                else:
                    self.entryPriceCoins = 0
            else:
                if self.entryPriceSparks % sparks_per_coin != 0:
                    raise ValueError(
                        f"entryPriceSparks must be a multiple of {sparks_per_coin} (1 {config.coin.coin_name} = {sparks_per_coin} {config.coin.sparks_name})"
                    )
                derived_coins = self.entryPriceSparks // sparks_per_coin
                if self.entryPriceCoins is not None and self.entryPriceCoins != derived_coins:
                    raise ValueError(
                        f"entryPriceCoins must equal entryPriceSparks / {sparks_per_coin} ({derived_coins})"
                    )
                self.entryPriceCoins = derived_coins
        return self


class CreateGiveaway(BaseModel):
    body: CreateGiveawayBody


class UpdateGiveawayBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=3, max_length=140)
    description: str | None = Field(default=None, max_length=2000)
    rules: str | None = Field(default=None, max_length=3000)
    prizeSummary: str | None = Field(default=None, min_length=2, max_length=200)
    efootballId: str | None = Field(default=None, max_length=64)
    gameplanScreenshot: str | None = None
    currencyMode: Literal["sparks_and_coin", "coin_only"] | None = None
    entryPriceSparks: int | None = Field(default=None, ge=0, le=100000)
    entryPriceCoins: int | None = Field(default=None, ge=0, le=10000)
    maxEntriesPerUser: int | None = Field(default=None, ge=1, le=100000)
    clearMaxEntriesPerUser: bool = False
    maxEntriesPerRequest: int | None = Field(default=None, ge=1, le=100)
    winnerCount: int | None = Field(default=None, ge=1, le=20)
    requireVerifiedEmail: bool | None = None
    minAccountAgeHours: int | None = Field(default=None, ge=0, le=8760)
    startAt: datetime | None = None
    endAt: datetime | None = None

    @field_validator("title", "prizeSummary", "description", "rules", "efootballId")
    @classmethod
    def clean_opt_text(cls, v: str | None) -> str | None:
        return _clean_opt(v)

    @field_validator("gameplanScreenshot")
    @classmethod
    def check_screenshot(cls, v: str | None) -> str | None:
        cleaned = _clean_opt(v)
        if not cleaned:
            return None
        return validate_cloudinary_image_url(cleaned, "Gameplan screenshot")


class UpdateGiveaway(BaseModel):
    body: UpdateGiveawayBody


class EnterGiveawayBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entryCount: int = Field(default=1, ge=1, le=100)
    payWith: Literal["SPARKS", "COIN"] = "SPARKS"
    idempotencyKey: str = Field(..., min_length=8, max_length=64)
    deviceId: str | None = Field(default=None, max_length=128)
    userEfootballId: str | None = Field(default=None, max_length=64)

    @field_validator("entryCount", mode="before")
    @classmethod
    def ensure_int(cls, v: object) -> int:
        if isinstance(v, bool | float):
            raise ValueError("entryCount must be a whole integer")
        if isinstance(v, int):
            return v
        if isinstance(v, str) and v.strip().isdigit():
            return int(v.strip())
        raise ValueError("entryCount must be a whole integer")

    @field_validator("payWith", mode="before")
    @classmethod
    def normalize_pay_with(cls, v: object) -> str:
        if v is None:
            return "SPARKS"
        if not isinstance(v, str):
            raise ValueError("payWith must be SPARKS or COIN")
        cleaned = v.strip().upper()
        if cleaned not in ("SPARKS", "COIN"):
            raise ValueError("payWith must be SPARKS or COIN")
        return cleaned

    @field_validator("idempotencyKey")
    @classmethod
    def clean_idem(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 8:
            raise ValueError("idempotencyKey must be at least 8 characters")
        return cleaned

    @field_validator("deviceId")
    @classmethod
    def clean_device(cls, v: str | None) -> str | None:
        cleaned = _clean_opt(v)
        if not cleaned:
            return None
        if not _DEVICE_ID_RE.fullmatch(cleaned):
            raise ValueError("Invalid deviceId format")
        return cleaned

    @field_validator("userEfootballId")
    @classmethod
    def clean_efootball_id(cls, v: str | None) -> str | None:
        cleaned = _clean_opt(v)
        if not cleaned:
            return None
        return reject_emojis(cleaned, "eFootball ID")


class EnterGiveaway(BaseModel):
    body: EnterGiveawayBody


class ClaimPrizeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    efootballId: str = Field(..., min_length=3, max_length=64)

    @field_validator("efootballId")
    @classmethod
    def clean_id(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("eFootball ID must be at least 3 characters")
        return reject_emojis(cleaned, "eFootball ID")


class ClaimPrize(BaseModel):
    body: ClaimPrizeBody


class CancelGiveawayBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("Cancellation reason must be at least 3 characters")
        return cleaned


class CancelGiveaway(BaseModel):
    body: CancelGiveawayBody


class DeliverPrizeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=500)


class DeliverPrize(BaseModel):
    body: DeliverPrizeBody = Field(default_factory=DeliverPrizeBody)


class RevokeWinnerBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=3, max_length=500)
    redraw: bool = True

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("Revoke reason must be at least 3 characters")
        return cleaned


class RevokeWinner(BaseModel):
    body: RevokeWinnerBody


class WinnerChatBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=1, max_length=2000)

    @field_validator("message")
    @classmethod
    def clean_msg(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Message cannot be empty")
        return cleaned


class WinnerChat(BaseModel):
    body: WinnerChatBody


class GiveawayValidation:
    create_giveaway = CreateGiveaway
    update_giveaway = UpdateGiveaway
    enter_giveaway = EnterGiveaway
    claim_prize = ClaimPrize
    cancel_giveaway = CancelGiveaway
    deliver_prize = DeliverPrize
    revoke_winner = RevokeWinner
    winner_chat = WinnerChat
