import re
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from src.app.module.legal.legal_model import LegalDocType

SEMVER_REGEX = re.compile(r"^\d+\.\d+\.\d+$")


class PublishLegalBody(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=120)
    content: str = Field(min_length=20)
    version: str
    requires_reconsent: bool = False
    effective_date: datetime | None = None

    @field_validator("version")
    @classmethod
    def validate_version(cls, value: str) -> str:
        cleaned = value.strip()
        if not SEMVER_REGEX.match(cleaned):
            raise ValueError("Version must follow semantic format like '1.0.0'")
        return cleaned

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 20:
            raise ValueError("Content must be at least 20 characters")
        return cleaned


class PublishLegal(BaseModel):
    body: PublishLegalBody


class RecordConsentBody(BaseModel):
    doc_type: LegalDocType
    version: str

    @field_validator("version")
    @classmethod
    def validate_version(cls, value: str) -> str:
        cleaned = value.strip()
        if not SEMVER_REGEX.match(cleaned):
            raise ValueError("Version must follow semantic format like '1.0.0'")
        return cleaned


class RecordConsent(BaseModel):
    body: RecordConsentBody


class LegalValidation:
    publish_legal = PublishLegal
    record_consent = RecordConsent
