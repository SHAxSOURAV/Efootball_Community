import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

TAG_PATTERN = re.compile(r"[^a-z0-9 _-]+")
ALLOWED_LOGIN_TYPES: dict[str, str] = {
    "konami id": "Konami ID",
    "google play": "Google Play",
    "game center": "Game Center",
    "g-lost": "G-Lost",
    "glost": "G-Lost",
}


def validate_coin_multiple_10(value: int, field_name: str = "Amount") -> int:
    if value < 10:
        raise ValueError(f"{field_name} must be at least 10 COIN")
    if value % 10 != 0:
        raise ValueError(f"{field_name} must be a multiple of 10 (e.g. 30, 450)")
    if value > 1_000_000:
        raise ValueError(f"{field_name} exceeds maximum allowed limit")
    return value


def normalize_tags(raw_tags: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for tag in raw_tags:
        raw = str(tag).strip().lower().lstrip("#")
        raw = TAG_PATTERN.sub("", raw)
        t = " ".join(raw.split())[:32]
        if t and t not in seen:
            seen.add(t)
            cleaned.append(t)
    return cleaned[:8]


def normalize_login_types(raw_list: list[str] | None, single: str | None = None) -> list[str]:
    items = list(raw_list or [])
    if single and single.strip():
        items.extend([part.strip() for part in single.split(",") if part.strip()])
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        key = " ".join(str(item).strip().lower().split())
        if not key:
            continue
        canonical = ALLOWED_LOGIN_TYPES.get(key)
        if not canonical:
            raise ValueError(
                "Invalid link type. Allowed: Konami ID, Google Play, Game Center, G-Lost"
            )
        if canonical not in seen:
            seen.add(canonical)
            out.append(canonical)
    return out[:4]


class CreateListingBody(BaseModel):
    title: str = Field(min_length=3, max_length=80)
    tags: list[str] = Field(min_length=1, max_length=8)
    gamePlanImage: str = Field(min_length=8, max_length=1000)
    extraImages: list[str] = Field(default_factory=list, max_length=3)
    description: str = Field(min_length=10, max_length=1000)
    priceType: Literal["FIXED", "NEGOTIABLE"] = "FIXED"
    priceCoins: int
    teamStrength: int | None = Field(default=None, ge=1000, le=5000)
    division: str | None = Field(default=None, max_length=40)
    loginTypes: list[str] = Field(default_factory=list, max_length=4)
    loginType: str | None = Field(default=None, max_length=120)

    @field_validator("title", "description")
    @classmethod
    def strip_text(cls, v: str) -> str:
        return v.strip()

    @field_validator("division", "loginType")
    @classmethod
    def strip_opt(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        return s or None

    @model_validator(mode="after")
    def sync_login_types(self) -> "CreateListingBody":
        merged = normalize_login_types(self.loginTypes, self.loginType)
        self.loginTypes = merged
        self.loginType = ", ".join(merged) if merged else None
        return self

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, v: list[str]) -> list[str]:
        tags = normalize_tags(v)
        if not tags:
            raise ValueError("Provide at least 1 valid tag")
        return tags

    @field_validator("priceCoins")
    @classmethod
    def check_price(cls, v: int) -> int:
        return validate_coin_multiple_10(v, "Listing price")


class CreateListing(BaseModel):
    body: CreateListingBody


class UpdateListingBody(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=80)
    tags: list[str] | None = Field(default=None, min_length=1, max_length=8)
    gamePlanImage: str | None = Field(default=None, min_length=8, max_length=1000)
    extraImages: list[str] | None = Field(default=None, max_length=3)
    description: str | None = Field(default=None, min_length=10, max_length=1000)
    priceType: Literal["FIXED", "NEGOTIABLE"] | None = None
    priceCoins: int | None = None
    teamStrength: int | None = Field(default=None, ge=1000, le=5000)
    division: str | None = Field(default=None, max_length=40)
    loginTypes: list[str] | None = Field(default=None, max_length=4)
    loginType: str | None = Field(default=None, max_length=120)
    status: Literal["ACTIVE", "ARCHIVED"] | None = None

    @model_validator(mode="after")
    def sync_login_types(self) -> "UpdateListingBody":
        if self.loginTypes is not None or self.loginType is not None:
            merged = normalize_login_types(self.loginTypes, self.loginType)
            self.loginTypes = merged
            self.loginType = ", ".join(merged) if merged else None
        return self

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        tags = normalize_tags(v)
        if not tags:
            raise ValueError("Provide at least 1 valid tag")
        return tags

    @field_validator("priceCoins")
    @classmethod
    def check_price(cls, v: int | None) -> int | None:
        if v is None:
            return None
        return validate_coin_multiple_10(v, "Listing price")


class UpdateListing(BaseModel):
    body: UpdateListingBody


class StartThreadBody(BaseModel):
    initialMessage: str | None = Field(default=None, max_length=1000)


class StartThread(BaseModel):
    body: StartThreadBody


class SendTradeMessageBody(BaseModel):
    body: str = Field(default="", max_length=2000)
    photos: list[str] = Field(default_factory=list, max_length=2)
    escalateAdmin: bool = False
    clientTempId: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def validate_content(self) -> "SendTradeMessageBody":
        if not self.body.strip() and not self.photos and not self.escalateAdmin:
            raise ValueError("Message text, photo, or admin escalation is required")
        return self


class SendTradeMessage(BaseModel):
    body: SendTradeMessageBody


class CreateOfferBody(BaseModel):
    amountCoins: int
    note: str | None = Field(default=None, max_length=240)

    @field_validator("amountCoins")
    @classmethod
    def check_offer_amount(cls, v: int) -> int:
        return validate_coin_multiple_10(v, "Offer price")


class CreateOffer(BaseModel):
    body: CreateOfferBody


class EditOfferBody(BaseModel):
    amountCoins: int
    note: str | None = Field(default=None, max_length=240)

    @field_validator("amountCoins")
    @classmethod
    def check_offer_amount(cls, v: int) -> int:
        return validate_coin_multiple_10(v, "Offer price")


class EditOffer(BaseModel):
    body: EditOfferBody


class AcceptOfferBody(BaseModel):
    expectedVersion: int = Field(ge=1)
    expectedAmountCoins: int = Field(ge=10)
    deviceId: str | None = Field(default=None, max_length=128)


class AcceptOffer(BaseModel):
    body: AcceptOfferBody


class DeliverOrderBody(BaseModel):
    deliveryNote: str | None = Field(default=None, max_length=400)


class DeliverOrder(BaseModel):
    body: DeliverOrderBody


class DisputeOrderBody(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


class DisputeOrder(BaseModel):
    body: DisputeOrderBody


class AdminResolveOrderBody(BaseModel):
    mode: Literal["FULL_SELLER", "FULL_BUYER", "RATIO_SPLIT"]
    buyerPercent: int | None = Field(default=None, ge=0, le=100)
    buyerCompensation: int = Field(default=0, ge=0, le=100_000)
    sellerCompensation: int = Field(default=0, ge=0, le=100_000)
    compensationCurrency: Literal["COIN", "SPARKS"] = "COIN"
    resolutionNote: str = Field(min_length=4, max_length=500)
    relistListing: bool = False

    @model_validator(mode="after")
    def validate_split(self) -> "AdminResolveOrderBody":
        if self.mode == "RATIO_SPLIT" and self.buyerPercent is None:
            raise ValueError("buyerPercent is required for RATIO_SPLIT mode")
        return self


class AdminResolveOrder(BaseModel):
    body: AdminResolveOrderBody


class UpsertReviewBody(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(min_length=3, max_length=500)

    @field_validator("comment")
    @classmethod
    def clean_comment(cls, v: str) -> str:
        return v.strip()


class UpsertReview(BaseModel):
    body: UpsertReviewBody


class MarketplaceValidation:
    create_listing = CreateListing
    update_listing = UpdateListing
    start_thread = StartThread
    send_message = SendTradeMessage
    create_offer = CreateOffer
    edit_offer = EditOffer
    accept_offer = AcceptOffer
    deliver_order = DeliverOrder
    dispute_order = DisputeOrder
    admin_resolve_order = AdminResolveOrder
    upsert_review = UpsertReview
