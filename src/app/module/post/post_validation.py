"""Post & HD Photo Upload Validation Schemas."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.app.module.post.post_report_model import ReportReason
from src.app.module.user.user_validation import validate_cloudinary_image_url


def _normalize_tags(raw_tags: list[str]) -> list[str]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in raw_tags:
        tag = raw.strip().lstrip("#").lower()
        if not tag:
            continue
        if len(tag) > 30:
            raise ValueError("Each tag must be 30 characters or fewer")
        if tag not in seen:
            seen.add(tag)
            cleaned.append(tag)
    return cleaned


def _validate_photos(raw_photos: list[str]) -> list[str]:
    if len(raw_photos) > 2:
        raise ValueError("A post can include at most 2 photos")
    return [validate_cloudinary_image_url(url, "Photo") for url in raw_photos]


class PostUploadSignatureBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assetType: Literal["post_photo"] = "post_photo"


class CreatePostBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    headline: str | None = Field(default=None, max_length=160)
    body: str = Field(..., min_length=1, max_length=5000)
    tags: list[str] = Field(default_factory=list, max_length=10)
    photos: list[str] = Field(default_factory=list, max_length=2)

    @field_validator("headline")
    @classmethod
    def clean_headline(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None

    @field_validator("body")
    @classmethod
    def clean_body(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Post body cannot be empty")
        return cleaned

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, v: list[str]) -> list[str]:
        return _normalize_tags(v)

    @field_validator("photos")
    @classmethod
    def check_photos(cls, v: list[str]) -> list[str]:
        return _validate_photos(v)


class UpdatePostBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    headline: str | None = Field(default=None, max_length=160)
    body: str | None = Field(default=None, min_length=1, max_length=5000)
    tags: list[str] | None = Field(default=None, max_length=10)
    photos: list[str] | None = Field(default=None, max_length=2)

    @field_validator("headline")
    @classmethod
    def clean_headline(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None

    @field_validator("body")
    @classmethod
    def clean_body(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Post body cannot be empty")
        return cleaned

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return _normalize_tags(v)

    @field_validator("photos")
    @classmethod
    def check_photos(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return _validate_photos(v)


class PostUploadSignature(BaseModel):
    body: PostUploadSignatureBody = Field(default_factory=PostUploadSignatureBody)


class CreatePost(BaseModel):
    body: CreatePostBody


class UpdatePost(BaseModel):
    body: UpdatePostBody


class ReportPostBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: ReportReason
    details: str | None = Field(default=None, max_length=500)

    @field_validator("details")
    @classmethod
    def clean_details(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class ReportPost(BaseModel):
    body: ReportPostBody


class CommentBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, max_length=1000)
    parentId: str | None = None

    @field_validator("text")
    @classmethod
    def clean_text(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Comment cannot be empty")
        return cleaned

    @field_validator("parentId")
    @classmethod
    def clean_parent_id(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class CreateComment(BaseModel):
    body: CommentBody


class CommentReactionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reaction: Literal["like", "dislike"]


class ReactComment(BaseModel):
    body: CommentReactionBody


class PostValidation:
    upload_signature = PostUploadSignature
    create_post = CreatePost
    update_post = UpdatePost
    report_post = ReportPost
    create_comment = CreateComment
    react_comment = ReactComment
