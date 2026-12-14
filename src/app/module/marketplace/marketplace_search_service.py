"""Typesense Marketplace Search Engine with automatic MongoDB fallback."""

from __future__ import annotations

import re
from typing import Any, cast

import typesense
from bson import ObjectId

from src.app.module.marketplace.marketplace_model import MarketplaceListing
from src.app.module.user.user_model import User
from src.config import config
from src.util.logger import logger
from src.util.serialize import serialize

TYPESENSE_COLLECTION = "marketplace_listings"

TYPESENSE_SCHEMA: dict[str, Any] = {
    "name": TYPESENSE_COLLECTION,
    "fields": [
        {"name": "id", "type": "string"},
        {"name": "title", "type": "string"},
        {"name": "tags", "type": "string[]", "facet": True},
        {"name": "description", "type": "string"},
        {"name": "sellerName", "type": "string"},
        {"name": "sellerAuthId", "type": "string", "facet": True},
        {"name": "priceType", "type": "string", "facet": True},
        {"name": "priceCoins", "type": "int32", "facet": True},
        {"name": "teamStrength", "type": "int32", "optional": True},
        {"name": "division", "type": "string", "facet": True, "optional": True},
        {"name": "loginTypes", "type": "string[]", "facet": True, "optional": True},
        {"name": "loginType", "type": "string", "facet": True, "optional": True},
        {"name": "trustScore", "type": "float"},
        {"name": "status", "type": "string", "facet": True},
        {"name": "createdAtTs", "type": "int64"},
    ],
    "default_sorting_field": "createdAtTs",
}

_ts_client: typesense.AsyncClient | None = None
_schema_ensured = False


def _get_typesense_client() -> typesense.AsyncClient | None:
    global _ts_client
    if not config.typesense.enabled or not config.typesense.api_key:
        return None
    if _ts_client is None:
        _ts_client = typesense.AsyncClient(
            cast(
                Any,
                {
                    "api_key": config.typesense.api_key,
                    "nodes": [
                        {
                            "host": config.typesense.host,
                            "port": str(config.typesense.port),
                            "protocol": config.typesense.protocol,
                        }
                    ],
                    "connection_timeout_seconds": 2,
                },
            )
        )
    return _ts_client


async def close_typesense_client() -> None:
    global _ts_client, _schema_ensured
    if _ts_client is not None:
        try:
            await _ts_client.api_call.aclose()
        except Exception:
            pass
        _ts_client = None
        _schema_ensured = False


async def _ensure_collection(client: typesense.AsyncClient) -> None:
    global _schema_ensured
    if _schema_ensured:
        return
    try:
        await client.collections[TYPESENSE_COLLECTION].retrieve()
        _schema_ensured = True
    except Exception:
        try:
            await client.collections.create(cast(Any, TYPESENSE_SCHEMA))
            _schema_ensured = True
        except Exception as exc:
            if "already exists" in str(exc).lower():
                _schema_ensured = True
            else:
                raise


def _to_typesense_doc(doc: dict[str, Any]) -> dict[str, Any]:
    created_at = doc.get("createdAt")
    ts = int(created_at.timestamp()) if created_at is not None and hasattr(created_at, "timestamp") else 0
    raw_trust = doc.get("trustScore")
    trust_val = float(raw_trust) if isinstance(raw_trust, (int, float)) else 4.5
    payload: dict[str, Any] = {
        "id": str(doc["_id"]),
        "title": str(doc.get("title") or ""),
        "tags": [str(t) for t in (doc.get("tags") or [])],
        "description": str(doc.get("description") or ""),
        "sellerName": str(doc.get("sellerName") or ""),
        "sellerAuthId": str(doc.get("sellerAuthId") or ""),
        "priceType": str(doc.get("priceType") or "FIXED"),
        "priceCoins": int(doc.get("priceCoins") or 0),
        "trustScore": trust_val,
        "status": str(doc.get("status") or "ACTIVE"),
        "createdAtTs": ts,
    }
    if doc.get("teamStrength") is not None:
        payload["teamStrength"] = int(doc["teamStrength"])
    if doc.get("division"):
        payload["division"] = str(doc["division"])
    if doc.get("loginTypes"):
        payload["loginTypes"] = [str(lt) for lt in doc["loginTypes"]]
    if doc.get("loginType"):
        payload["loginType"] = str(doc["loginType"])
    return payload


