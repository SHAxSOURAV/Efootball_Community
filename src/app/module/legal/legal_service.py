from datetime import UTC, datetime
from typing import Any

from beanie import PydanticObjectId
from pymongo import DESCENDING
from pymongo.errors import DuplicateKeyError

from src.app.module.admin.audit_log_model import AuditLog
from src.app.module.auth.auth_model import Auth
from src.app.module.legal.legal_model import (
    LegalDocType,
    LegalDocument,
    UserConsentLog,
)
from src.app.module.legal.legal_utils import default_legal_document, resolve_doc_type
from src.connection.connect_redis import get_redis_client
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.cache_helpers import cached_get_or_set
from src.util.http_status import status
from src.util.logger import error_logger
from src.util.serialize import serialize

LEGAL_CACHE_TTL_SECONDS = 3600
LEGAL_BUNDLE_CACHE_KEY = "legal:active:bundle"


def _cache_key(doc_type: LegalDocType) -> str:
    return f"legal:active:{doc_type.value}"


def _default_title(doc_type: LegalDocType) -> str:
    return (
        "Privacy Policy"
        if doc_type == LegalDocType.PRIVACY_POLICY
        else "Terms & Conditions"
    )


def _require_doc_type(raw_type: str) -> LegalDocType:
    doc_type = resolve_doc_type(raw_type)
    if doc_type is None:
        raise ApiError(
            status.BAD_REQUEST,
            "Invalid legal document type. Use 'privacy_policy' or 'terms_and_conditions'.",
        )
    return doc_type


async def _invalidate_legal_cache(doc_type: LegalDocType) -> None:
    client = get_redis_client()
    if client is not None:
        try:
            await client.unlink(
                f"cache:{_cache_key(doc_type)}",
                f"cache:{LEGAL_BUNDLE_CACHE_KEY}",
            )
        except Exception as exc:
            error_logger.error(f"Failed to unlink legal cache: {exc}")


async def get_active_legal(
    raw_type: str, *, fallback_to_default: bool = True
) -> dict[str, Any]:
    """Fetch the active version of a legal document via Redis cache + partial index."""
    doc_type = _require_doc_type(raw_type)

    async def _fetch() -> dict[str, Any] | None:
        doc = await LegalDocument.get_pymongo_collection().find_one(
            {"doc_type": doc_type.value, "is_active": True}
        )
        return serialize(doc) if doc else None

    result: dict[str, Any] | None = await cached_get_or_set(
        _cache_key(doc_type),
        _fetch,
        base_ttl_seconds=LEGAL_CACHE_TTL_SECONDS,
        cache_null=not fallback_to_default,
        null_ttl_seconds=30,
    )
    if result is None:
        if fallback_to_default:
            return {**default_legal_document(doc_type), "requires_reconsent": False}
        raise ApiError(
            status.NOT_FOUND,
            f"No active {doc_type.value} document has been published yet.",
        )
    return result


async def get_active_bundle() -> dict[str, dict[str, Any]]:
    """Fetch both active legal policies in one Redis-cached query (minimizes API hits)."""

    async def _fetch_bundle() -> dict[str, dict[str, Any]]:
        docs = await (
            LegalDocument.get_pymongo_collection()
            .find({"is_active": True})
            .to_list(length=4)
        )
        by_type = {str(d["doc_type"]): serialize(d) for d in docs}
        terms = by_type.get(LegalDocType.TERMS_AND_CONDITIONS.value) or {
            **default_legal_document(LegalDocType.TERMS_AND_CONDITIONS),
            "requires_reconsent": False,
        }
        privacy = by_type.get(LegalDocType.PRIVACY_POLICY.value) or {
            **default_legal_document(LegalDocType.PRIVACY_POLICY),
            "requires_reconsent": False,
        }
        return {
            LegalDocType.TERMS_AND_CONDITIONS.value: terms,
            LegalDocType.PRIVACY_POLICY.value: privacy,
        }

    bundle: dict[str, dict[str, Any]] = await cached_get_or_set(
        LEGAL_BUNDLE_CACHE_KEY,
        _fetch_bundle,
        base_ttl_seconds=LEGAL_CACHE_TTL_SECONDS,
        cache_null=False,
    )
    return bundle


async def check_user_reconsent(
    accepted_terms_version: str | None,
    accepted_privacy_version: str | None,
) -> dict[str, Any]:
    """Return whether an authenticated user must re-accept updated legal policies."""
    bundle = await get_active_bundle()
    terms = bundle[LegalDocType.TERMS_AND_CONDITIONS.value]
    privacy = bundle[LegalDocType.PRIVACY_POLICY.value]

    terms_outdated = bool(
        terms.get("requires_reconsent")
        and accepted_terms_version != terms.get("version")
    )
    privacy_outdated = bool(
        privacy.get("requires_reconsent")
        and accepted_privacy_version != privacy.get("version")
    )
    return {
        "requiresReconsent": terms_outdated or privacy_outdated,
        "latestTermsVersion": str(terms["version"]),
        "latestPrivacyVersion": str(privacy["version"]),
    }


