from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated

from beanie import Indexed, PydanticObjectId
from pydantic import Field
from pymongo import ASCENDING, DESCENDING, IndexModel

from src.util.base_document import TimestampedDocument


class LegalDocType(StrEnum):
    PRIVACY_POLICY = "privacy_policy"
    TERMS_AND_CONDITIONS = "terms_and_conditions"


class LegalDocument(TimestampedDocument):
    """Immutable versioned legal document (Privacy Policy or Terms & Conditions)."""

    doc_type: Annotated[LegalDocType, Indexed()]
    title: str
    content: str
    version: str
    is_active: bool = True
    requires_reconsent: bool = False
    effective_date: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_by: PydanticObjectId

    class Settings:
        name = "legal_documents"
        indexes = [
            IndexModel(
                [("doc_type", ASCENDING)],
                unique=True,
                partialFilterExpression={"is_active": True},
            ),
            IndexModel([("doc_type", ASCENDING), ("version", ASCENDING)], unique=True),
            IndexModel([("doc_type", ASCENDING), ("createdAt", DESCENDING)]),
        ]


class UserConsentLog(TimestampedDocument):
    """Immutable legal audit trail recording each user's policy acceptance."""

    user_id: Annotated[PydanticObjectId, Indexed()]
    doc_type: LegalDocType
    version: str
    accepted_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    ip_address: str | None = None
    user_agent: str | None = None

    class Settings:
        name = "user_consent_logs"
        indexes = [
            IndexModel(
                [
                    ("user_id", ASCENDING),
                    ("doc_type", ASCENDING),
                    ("accepted_at", DESCENDING),
                ]
            ),
        ]