async def index_listing_in_typesense(listing_doc: dict[str, Any]) -> None:
    """Upserts a listing into Typesense; silently skips if Typesense is offline."""
    client = _get_typesense_client()
    if client is None:
        return
    try:
        await _ensure_collection(client)
        await client.collections[TYPESENSE_COLLECTION].documents.upsert(
            _to_typesense_doc(listing_doc)
        )
    except Exception as exc:
        logger.warning(f"Typesense index skipped: {type(exc).__name__}: {exc}")


async def remove_listing_from_typesense(listing_id: str) -> None:
    client = _get_typesense_client()
    if client is None:
        return
    try:
        await client.collections[TYPESENSE_COLLECTION].documents[listing_id].delete()
    except Exception:
        pass


def _build_mongo_search_filter(
    *,
    q: str,
    price_type: str | None,
    min_price: int | None,
    max_price: int | None,
    tag: str | None,
    status_filter: str,
) -> dict[str, Any]:
    query: dict[str, Any] = {"isDeleted": {"$ne": True}, "status": status_filter}
    if price_type in ("FIXED", "NEGOTIABLE"):
        query["priceType"] = price_type
    if min_price is not None or max_price is not None:
        price_cond: dict[str, Any] = {}
        if min_price is not None:
            price_cond["$gte"] = min_price
        if max_price is not None:
            price_cond["$lte"] = max_price
        query["priceCoins"] = price_cond
    if tag:
        query["tags"] = tag.strip().lower().lstrip("#")

    cleaned_q = q.strip()
    if cleaned_q:
        # Typesense-style multi-token prefix/substring matching across key fields
        tokens = [re.escape(tok) for tok in cleaned_q.split() if tok][:5]
        token_clauses = []
        for tok in tokens:
            rx = {"$regex": tok, "$options": "i"}
            token_clauses.append(
                {
                    "$or": [
                        {"title": rx},
                        {"tags": rx},
                        {"description": rx},
                        {"division": rx},
                        {"loginTypes": rx},
                        {"loginType": rx},
                        {"sellerName": rx},
                    ]
                }
            )
        if len(token_clauses) == 1:
            query.update(token_clauses[0])
        elif token_clauses:
            query["$and"] = token_clauses
    return query