async def publish_legal(
    raw_type: str,
    payload: dict[str, Any],
    admin_user: AuthUserPayload,
    ip: str = "unknown",
    user_agent: str = "",
) -> dict[str, Any]:
    """Publish an immutable new legal version, archive prior active doc, and bust cache."""
    doc_type = _require_doc_type(raw_type)
    admin_oid = PydanticObjectId(str(admin_user["authId"]))
    now = datetime.now(UTC)

    version = payload["version"].strip()
    existing_version = await LegalDocument.get_pymongo_collection().find_one(
        {"doc_type": doc_type.value, "version": version},
        {"_id": 1},
    )
    if existing_version is not None:
        raise ApiError(
            status.CONFLICT,
            f"Version '{version}' already exists for {doc_type.value}. Bump the version number.",
        )

    title = payload.get("title") or _default_title(doc_type)
    effective_date = payload.get("effective_date") or now
    requires_reconsent = bool(payload.get("requires_reconsent", False))

    col = LegalDocument.get_pymongo_collection()
    prev_active = await col.find_one(
        {"doc_type": doc_type.value, "is_active": True},
        {"_id": 1, "version": 1},
    )

    if prev_active is not None:
        await col.update_many(
            {"doc_type": doc_type.value, "is_active": True},
            {"$set": {"is_active": False, "updatedAt": now}},
        )

    new_doc = LegalDocument(
        doc_type=doc_type,
        title=title,
        content=payload["content"],
        version=version,
        is_active=True,
        requires_reconsent=requires_reconsent,
        effective_date=effective_date,
        updated_by=admin_oid,
    )

    try:
        await new_doc.insert()
    except DuplicateKeyError:
        if prev_active is not None:
            await col.update_one(
                {"_id": prev_active["_id"]},
                {"$set": {"is_active": True, "updatedAt": now}},
            )
        raise ApiError(
            status.CONFLICT,
            f"Concurrent update or duplicate version '{version}' detected for {doc_type.value}.",
        ) from None
    except Exception:
        if prev_active is not None:
            await col.update_one(
                {"_id": prev_active["_id"]},
                {"$set": {"is_active": True, "updatedAt": now}},
            )
        raise

    await _invalidate_legal_cache(doc_type)

    await AuditLog(
        action=f"LEGAL_PUBLISH_{doc_type.value.upper()}",
        performedBy=admin_oid,
        performedByRole=str(admin_user.get("role", "SUPER_ADMIN")),
        targetAuthId=admin_oid,
        targetEmail=str(admin_user.get("email", "")),
        targetRole=str(admin_user.get("role", "SUPER_ADMIN")),
        reason=f"Published {doc_type.value} v{version}",
        oldStatus=str(prev_active["version"]) if prev_active else "none",
        newStatus=version,
        ip=ip,
        userAgent=user_agent,
        metadata={
            "doc_type": doc_type.value,
            "version": version,
            "requires_reconsent": requires_reconsent,
        },
    ).insert()

    return serialize(new_doc.model_dump(by_alias=True))  # type: ignore[no-any-return]


async def get_legal_history(
    raw_type: str, query_params: dict[str, Any]
) -> dict[str, Any]:
    """Retrieve paginated immutable version history for a legal document type."""
    doc_type = _require_doc_type(raw_type)
    page = max(1, int(query_params.get("page", 1)))
    limit = min(50, max(1, int(query_params.get("limit", 20))))
    skip = (page - 1) * limit

    col = LegalDocument.get_pymongo_collection()
    filt = {"doc_type": doc_type.value}
    total = await col.count_documents(filt)
    rows = (
        await col.find(filt, {"content": 0})
        .sort([("createdAt", DESCENDING)])
        .skip(skip)
        .limit(limit)
        .to_list(limit)
    )
    total_page = max(1, (total + limit - 1) // limit)

    return {
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": total_page,
        },
        "data": serialize(rows),
    }


async def record_consent(
    user_data: AuthUserPayload,
    payload: dict[str, Any],
    ip: str = "unknown",
    user_agent: str = "",
) -> dict[str, Any]:
    """Record user acceptance in Auth and immutable UserConsentLog."""
    doc_type = LegalDocType(payload["doc_type"])
    version = payload["version"].strip()

    exists = await LegalDocument.get_pymongo_collection().find_one(
        {"doc_type": doc_type.value, "version": version},
        {"_id": 1},
    )
    active = await get_active_legal(doc_type.value, fallback_to_default=True)
    if exists is None and active.get("version") != version:
        raise ApiError(
            status.NOT_FOUND,
            f"Legal document {doc_type.value} v{version} not found.",
        )

    now = datetime.now(UTC)
    auth_oid = PydanticObjectId(str(user_data["authId"]))
    if doc_type == LegalDocType.TERMS_AND_CONDITIONS:
        fields = {"acceptedTermsVersion": version, "acceptedTermsAt": now}
    else:
        fields = {"acceptedPrivacyVersion": version, "acceptedPrivacyAt": now}

    await Auth.get_pymongo_collection().update_one(
        {"_id": auth_oid},
        {"$set": {**fields, "updatedAt": now}},
    )
    await UserConsentLog(
        user_id=auth_oid,
        doc_type=doc_type,
        version=version,
        accepted_at=now,
        ip_address=ip,
        user_agent=user_agent,
    ).insert()

    return {
        "doc_type": doc_type.value,
        "acceptedVersion": version,
        "acceptedAt": now.isoformat(),
    }


class LegalService:
    get_active_legal = staticmethod(get_active_legal)
    get_active_bundle = staticmethod(get_active_bundle)
    check_user_reconsent = staticmethod(check_user_reconsent)
    publish_legal = staticmethod(publish_legal)
    get_legal_history = staticmethod(get_legal_history)
    record_consent = staticmethod(record_consent)
