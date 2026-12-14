from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

from src.app.module.feedback.feedback_model import (
    FeedbackCategory,
    FeedbackStatus,
    FeedbackVisibility,
)

FEEDBACK_FLOW_CONFIG: dict[str, Any] = {
    "categories": [
        {
            "id": "feature_request",
            "label": "Request a Feature",
            "subtitle": "Suggest new tools, improvements, or game utilities",
            "defaultVisibility": "public",
            "questions": [
                {
                    "id": "area",
                    "prompt": "Which part of the app should this improve?",
                    "options": [
                        "Home & Posts",
                        "Buy & Sell",
                        "Giveaways & Rewards",
                        "Chat & Match Rooms",
                        "Wallet & Coins",
                        "Other",
                    ],
                },
                {
                    "id": "impact",
                    "prompt": "How important is this feature for you?",
                    "options": [
                        "Nice to have",
                        "Improves daily use",
                        "Urgently needed",
                    ],
                },
            ],
        },
        {
            "id": "bug_report",
            "label": "Report a Bug",
            "subtitle": "Something crashed, froze, or worked unexpectedly",
            "defaultVisibility": "public",
            "questions": [
                {
                    "id": "area",
                    "prompt": "Where did the bug happen?",
                    "options": [
                        "Login / Account",
                        "Home Feed / Posts",
                        "Buy & Sell / Trade Chat",
                        "Giveaways / Daily Bonus",
                        "Notifications",
                        "Wallet / Top-Up",
                        "Profile",
                    ],
                },
                {
                    "id": "frequency",
                    "prompt": "How often does this happen?",
                    "options": [
                        "Always happens",
                        "Sometimes",
                        "Happened once",
                    ],
                },
            ],
        },
        {
            "id": "account_issue",
            "label": "Account Issue",
            "subtitle": "Login, OTP, profile update, or restriction help",
            "defaultVisibility": "private",
            "questions": [
                {
                    "id": "area",
                    "prompt": "What kind of account issue are you facing?",
                    "options": [
                        "Login / Password / OTP",
                        "Google Sign-In",
                        "Profile Update",
                        "Restriction / Ban Review",
                        "Other",
                    ],
                },
                {
                    "id": "urgency",
                    "prompt": "How urgent is this issue?",
                    "options": [
                        "Blocked from using app",
                        "Feature limited",
                        "General question",
                    ],
                },
            ],
        },
        {
            "id": "payment_wallet",
            "label": "Wallet & Coins",
            "subtitle": "Top-up, withdrawal, Sparks, or balance questions",
            "defaultVisibility": "private",
            "questions": [
                {
                    "id": "area",
                    "prompt": "Which wallet action does this relate to?",
                    "options": [
                        "bKash Top-Up",
                        "Coin Withdrawal",
                        "Sparks / Promo Rewards",
                        "Balance Mismatch",
                    ],
                },
                {
                    "id": "urgency",
                    "prompt": "What best describes the situation?",
                    "options": [
                        "Pending review > 24h",
                        "Rejected / Reversed",
                        "General help",
                    ],
                },
            ],
        },
        {
            "id": "marketplace_trade",
            "label": "Buy & Sell Trade",
            "subtitle": "Escrow deal, offer, or listing concerns",
            "defaultVisibility": "private",
            "questions": [
                {
                    "id": "area",
                    "prompt": "What part of Buy & Sell needs attention?",
                    "options": [
                        "Listing / Search",
                        "Offer / Coin Escrow",
                        "Delivery / 10h Timer",
                        "Dispute / Report User",
                    ],
                },
                {
                    "id": "urgency",
                    "prompt": "Current status of the trade?",
                    "options": [
                        "Coins currently in escrow",
                        "Completed trade",
                        "General suggestion",
                    ],
                },
            ],
        },
        {
            "id": "other",
            "label": "Other Feedback",
            "subtitle": "Design thoughts, moderation, or general comments",
            "defaultVisibility": "public",
            "questions": [
                {
                    "id": "area",
                    "prompt": "Which topic fits best?",
                    "options": [
                        "App Speed & Design",
                        "Community & Moderation",
                        "General Suggestion",
                    ],
                },
            ],
        },
    ]
}


class FollowUpAnswerPayload(BaseModel):
    question: str = Field(min_length=2, max_length=160)
    answer: str = Field(min_length=1, max_length=160)

    @field_validator("question", "answer")
    @classmethod
    def _clean(cls, v: str) -> str:
        cleaned = " ".join(str(v).strip().split())
        if not cleaned:
            raise ValueError("Follow-up value cannot be empty")
        return cleaned


class CreateFeedbackBody(BaseModel):
    category: FeedbackCategory = "other"
    visibility: FeedbackVisibility = "private"
    subject: str = Field(default="", max_length=120)
    feedback: str = Field(min_length=3, max_length=2000)
    followUpAnswers: list[FollowUpAnswerPayload] = Field(default_factory=list, max_length=6)
    imageUrl: str | None = Field(default=None, max_length=1000)
    appVersion: str | None = Field(default=None, max_length=32)
    platform: str | None = Field(default=None, max_length=16)
    name: str | None = Field(default=None, max_length=60)
    email: str | None = Field(default=None, max_length=160)

    @field_validator("subject")
    @classmethod
    def _clean_subject(cls, v: str) -> str:
        return " ".join(str(v or "").strip().split())

    @field_validator("feedback")
    @classmethod
    def _clean_feedback(cls, v: str) -> str:
        cleaned = str(v).strip()
        if len(cleaned) < 3:
            raise ValueError("Feedback details must be at least 3 characters")
        return cleaned

    @field_validator("imageUrl")
    @classmethod
    def _validate_image_url(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            return None
        parsed = urlparse(cleaned)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("Feedback image URL must be a valid HTTPS link")
        return cleaned


class AdminUpdateFeedbackBody(BaseModel):
    feedbackId: str = Field(min_length=24, max_length=24)
    reply: str | None = Field(default=None, max_length=2000)
    status: FeedbackStatus | None = None
    visibility: FeedbackVisibility | None = None

    @field_validator("reply")
    @classmethod
    def _clean_reply(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None