async def _hydrate_seller_profiles(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not items:
        return items
    auth_oids = [
        ObjectId(str(it["sellerAuthId"]))
        for it in items
        if it.get("sellerAuthId") and ObjectId.is_valid(str(it["sellerAuthId"]))
    ]
    if not auth_oids:
        return items
    users = (
        await User.get_pymongo_collection()
        .find({"authId": {"$in": list(set(auth_oids))}}, {"authId": 1, "name": 1, "profile_image": 1})
        .to_list(length=len(auth_oids))
    )
    user_map = {str(u["authId"]): u for u in users}
    for it in items:
        prof = user_map.get(str(it.get("sellerAuthId") or ""))
        if prof:
            if prof.get("name"):
                it["sellerName"] = prof["name"]
            it["sellerImage"] = prof.get("profile_image")
    return items


async def search_listings(
    *,
    q: str = "",
    price_type: str | None = None,
    min_price: int | None = None,
    max_price: int | None = None,
    tag: str | None = None,
    sort: str = "recommended",
    page: int = 1,
    limit: int = 20,
    status_filter: str = "ACTIVE",
) -> dict[str, Any]:
    """Searches active marketplace listings via Typesense (typo-tolerant) with MongoDB fallback."""
    client = _get_typesense_client()
    cleaned_q = q.strip()

    if client is not None:
        try:
            await _ensure_collection(client)
            filters = [f"status:={status_filter}"]
            if price_type in ("FIXED", "NEGOTIABLE"):
                filters.append(f"priceType:={price_type}")
            if min_price is not None:
                filters.append(f"priceCoins:>={min_price}")
            if max_price is not None:
                filters.append(f"priceCoins:<={max_price}")
            if tag:
                safe_tag = tag.strip().lower().lstrip("#").replace("`", "")
                filters.append(f"tags:=`{safe_tag}`")

            sort_expr = "trustScore:desc,createdAtTs:desc"
            if sort == "newest":
                sort_expr = "createdAtTs:desc"
            elif sort == "price_asc":
                sort_expr = "priceCoins:asc,trustScore:desc,createdAtTs:desc"
            elif sort == "price_desc":
                sort_expr = "priceCoins:desc,trustScore:desc,createdAtTs:desc"

            search_params: dict[str, Any] = {
                "q": cleaned_q or "*",
                "query_by": "title,tags,division,loginTypes,loginType,description,sellerName",
                "query_by_weights": "5,4,3,2,2,1,1",
                "num_typos": "2,1,1,1,1,1,1",
                "prefix": True,
                "filter_by": " && ".join(filters),
                "sort_by": sort_expr if not cleaned_q else f"_text_match:desc,{sort_expr}",
                "page": page,
                "per_page": limit,
            }
            ts_res = await client.collections[TYPESENSE_COLLECTION].documents.search(
                cast(Any, search_params)
            )
            hits = ts_res.get("hits") or []
            found = int(ts_res.get("found") or 0)
            hit_oids: list[ObjectId] = []
            for h in hits:
                doc_id = str((h.get("document") or {}).get("id") or "")
                if doc_id and ObjectId.is_valid(doc_id):
                    hit_oids.append(ObjectId(doc_id))
            if hit_oids:
                rows = (
                    await MarketplaceListing.get_pymongo_collection()
                    .find({"_id": {"$in": hit_oids}, "isDeleted": {"$ne": True}})
                    .to_list(length=len(hit_oids))
                )
                row_map = {str(r["_id"]): r for r in rows}
                ordered = [
                    serialize(row_map[str(oid)])
                    for oid in hit_oids
                    if str(oid) in row_map
                ]
                ordered = await _hydrate_seller_profiles(ordered)
                total_page = max(1, (found + limit - 1) // limit)
                return {
                    "engine": "typesense",
                    "data": ordered,
                    "meta": {
                        "page": page,
                        "limit": limit,
                        "total": found,
                        "totalPage": total_page,
                    },
                }
            if found == 0 and cleaned_q:
                return {
                    "engine": "typesense",
                    "data": [],
                    "meta": {"page": page, "limit": limit, "total": 0, "totalPage": 1},
                }
        except Exception as exc:
            logger.warning(f"Typesense search fallback to MongoDB: {type(exc).__name__}: {exc}")

    # MongoDB indexed fallback
    mongo_filter = _build_mongo_search_filter(
        q=cleaned_q,
        price_type=price_type,
        min_price=min_price,
        max_price=max_price,
        tag=tag,
        status_filter=status_filter,
    )
    sort_spec: list[tuple[str, int]] = [("trustScore", -1), ("createdAt", -1), ("_id", -1)]
    if sort == "newest":
        sort_spec = [("createdAt", -1), ("_id", -1)]
    elif sort == "price_asc":
        sort_spec = [("priceCoins", 1), ("trustScore", -1), ("createdAt", -1)]
    elif sort == "price_desc":
        sort_spec = [("priceCoins", -1), ("trustScore", -1), ("createdAt", -1)]

    skip = (page - 1) * limit
    col = MarketplaceListing.get_pymongo_collection()
    rows = await col.find(mongo_filter).sort(sort_spec).skip(skip).limit(limit).to_list(length=limit)
    total = await col.count_documents(mongo_filter)
    total_page = max(1, (total + limit - 1) // limit) if total > 0 else 1

    items = await _hydrate_seller_profiles([serialize(r) for r in rows])
    return {
        "engine": "mongodb",
        "data": items,
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": total_page,
        },
    }
