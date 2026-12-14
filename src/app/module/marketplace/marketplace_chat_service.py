"""Immutable Marketplace Group Chat Service (Buyer, Seller & @admin Escalation)."""

from __future__ import annotations

import re
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument

from src.app.module.admin.admin_model import Admin
from src.app.module.admin.audit_log_model import AuditLog
from src.app.module.marketplace.marketplace_model import (
    MarketplaceListing,
    MarketplaceMessage,
    MarketplaceOffer,
    MarketplaceOrder,
    MarketplaceThread,
)
from src.app.module.user.user_model import User
from src.app.module.wallet.wallet_ledger_service import (
    get_active_coin_ban_for_auth,
    resolve_wallet_balances,
)
from src.app.module.wallet.wallet_model import Wallet
from src.connection.socket_server import sio
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.enum import (
    EnumAuditAction,
    EnumNotificationType,
    EnumSocketEvent,
    EnumUserRole,
)
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.post_notification import post_notification, resolve_profile_user_ids
from src.util.serialize import serialize

MENTION_ADMIN_RE = re.compile(r"(?i)(?:^|\s)@admin\b")


def _oid(val: Any, label: str = "ID") -> ObjectId:
    try:
        return ObjectId(str(val))
    except Exception as exc:
        raise ApiError(status.BAD_REQUEST, f"Invalid {label} format") from exc


def _is_admin(user_data: AuthUserPayload) -> bool:
    return user_data.get("role") in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN)


async def _batch_profiles(auth_oids: list[ObjectId]) -> dict[str, dict[str, Any]]:
    unique = list({oid for oid in auth_oids if oid is not None})
    if not unique:
        return {}
    users = (
        await User.get_pymongo_collection()
        .find(
            {"authId": {"$in": unique}},
            {"_id": 1, "authId": 1, "name": 1, "email": 1, "profile_image": 1, "isOnline": 1},
        )
        .to_list(length=len(unique))
    )
    admins = (
        await Admin.get_pymongo_collection()
        .find(
            {"authId": {"$in": unique}},
            {"_id": 1, "authId": 1, "name": 1, "email": 1, "profile_image": 1},
        )
        .to_list(length=len(unique))
    )
    out: dict[str, dict[str, Any]] = {}
    for row in [*admins, *users]:
        out[str(row["authId"])] = {
            "authId": str(row["authId"]),
            "userId": str(row["_id"]),
            "name": row.get("name") or "Player",
            "email": row.get("email") or "",
            "profile_image": row.get("profile_image"),
            "isOnline": bool(row.get("isOnline", False)),
        }
    return out


