"""Profile & Cloudinary Upload Signature Validation Schemas."""

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.config import config
from src.util.text_validators import reject_emojis

GenderOption = Literal["MALE", "FEMALE", "OTHER", "PREFER_NOT_TO_SAY"]
PlayStyleOption = Literal[
    "QUICK_COUNTER",
    "POSSESSION_GAME",
    "LONG_BALL_COUNTER",
    "OUT_WIDE",
    "LONG_BALL",
    "OVERRIDE",
]

FORMATION_REGEX = re.compile(r"^[1-9](?:-[1-9]){1,3}$")
PHONE_REGEX = re.compile(r"^\+?[0-9\s\-()]{7,20}$")


def validate_formation_value(value: str) -> str:
    """Validate football formation: 2 to 4 single digits (1-9) separated by '-', sum == 10."""
    cleaned = value.strip()
    if not FORMATION_REGEX.match(cleaned):
        raise ValueError(
            "Formation must have 2 to 4 single digits separated by '-' (e.g. 4-3-3 or 3-3-2-2)"
        )
    digits = [int(part) for part in cleaned.split("-")]
    if sum(digits) != 10:
        raise ValueError(f"Formation digits must sum to 10 (got {sum(digits)})")
    return cleaned


def validate_cloudinary_image_url(value: str, field_label: str) -> str:
    """Ensure uploaded image URL is HTTPS and originates from the configured Cloudinary cloud."""
    cleaned = value.strip()
    cloud_name = config.cloudinary.cloud_name
    if cloud_name:
        allowed_prefix = f"https://res.cloudinary.com/{cloud_name}/"
        if not cleaned.startswith(allowed_prefix):
            raise ValueError(
                f"{field_label} must be a valid Cloudinary URL for this application"
            )
    elif not cleaned.startswith("https://"):
        raise ValueError(f"{field_label} must be an HTTPS URL")
    return cleaned


class UpdateProfileBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=24)
    phoneNumber: str | None = Field(default=None, max_length=24)
    gender: GenderOption | None = None
    dateOfBirth: str | None = None
    playStyle: PlayStyleOption | None = None
    favoritePlayer: str | None = Field(default=None, min_length=2, max_length=60)
    favoriteFormation: str | None = None
    profile_image: str | None = None
    game_plan_image: str | None = None
    address: str | None = Field(default=None, max_length=200)
    email: str | None = None

    @model_validator(mode="after")
    def reject_email_change(self) -> "UpdateProfileBody":
        if self.email is not None:
            raise ValueError("Email address cannot be changed")
        return self

    @field_validator("name")
    @classmethod
    def check_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if len(cleaned) < 2:
            raise ValueError("Name must be at least 2 characters")
        if len(cleaned) > 24:
            raise ValueError("Full name must be at most 24 characters")
        return reject_emojis(cleaned, "Name")

    @field_validator("favoritePlayer")
    @classmethod
    def check_favorite_player(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Favorite player must be at least 2 characters")
        return reject_emojis(cleaned, "Favorite player")

    @field_validator("address")
    @classmethod
    def check_address(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return reject_emojis(value.strip(), "Address")

    @field_validator("phoneNumber")
    @classmethod
    def check_phone(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        cleaned = value.strip()
        if not PHONE_REGEX.match(cleaned):
            raise ValueError("Please provide a valid contact number")
        return cleaned

    @field_validator("dateOfBirth")
    @classmethod
    def check_dob(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        cleaned = value.strip()
        try:
            parsed = date.fromisoformat(cleaned)
        except ValueError as exc:
            raise ValueError("Date of birth must be in YYYY-MM-DD format") from exc
        today = date.today()
        if parsed >= today:
            raise ValueError("Date of birth must be in the past")
        age = (
            today.year
            - parsed.year
            - ((today.month, today.day) < (parsed.month, parsed.day))
        )
        if age < 13:
            raise ValueError("You must be at least 13 years old")
        return cleaned

    @field_validator("favoriteFormation")
    @classmethod
    def check_formation(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return validate_formation_value(value)

    @field_validator("profile_image")
    @classmethod
    def check_profile_image(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return validate_cloudinary_image_url(value, "Profile picture")

    @field_validator("game_plan_image")
    @classmethod
    def check_game_plan_image(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return validate_cloudinary_image_url(value, "Game plan picture")


class UploadSignatureBody(BaseModel):
    assetType: Literal["profile_image", "game_plan_image"]


class UploadSignature(BaseModel):
    body: UploadSignatureBody


class UserValidation:
    upload_signature = UploadSignature
