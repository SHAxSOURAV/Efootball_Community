"""Pydantic v2 Validation Schemas for Referral & Daily Bonus Endpoints."""

import re
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_DOMAIN_RE = re.compile(
    r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
)
_DATE_STR_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{4,128}$")


class ClaimDailyBonusBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deviceId: str | None = Field(default=None, max_length=128)

    @field_validator("deviceId")
    @classmethod
    def clean_device(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            return None
        if not _DEVICE_ID_RE.fullmatch(cleaned):
            raise ValueError("Invalid deviceId format")
        return cleaned


class ClaimDailyBonus(BaseModel):
    body: ClaimDailyBonusBody = Field(default_factory=ClaimDailyBonusBody)


class UpdateReferralConfigBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    isEnabled: bool | None = None
    campaignName: str | None = Field(default=None, min_length=2, max_length=100)
    startAt: datetime | None = None
    endAt: datetime | None = None
    clearDates: bool = False
    referrerRewardSparks: int | None = Field(default=None, ge=0, le=1000)
    inviteeRewardSparks: int | None = Field(default=None, ge=0, le=1000)
    requireFirstAction: Literal[
        "none", "daily_claim", "giveaway_entry", "post_create"
    ] | None = None
    maxRewardedPerUserDaily: int | None = Field(default=None, ge=1, le=500)
    maxRewardedPerUserTotal: int | None = Field(default=None, ge=1, le=10000)
    maxSignupsPerDevice: int | None = Field(default=None, ge=1, le=20)
    maxSignupsPerIpHourly: int | None = Field(default=None, ge=1, le=100)
    clawbackOnBan: bool | None = None

    @model_validator(mode="after")
    def validate_window(self) -> "UpdateReferralConfigBody":
        if self.startAt and self.endAt and self.endAt <= self.startAt:
            raise ValueError("endAt must be after startAt")
        return self


class UpdateReferralConfig(BaseModel):
    body: UpdateReferralConfigBody


class AddBlockedDomainBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain: str = Field(..., min_length=3, max_length=120)

    @field_validator("domain")
    @classmethod
    def clean_domain(cls, v: str) -> str:
        cleaned = v.strip().lower().lstrip("@")
        if not _DOMAIN_RE.fullmatch(cleaned):
            raise ValueError("Please provide a valid domain name (e.g. tempmail.xyz)")
        return cleaned


class AddBlockedDomain(BaseModel):
    body: AddBlockedDomainBody


class ClawbackReferralBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("Reason must be at least 3 characters")
        return cleaned


class ClawbackReferral(BaseModel):
    body: ClawbackReferralBody


class UpdateDailyBonusConfigBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    isEnabled: bool | None = None
    timezone: str | None = None
    maxStreakDay: int | None = Field(default=None, ge=1, le=30)
    capBehavior: Literal["stay_at_max", "cycle"] | None = None
    dayRewards: list[int] | None = Field(default=None, min_length=1, max_length=30)
    globalFreezeDates: list[str] | None = None

    @field_validator("timezone")
    @classmethod
    def check_tz(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        try:
            ZoneInfo(cleaned)
        except Exception as exc:
            raise ValueError(f"Invalid IANA timezone: {cleaned}") from exc
        return cleaned

    @field_validator("dayRewards")
    @classmethod
    def check_rewards(cls, v: list[int] | None) -> list[int] | None:
        if v is None:
            return None
        for r in v:
            if r < 0 or r > 1000:
                raise ValueError("Daily reward Sparks must be between 0 and 1000")
        return v

    @field_validator("globalFreezeDates")
    @classmethod
    def check_dates(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        cleaned = []
        for d in v:
            s = d.strip()
            if not _DATE_STR_RE.fullmatch(s):
                raise ValueError("Freeze dates must use YYYY-MM-DD format")
            cleaned.append(s)
        return sorted(set(cleaned))


class UpdateDailyBonusConfig(BaseModel):
    body: UpdateDailyBonusConfigBody


class RestoreStreakBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    targetAuthId: str = Field(..., min_length=12, max_length=64)
    currentStreak: int | None = Field(default=None, ge=0, le=365)
    addFreezeCredits: int = Field(default=0, ge=0, le=30)
    note: str = Field(..., min_length=3, max_length=500)


class RestoreStreak(BaseModel):
    body: RestoreStreakBody


class UpdatePromoSparksConfigBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    isEnabled: bool | None = None
    timezone: str | None = None
    postCreateRewardSparks: int | None = Field(default=None, ge=0, le=50)
    maxPostRewardsPerDay: int | None = Field(default=None, ge=0, le=50)
    commentAuthorRewardSparks: int | None = Field(default=None, ge=0, le=50)
    commentPostOwnerRewardSparks: int | None = Field(default=None, ge=0, le=50)
    maxCommentRewardsPerDay: int | None = Field(default=None, ge=0, le=50)
    likePostOwnerRewardSparks: int | None = Field(default=None, ge=0, le=50)
    maxLikeRewardsPerDay: int | None = Field(default=None, ge=0, le=100)
    dailyCapSparks: int | None = Field(default=None, ge=0, le=200)
    maxRewardsPerPostLifetime: int | None = Field(default=None, ge=0, le=200)
    minPostChars: int | None = Field(default=None, ge=0, le=500)
    minCommentChars: int | None = Field(default=None, ge=1, le=200)
    commentCooldownSeconds: int | None = Field(default=None, ge=0, le=3600)
    maxPairInteractionsDaily: int | None = Field(default=None, ge=1, le=20)
    blockSameDeviceOrIp: bool | None = None
    clawbackWindowHours: int | None = Field(default=None, ge=0, le=720)

    @field_validator("timezone")
    @classmethod
    def check_promo_tz(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        try:
            ZoneInfo(cleaned)
        except Exception as exc:
            raise ValueError(f"Invalid IANA timezone: {cleaned}") from exc
        return cleaned


class UpdatePromoSparksConfig(BaseModel):
    body: UpdatePromoSparksConfigBody


class ReferralValidation:
    claim_daily_bonus = ClaimDailyBonus
    update_referral_config = UpdateReferralConfig
    add_blocked_domain = AddBlockedDomain
    clawback_referral = ClawbackReferral
    update_daily_bonus_config = UpdateDailyBonusConfig
    restore_streak = RestoreStreak
    update_promo_config = UpdatePromoSparksConfig