async def append_system_message(
    *,
    thread: dict[str, Any],
    sender_auth_oid: ObjectId,
    sender_role: str,
    sender_name: str,
    message_type: str,
    body: str,
    offer_id: ObjectId | None = None,
    offer_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    now = utcnow()
    msg_doc = {
        "threadId": thread["_id"],
        "listingId": thread["listingId"],
        "senderAuthId": sender_auth_oid,
        "senderUserId": None,
        "senderRole": sender_role,
        "senderName": sender_name,
        "messageType": message_type,
        "body": body,
        "photos": [],
        "mentionsAdmin": False,
        "offerId": offer_id,
        "offerSnapshot": offer_snapshot,
        "clientTempId": None,
        "createdAt": now,
        "updatedAt": now,
    }
    ins = await MarketplaceMessage.get_pymongo_collection().insert_one(msg_doc)
    msg_doc["_id"] = ins.inserted_id

    await MarketplaceThread.get_pymongo_collection().update_one(
        {"_id": thread["_id"]},
        {
            "$set": {
                "lastMessageText": body[:160],
                "lastMessageAt": now,
                "lastMessageSenderAuthId": sender_auth_oid,
                "updatedAt": now,
            }
        },
    )
    serialized = serialize(msg_doc)
    await _emit_thread_message(thread, serialized)
    return serialized


async def _emit_thread_message(thread: dict[str, Any], msg_data: dict[str, Any]) -> None:
    payload = {"threadId": str(thread["_id"]), "message": msg_data}
    rooms = {str(thread["sellerAuthId"]), str(thread["buyerAuthId"])}
    if thread.get("adminEscalated"):
        rooms.add("admin")
    for room in rooms:
        try:
            await sio.emit(EnumSocketEvent.MARKETPLACE_MESSAGE, payload, room=room)
        except Exception:
            pass


async def _check_fixed_price_coin_gate(
    listing: dict[str, Any], buyer_auth_oid: ObjectId, thread: dict[str, Any] | None
) -> None:
    if listing.get("priceType") != "FIXED":
        return
    if thread and (thread.get("activeOrderId") is not None or thread.get("adminEscalated")):
        return
    wallet = await Wallet.get_pymongo_collection().find_one({"authId": buyer_auth_oid})
    coin_balance, _ = resolve_wallet_balances(wallet)
    required = int(listing.get("priceCoins") or 0)
    if coin_balance < required:
        raise ApiError(
            status.FORBIDDEN,
            f"Fixed-price listing requires at least {required} COIN in your wallet (current: {coin_balance} COIN).",
            code="INSUFFICIENT_COIN_FOR_FIXED_LISTING",
        )


async def start_or_get_thread(
    user_data: AuthUserPayload, listing_id: str, initial_message: str | None = None
) -> dict[str, Any]:
    buyer_auth_oid = _oid(user_data["authId"], "authId")
    buyer_user_oid = _oid(user_data["userId"], "userId")
    listing_oid = _oid(listing_id, "listingId")

    active_ban = await get_active_coin_ban_for_auth(buyer_auth_oid)
    if active_ban:
        raise ApiError(
            status.FORBIDDEN,
            f"Marketplace chat suspended: {active_ban.get('reason', 'Policy violation')}",
        )

    listing = await MarketplaceListing.get_pymongo_collection().find_one(
        {"_id": listing_oid, "isDeleted": {"$ne": True}}
    )
    if not listing:
        raise ApiError(status.NOT_FOUND, "Listing not found")
    if listing["sellerAuthId"] == buyer_auth_oid:
        raise ApiError(status.BAD_REQUEST, "You cannot start a buy chat on your own listing")

    existing = await MarketplaceThread.get_pymongo_collection().find_one(
        {"listingId": listing_oid, "buyerAuthId": buyer_auth_oid}
    )
    if existing:
        if initial_message and initial_message.strip():
            await send_trade_message(
                user_data, str(existing["_id"]), {"body": initial_message.strip()}
            )
            existing = await MarketplaceThread.get_pymongo_collection().find_one(
                {"_id": existing["_id"]}
            )
        return await _hydrate_thread_summary(existing or {})

    if listing["status"] != "ACTIVE":
        raise ApiError(status.CONFLICT, "This listing is no longer open for new buyer chats")

    await _check_fixed_price_coin_gate(listing, buyer_auth_oid, None)

    now = utcnow()
    thread_doc = await MarketplaceThread.get_pymongo_collection().find_one_and_update(
        {"listingId": listing_oid, "buyerAuthId": buyer_auth_oid},
        {
            "$setOnInsert": {
                "listingId": listing_oid,
                "listingTitle": listing["title"],
                "listingImage": listing["gamePlanImage"],
                "listingPriceType": listing["priceType"],
                "listingPriceCoins": int(listing["priceCoins"]),
                "sellerAuthId": listing["sellerAuthId"],
                "sellerUserId": listing["sellerUserId"],
                "buyerAuthId": buyer_auth_oid,
                "buyerUserId": buyer_user_oid,
                "participants": [listing["sellerAuthId"], buyer_auth_oid],
                "adminEscalated": False,
                "escalatedAt": None,
                "escalatedByAuthId": None,
                "escalationReason": None,
                "activeOfferId": None,
                "activeOrderId": None,
                "lastMessageText": "",
                "lastMessageAt": now,
                "lastMessageSenderAuthId": None,
                "unreadBySeller": 0,
                "unreadByBuyer": 0,
                "unreadByAdmin": 0,
                "status": "OPEN",
                "isDeleted": False,
                "deletedAt": None,
                "createdAt": now,
                "updatedAt": now,
            }
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    assert thread_doc is not None
    await MarketplaceListing.get_pymongo_collection().update_one(
        {"_id": listing_oid}, {"$inc": {"chatCount": 1}}
    )
    if initial_message and initial_message.strip():
        await send_trade_message(
            user_data, str(thread_doc["_id"]), {"body": initial_message.strip()}
        )
        thread_doc = (
            await MarketplaceThread.get_pymongo_collection().find_one(
                {"_id": thread_doc["_id"]}
            )
            or thread_doc
        )
    return await _hydrate_thread_summary(thread_doc)


async def _hydrate_thread_summary(thread: dict[str, Any]) -> dict[str, Any]:
    profiles = await _batch_profiles([thread["sellerAuthId"], thread["buyerAuthId"]])
    out = serialize(thread)
    out["seller"] = profiles.get(str(thread["sellerAuthId"]))
    out["buyer"] = profiles.get(str(thread["buyerAuthId"]))
    return out


async def list_my_threads(
    user_data: AuthUserPayload, query_params: dict[str, Any]
) -> dict[str, Any]:
    auth_oid = _oid(user_data["authId"], "authId")
    limit = max(1, min(50, int(query_params.get("limit") or 20)))
    cursor_id = str(query_params.get("cursor") or "").strip()
    role_filter = str(query_params.get("role") or "all").strip().lower()

    if role_filter == "buying":
        filt: dict[str, Any] = {"buyerAuthId": auth_oid}
    elif role_filter == "selling":
        filt = {"sellerAuthId": auth_oid}
    else:
        filt = {"$or": [{"buyerAuthId": auth_oid}, {"sellerAuthId": auth_oid}]}

    if cursor_id and ObjectId.is_valid(cursor_id):
        filt["_id"] = {"$lt": ObjectId(cursor_id)}

    rows = (
        await MarketplaceThread.get_pymongo_collection()
        .find(filt)
        .sort([("lastMessageAt", -1), ("_id", -1)])
        .limit(limit + 1)
        .to_list(length=limit + 1)
    )
    has_more = len(rows) > limit
    items = rows[:limit]

    auth_ids: list[ObjectId] = []
    order_ids: list[ObjectId] = []
    for r in items:
        auth_ids.extend([r["sellerAuthId"], r["buyerAuthId"]])
        if r.get("activeOrderId"):
            order_ids.append(r["activeOrderId"])

    profiles = await _batch_profiles(auth_ids)
    orders_map: dict[str, dict[str, Any]] = {}
    if order_ids:
        o_rows = (
            await MarketplaceOrder.get_pymongo_collection()
            .find({"_id": {"$in": order_ids}}, {"_id": 1, "status": 1, "amountCoins": 1, "autoReleaseAt": 1})
            .to_list(length=len(order_ids))
        )
        orders_map = {str(o["_id"]): serialize(o) for o in o_rows}

    result = []
    for r in items:
        s = serialize(r)
        s["seller"] = profiles.get(str(r["sellerAuthId"]))
        s["buyer"] = profiles.get(str(r["buyerAuthId"]))
        s["activeOrder"] = orders_map.get(str(r.get("activeOrderId") or ""))
        result.append(s)

    next_cursor = str(items[-1]["_id"]) if has_more and items else None
    return {
        "data": result,
        "meta": {"limit": limit, "hasMore": has_more, "nextCursor": next_cursor},
    }


async def admin_list_threads(query_params: dict[str, Any]) -> dict[str, Any]:
    tab = str(query_params.get("tab") or "escalated").strip().lower()
    search = str(query_params.get("search") or "").strip()
    page = max(1, int(query_params.get("page") or 1))
    limit = max(1, min(50, int(query_params.get("limit") or 20)))
    skip = (page - 1) * limit

    filt: dict[str, Any] = {}
    if tab == "escalated":
        filt["adminEscalated"] = True
    elif tab == "escrow":
        filt["activeOrderId"] = {"$ne": None}
        filt["adminEscalated"] = True
    else:
        # Admins only inspect conversations where @admin was mentioned or a dispute occurred
        filt["adminEscalated"] = True

    if search:
        rx = {"$regex": re.escape(search), "$options": "i"}
        filt["$or"] = [{"listingTitle": rx}, {"lastMessageText": rx}]

    col = MarketplaceThread.get_pymongo_collection()
    rows = (
        await col.find(filt)
        .sort([("lastMessageAt", -1), ("_id", -1)])
        .skip(skip)
        .limit(limit)
        .to_list(length=limit)
    )
    total = await col.count_documents(filt)

    auth_ids: list[ObjectId] = []
    order_ids: list[ObjectId] = []
    for r in rows:
        auth_ids.extend([r["sellerAuthId"], r["buyerAuthId"]])
        if r.get("activeOrderId"):
            order_ids.append(r["activeOrderId"])

    profiles = await _batch_profiles(auth_ids)
    orders_map: dict[str, dict[str, Any]] = {}
    if order_ids:
        o_rows = (
            await MarketplaceOrder.get_pymongo_collection()
            .find({"_id": {"$in": order_ids}})
            .to_list(length=len(order_ids))
        )
        orders_map = {str(o["_id"]): serialize(o) for o in o_rows}

    data = []
    for r in rows:
        item = serialize(r)
        item["seller"] = profiles.get(str(r["sellerAuthId"]))
        item["buyer"] = profiles.get(str(r["buyerAuthId"]))
        item["activeOrder"] = orders_map.get(str(r.get("activeOrderId") or ""))
        data.append(item)

    return {
        "data": data,
        "meta": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPage": max(1, (total + limit - 1) // limit),
        },
    }


def _assert_thread_access(thread: dict[str, Any], user_data: AuthUserPayload) -> str:
    auth_oid = _oid(user_data["authId"], "authId")
    if auth_oid == thread["sellerAuthId"]:
        return "SELLER"
    if auth_oid == thread["buyerAuthId"]:
        return "BUYER"
    if _is_admin(user_data) and thread.get("adminEscalated"):
        return "ADMIN"
    raise ApiError(
        status.FORBIDDEN,
        "Access denied: admins can view trade chats only after @admin is mentioned or a dispute is raised.",
    )


async def get_thread_messages(
    user_data: AuthUserPayload, thread_id: str, query_params: dict[str, Any]
) -> dict[str, Any]:
    thread_oid = _oid(thread_id, "threadId")
    thread = await MarketplaceThread.get_pymongo_collection().find_one({"_id": thread_oid})
    if not thread:
        raise ApiError(status.NOT_FOUND, "Trade conversation not found")

    viewer_role = _assert_thread_access(thread, user_data)
    limit = max(1, min(100, int(query_params.get("limit") or 30)))
    before = str(query_params.get("before") or "").strip()

    msg_filt: dict[str, Any] = {"threadId": thread_oid}
    if before and ObjectId.is_valid(before):
        msg_filt["_id"] = {"$lt": ObjectId(before)}

    msgs = (
        await MarketplaceMessage.get_pymongo_collection()
        .find(msg_filt)
        .sort("_id", -1)
        .limit(limit + 1)
        .to_list(length=limit + 1)
    )
    has_more = len(msgs) > limit
    page_msgs = list(reversed(msgs[:limit]))

    # Clear unread counter for caller
    unread_field = (
        "unreadBySeller"
        if viewer_role == "SELLER"
        else ("unreadByBuyer" if viewer_role == "BUYER" else "unreadByAdmin")
    )
    await MarketplaceThread.get_pymongo_collection().update_one(
        {"_id": thread_oid}, {"$set": {unread_field: 0}}
    )

    listing = await MarketplaceListing.get_pymongo_collection().find_one(
        {"_id": thread["listingId"]}
    )
    active_offer = None
    if thread.get("activeOfferId"):
        active_offer = await MarketplaceOffer.get_pymongo_collection().find_one(
            {"_id": thread["activeOfferId"]}
        )
    active_order = None
    if thread.get("activeOrderId"):
        active_order = await MarketplaceOrder.get_pymongo_collection().find_one(
            {"_id": thread["activeOrderId"]}
        )

    profiles = await _batch_profiles([thread["sellerAuthId"], thread["buyerAuthId"]])
    next_before = str(page_msgs[0]["_id"]) if has_more and page_msgs else None

    return {
        "thread": {
            **serialize(thread),
            "seller": profiles.get(str(thread["sellerAuthId"])),
            "buyer": profiles.get(str(thread["buyerAuthId"])),
        },
        "listing": serialize(listing) if listing else None,
        "activeOffer": serialize(active_offer) if active_offer else None,
        "activeOrder": serialize(active_order) if active_order else None,
        "viewerRole": viewer_role,
        "messages": [serialize(m) for m in page_msgs],
        "meta": {"limit": limit, "hasMore": has_more, "nextBefore": next_before},
    }


async def escalate_thread_to_admin(
    thread: dict[str, Any],
    actor_auth_oid: ObjectId,
    actor_name: str,
    reason: str | None = None,
) -> dict[str, Any]:
    now = utcnow()
    updated = await MarketplaceThread.get_pymongo_collection().find_one_and_update(
        {"_id": thread["_id"]},
        {
            "$set": {
                "adminEscalated": True,
                "escalatedAt": thread.get("escalatedAt") or now,
                "escalatedByAuthId": thread.get("escalatedByAuthId") or actor_auth_oid,
                "escalationReason": reason or thread.get("escalationReason") or "@admin requested",
                "updatedAt": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    assert updated is not None
    if not thread.get("adminEscalated"):
        await append_system_message(
            thread=updated,
            sender_auth_oid=actor_auth_oid,
            sender_role="SYSTEM",
            sender_name="Marketplace Guard",
            message_type="SYSTEM",
            body=f"{actor_name} invited @admin. Admins can now view all past and future messages in this chat.",
        )
        await AuditLog.get_pymongo_collection().insert_one(
            {
                "action": EnumAuditAction.MARKETPLACE_ESCALATED,
                "performedBy": actor_auth_oid,
                "performedByRole": "USER",
                "targetAuthId": updated["sellerAuthId"],
                "targetUserId": updated["sellerUserId"],
                "targetEmail": "",
                "targetRole": EnumUserRole.USER,
                "reason": reason or "@admin mentioned in trade chat",
                "metadata": {
                    "threadId": str(updated["_id"]),
                    "listingId": str(updated["listingId"]),
                },
                "isDeleted": False,
                "deletedAt": None,
                "createdAt": now,
                "updatedAt": now,
            }
        )
        fire_and_forget(
            post_notification(
                title="Marketplace @admin Escalation",
                message=f"{actor_name} requested admin review on '{updated['listingTitle']}'.",
                to_id=None,
                sender_id=str(actor_auth_oid),
                notification_type=EnumNotificationType.MARKETPLACE,
                data={"type": "marketplace_escalation", "threadId": str(updated["_id"])},
            )
        )
    return updated


async def send_trade_message(
    user_data: AuthUserPayload, thread_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    thread_oid = _oid(thread_id, "threadId")
    sender_auth_oid = _oid(user_data["authId"], "authId")
    sender_user_oid = _oid(user_data["userId"], "userId")

    thread = await MarketplaceThread.get_pymongo_collection().find_one({"_id": thread_oid})
    if not thread:
        raise ApiError(status.NOT_FOUND, "Trade conversation not found")

    sender_role = _assert_thread_access(thread, user_data)

    listing = await MarketplaceListing.get_pymongo_collection().find_one(
        {"_id": thread["listingId"]}
    )
    if not listing:
        raise ApiError(status.NOT_FOUND, "Listing no longer exists")

    if (
        listing.get("status") in ("IN_ESCROW", "SOLD")
        and not thread.get("adminEscalated")
        and (
            thread.get("activeOrderId") is None
            or thread.get("activeOrderId") != listing.get("activeOrderId")
        )
    ):
        raise ApiError(
            status.CONFLICT,
            "This account has already been reserved or sold in another deal.",
            code="LISTING_ALREADY_SOLD",
        )

    if sender_role == "BUYER":
        await _check_fixed_price_coin_gate(listing, sender_auth_oid, thread)

    client_temp_id = (
        str(payload.get("clientTempId") or "").strip()[:64] or None
    )
    if client_temp_id:
        existing = await MarketplaceMessage.get_pymongo_collection().find_one(
            {
                "threadId": thread_oid,
                "senderAuthId": sender_auth_oid,
                "clientTempId": client_temp_id,
            }
        )
        if existing:
            return serialize(existing)

    body = str(payload.get("body") or "").strip()
    photos = [str(p) for p in (payload.get("photos") or [])[:2]]
    escalate_flag = bool(payload.get("escalateAdmin")) or bool(
        MENTION_ADMIN_RE.search(body)
    )
    if escalate_flag and not body:
        body = "@admin Please review this trade conversation."

    profiles = await _batch_profiles([sender_auth_oid])
    sender_name = (profiles.get(str(sender_auth_oid)) or {}).get("name") or (
        "Admin" if sender_role == "ADMIN" else "Player"
    )

    if escalate_flag and not thread.get("adminEscalated"):
        thread = await escalate_thread_to_admin(
            thread, sender_auth_oid, sender_name, reason=body[:200]
        )

    now = utcnow()
    msg_doc: dict[str, Any] = {
        "threadId": thread_oid,
        "listingId": thread["listingId"],
        "senderAuthId": sender_auth_oid,
        "senderUserId": sender_user_oid,
        "senderRole": sender_role,
        "senderName": sender_name,
        "messageType": "ADMIN_ACTION" if sender_role == "ADMIN" else "TEXT",
        "body": body,
        "photos": photos,
        "mentionsAdmin": escalate_flag,
        "offerId": None,
        "offerSnapshot": None,
        "clientTempId": client_temp_id,
        "createdAt": now,
        "updatedAt": now,
    }
    ins = await MarketplaceMessage.get_pymongo_collection().insert_one(msg_doc)
    msg_doc["_id"] = ins.inserted_id

    inc_fields: dict[str, int] = {}
    if sender_role != "SELLER":
        inc_fields["unreadBySeller"] = 1
    if sender_role != "BUYER":
        inc_fields["unreadByBuyer"] = 1
    if thread.get("adminEscalated") and sender_role != "ADMIN":
        inc_fields["unreadByAdmin"] = 1

    preview = body[:140] if body else "Sent a photo"
    await MarketplaceThread.get_pymongo_collection().update_one(
        {"_id": thread_oid},
        {
            "$set": {
                "lastMessageText": preview,
                "lastMessageAt": now,
                "lastMessageSenderAuthId": sender_auth_oid,
                "updatedAt": now,
            },
            **({"$inc": inc_fields} if inc_fields else {}),
        },
    )

    serialized = serialize(msg_doc)
    await _emit_thread_message(thread, serialized)

    # Notify recipient(s)
    recipient_auths: list[str] = []
    if sender_role != "SELLER":
        recipient_auths.append(str(thread["sellerAuthId"]))
    if sender_role != "BUYER":
        recipient_auths.append(str(thread["buyerAuthId"]))
    if recipient_auths:
        uid_map = await resolve_profile_user_ids(recipient_auths)
        for r_auth in recipient_auths:
            r_uid = uid_map.get(r_auth)
            if r_uid:
                fire_and_forget(
                    post_notification(
                        title=f"{sender_name} • {thread['listingTitle']}",
                        message=preview,
                        to_id=r_uid,
                        sender_id=str(sender_user_oid),
                        notification_type=EnumNotificationType.MARKETPLACE,
                        data={"type": "marketplace_chat", "threadId": str(thread_oid)},
                    )
                )

    return serialized
