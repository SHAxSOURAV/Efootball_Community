"""Admin Giveaway Lifecycle, Analytics, Fraud Flags, Refund & Chat Service."""

import asyncio
import csv
import io
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument

from src.app.module.admin.audit_log_model import AuditLog
from src.app.module.giveaway.giveaway_draw_service import (
    _send_winner_admin_chat,
    dispatch_winner_notifications,
)
from src.app.module.giveaway.giveaway_entry_service import (
    sync_giveaway_lifecycle_statuses,
)
from src.app.module.giveaway.giveaway_model import (
    Giveaway,
    GiveawayDrawAudit,
    GiveawayEntry,
    GiveawayWinner,
)
from src.app.module.giveaway.giveaway_notification_service import (
    broadcast_giveaway_launch,
)
from src.app.module.user.user_model import User
from src.app.module.wallet.wallet_ledger_service import (
    apply_wallet_ledger_mutation,
    run_in_transaction,
)
from src.config import config
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.cloudinary import generate_upload_signature
from src.util.enum import EnumAuditAction, EnumNotificationType, EnumUserRole
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.post_notification import post_notification
from src.util.serialize import serialize

GAMEPLAN_TRANSFORMATION = "fl_strip_profile,c_limit,w_1280,h_1280,f_auto,q_auto"
GAMEPLAN_MAX_BYTES = 10 * 1024 * 1024


def _oid(value: Any, label: str = "ID") -> ObjectId:
    try:
        return ObjectId(str(value))
    except Exception as exc:
        raise ApiError(status.BAD_REQUEST, f"Invalid {label} format") from exc


async def _write_giveaway_audit(
    admin: AuthUserPayload,
    action: str,
    giveaway_oid: ObjectId,
    old_status: str,
    new_status: str,
    *,
    reason: str | None = None,
    note: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    now = utcnow()
    await AuditLog.get_pymongo_collection().insert_one(
        {
            "action": action,
            "performedBy": _oid(admin["authId"], "admin authId"),
            "performedByRole": admin.get("role", EnumUserRole.ADMIN),
            "targetAuthId": None,
            "targetUserId": None,
            "targetEmail": None,
            "targetRole": None,
            "reason": reason,
            "internalNote": note,
            "oldStatus": old_status,
            "newStatus": new_status,
            "metadata": {"giveawayId": str(giveaway_oid), **(metadata or {})},
            "isDeleted": False,
            "deletedAt": None,
            "createdAt": now,
            "updatedAt": now,
        }
    )


async def get_gameplan_upload_signature() -> dict[str, Any]:
    sig = generate_upload_signature(
        folder="efootball/giveaways/gameplans",
        transformation=GAMEPLAN_TRANSFORMATION,
        resource_type="image",
    )
    sig["maxFileSizeBytes"] = GAMEPLAN_MAX_BYTES
    sig["assetType"] = "giveaway_gameplan"
    return sig


async def create_giveaway(
    admin: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    admin_oid = _oid(admin["authId"], "admin authId")
    now = utcnow()
    publish_now = bool(payload.pop("publishNow", False))
    start_at = payload["startAt"]
    initial_status = (
        ("active" if start_at <= now else "scheduled") if publish_now else "draft"
    )

    doc: dict[str, Any] = {
        **payload,
        "status": initial_status,
        "totalEntries": 0,
        "uniqueParticipants": 0,
        "totalSparksSpent": 0,
        "totalCoinsSpent": 0,
        "nextTicketSeq": 1,
        "entriesFreezeHash": None,
        "launchNotifSentAt": None,
        "createdBy": admin_oid,
        "updatedBy": admin_oid,
        "isDeleted": False,
        "deletedAt": None,
        "createdAt": now,
        "updatedAt": now,
    }
    ins = await Giveaway.get_pymongo_collection().insert_one(doc)
    doc["_id"] = ins.inserted_id
    await _write_giveaway_audit(
        admin,
        EnumAuditAction.GIVEAWAY_CREATE,
        ins.inserted_id,
        "none",
        initial_status,
        metadata={"title": doc["title"]},
    )
    if initial_status == "active":
        fire_and_forget(broadcast_giveaway_launch(ins.inserted_id))
    return serialize(doc)


async def update_giveaway(
    admin: AuthUserPayload, giveaway_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    giveaway_oid = _oid(giveaway_id, "giveaway ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    col = Giveaway.get_pymongo_collection()
    existing = await col.find_one({"_id": giveaway_oid, "isDeleted": {"$ne": True}})
    if not existing:
        raise ApiError(status.NOT_FOUND, "Giveaway not found")

    if existing["status"] in ("drawn", "prize_delivered", "cancelled"):
        raise ApiError(
            status.CONFLICT,
            f"Cannot modify a giveaway in '{existing['status']}' state",
        )

    clear_cap = bool(payload.pop("clearMaxEntriesPerUser", False))
    updates = {k: v for k, v in payload.items() if v is not None}
    if clear_cap:
        updates["maxEntriesPerUser"] = None

    new_start = updates.get("startAt", existing["startAt"])
    new_end = updates.get("endAt", existing["endAt"])
    if new_end <= new_start:
        raise ApiError(status.BAD_REQUEST, "endAt must be after startAt")

    if int(existing.get("totalEntries") or 0) > 0 and (
        "currencyMode" in updates
        or "entryPriceSparks" in updates
        or "entryPriceCoins" in updates
    ):
        raise ApiError(
            status.CONFLICT,
            "Cannot modify giveaway pricing or currencyMode after entries have been submitted",
        )

    sparks_per_coin = max(1, config.coin.sparks_per_coin)
    next_mode = str(updates.get("currencyMode") or existing.get("currencyMode") or "sparks_and_coin")
    next_sparks = int(
        updates["entryPriceSparks"]
        if "entryPriceSparks" in updates
        else existing.get("entryPriceSparks") or 0
    )
    next_coins = (
        int(updates["entryPriceCoins"])
        if "entryPriceCoins" in updates
        else existing.get("entryPriceCoins")
    )
    if (
        "currencyMode" in updates
        or "entryPriceSparks" in updates
        or "entryPriceCoins" in updates
    ):
        if next_mode == "coin_only":
            if next_coins is None or int(next_coins) < 1:
                raise ApiError(
                    status.BAD_REQUEST,
                    "COIN-only giveaways require entryPriceCoins >= 1",
                )
            updates["entryPriceSparks"] = 0
            updates["entryPriceCoins"] = int(next_coins)
        else:
            if next_sparks == 0:
                updates["entryPriceSparks"] = 0
                updates["entryPriceCoins"] = 0
            else:
                if next_sparks % sparks_per_coin != 0:
                    raise ApiError(
                        status.BAD_REQUEST,
                        f"entryPriceSparks must be a multiple of {sparks_per_coin}",
                    )
                updates["entryPriceSparks"] = next_sparks
                updates["entryPriceCoins"] = next_sparks // sparks_per_coin

    now = utcnow()
    updates["updatedBy"] = admin_oid
    updates["updatedAt"] = now

    updated = await col.find_one_and_update(
        {"_id": giveaway_oid},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise ApiError(status.NOT_FOUND, "Giveaway not found")

    await _write_giveaway_audit(
        admin,
        EnumAuditAction.GIVEAWAY_UPDATE,
        giveaway_oid,
        existing["status"],
        updated["status"],
        metadata={"updatedFields": list(updates.keys())},
    )
    return serialize(updated)


async def publish_giveaway(
    admin: AuthUserPayload, giveaway_id: str
) -> dict[str, Any]:
    giveaway_oid = _oid(giveaway_id, "giveaway ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    col = Giveaway.get_pymongo_collection()
    existing = await col.find_one({"_id": giveaway_oid, "isDeleted": {"$ne": True}})
    if not existing:
        raise ApiError(status.NOT_FOUND, "Giveaway not found")
    if existing["status"] not in ("draft", "scheduled"):
        raise ApiError(
            status.CONFLICT,
            f"Only draft or scheduled giveaways can be published (current: {existing['status']})",
        )

    now = utcnow()
    if existing["endAt"] <= now:
        raise ApiError(status.BAD_REQUEST, "Cannot publish a giveaway whose endAt is in the past")
    new_status = "active" if existing["startAt"] <= now else "scheduled"

    updated = await col.find_one_and_update(
        {"_id": giveaway_oid},
        {"$set": {"status": new_status, "updatedBy": admin_oid, "updatedAt": now}},
        return_document=ReturnDocument.AFTER,
    )
    await _write_giveaway_audit(
        admin, EnumAuditAction.GIVEAWAY_PUBLISH, giveaway_oid, existing["status"], new_status
    )
    if new_status == "active":
        fire_and_forget(broadcast_giveaway_launch(giveaway_oid))
    return serialize(updated)


async def end_giveaway(
    admin: AuthUserPayload, giveaway_id: str
) -> dict[str, Any]:
    giveaway_oid = _oid(giveaway_id, "giveaway ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    now = utcnow()
    col = Giveaway.get_pymongo_collection()
    existing = await col.find_one({"_id": giveaway_oid, "isDeleted": {"$ne": True}})
    if not existing:
        raise ApiError(status.NOT_FOUND, "Giveaway not found")
    if existing["status"] not in ("active", "scheduled"):
        raise ApiError(
            status.CONFLICT,
            f"Only active or scheduled giveaways can be ended (current: {existing['status']})",
        )

    updated = await col.find_one_and_update(
        {"_id": giveaway_oid},
        {"$set": {"status": "ended", "updatedBy": admin_oid, "updatedAt": now}},
        return_document=ReturnDocument.AFTER,
    )
    await _write_giveaway_audit(
        admin, EnumAuditAction.GIVEAWAY_END, giveaway_oid, existing["status"], "ended"
    )
    return serialize(updated)


async def cancel_giveaway_and_refund(
    admin: AuthUserPayload, giveaway_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """Cancels a giveaway and atomically refunds all non-voided Sparks entries."""
    giveaway_oid = _oid(giveaway_id, "giveaway ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    reason = str(payload["reason"])

    async def _tx(session: Any) -> dict[str, Any]:
        now = utcnow()
        g_col = Giveaway.get_pymongo_collection()
        existing = await g_col.find_one(
            {"_id": giveaway_oid, "isDeleted": {"$ne": True}}, session=session
        )
        if not existing:
            raise ApiError(status.NOT_FOUND, "Giveaway not found")
        if existing["status"] in ("drawn", "prize_delivered", "cancelled"):
            raise ApiError(
                status.CONFLICT,
                f"Cannot cancel a giveaway in '{existing['status']}' state",
            )

        updated = await g_col.find_one_and_update(
            {"_id": giveaway_oid, "status": existing["status"]},
            {
                "$set": {
                    "status": "cancelled",
                    "cancelledAt": now,
                    "cancelReason": reason,
                    "updatedBy": admin_oid,
                    "updatedAt": now,
                }
            },
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        if not updated:
            raise ApiError(status.CONFLICT, "Concurrent giveaway state change")

        entry_col = GiveawayEntry.get_pymongo_collection()
        entries = (
            await entry_col.find(
                {"giveawayId": giveaway_oid, "isVoided": {"$ne": True}},
                session=session,
            )
            .to_list(length=100000)
        )

        refunded_users: dict[str, dict[str, int]] = {}
        refund_count = 0
        total_refunded_sparks = 0
        total_refunded_coins = 0
        sparks_per_coin = max(1, config.coin.sparks_per_coin)

        for e in entries:
            paid_cur = e.get("paidCurrency")
            paid_amt = int(e.get("paidAmount") or 0)
            uid_str = str(e["userId"])

            if paid_cur in ("COIN", "SPARKS") and paid_amt > 0:
                await apply_wallet_ledger_mutation(
                    auth_oid=e["authId"],
                    user_oid=e["userId"],
                    ledger_type="GIVEAWAY_REFUND",
                    currency="COIN" if paid_cur == "COIN" else "SPARKS",
                    amount=paid_amt,
                    reference_id=str(giveaway_oid),
                    idempotency_key=f"giveaway_refund:{e['_id']}",
                    note=f"Giveaway cancelled refund ({paid_cur}): {existing['title']} ({reason})",
                    performed_by=admin_oid,
                    check_ban=False,
                    require_unfrozen=False,
                    session=session,
                )
                refund_count += 1
                user_totals = refunded_users.setdefault(uid_str, {"COIN": 0, "SPARKS": 0})
                user_totals[paid_cur] += paid_amt
                if paid_cur == "COIN":
                    total_refunded_coins += paid_amt
                else:
                    total_refunded_sparks += paid_amt
            else:
                # Legacy entry fallback
                cost = int(e.get("totalCostSparks") or 0)
                if cost > 0:
                    b_used = int(e.get("bonusSparksUsed") or 0)
                    w_used = int(e.get("withdrawableSparksUsed") or 0)
                    if b_used + w_used != cost:
                        b_used = cost
                        w_used = 0
                    c_refund = w_used // sparks_per_coin
                    s_refund = b_used + (w_used % sparks_per_coin)
                    user_totals = refunded_users.setdefault(uid_str, {"COIN": 0, "SPARKS": 0})
                    if c_refund > 0:
                        await apply_wallet_ledger_mutation(
                            auth_oid=e["authId"],
                            user_oid=e["userId"],
                            ledger_type="GIVEAWAY_REFUND",
                            currency="COIN",
                            amount=c_refund,
                            reference_id=str(giveaway_oid),
                            idempotency_key=f"giveaway_refund:{e['_id']}:coin",
                            note=f"Giveaway cancelled refund (COIN): {existing['title']} ({reason})",
                            performed_by=admin_oid,
                            check_ban=False,
                            require_unfrozen=False,
                            session=session,
                        )
                        total_refunded_coins += c_refund
                        user_totals["COIN"] += c_refund
                    if s_refund > 0:
                        await apply_wallet_ledger_mutation(
                            auth_oid=e["authId"],
                            user_oid=e["userId"],
                            ledger_type="GIVEAWAY_REFUND",
                            currency="SPARKS",
                            amount=s_refund,
                            reference_id=str(giveaway_oid),
                            idempotency_key=f"giveaway_refund:{e['_id']}:sparks",
                            note=f"Giveaway cancelled refund (SPARKS): {existing['title']} ({reason})",
                            performed_by=admin_oid,
                            check_ban=False,
                            require_unfrozen=False,
                            session=session,
                        )
                        total_refunded_sparks += s_refund
                        user_totals["SPARKS"] += s_refund
                    refund_count += 1

            await entry_col.update_one(
                {"_id": e["_id"]},
                {
                    "$set": {
                        "isVoided": True,
                        "voidReason": f"Giveaway cancelled: {reason}",
                        "voidedAt": now,
                        "updatedAt": now,
                    }
                },
                session=session,
            )

        return {
            "giveaway": serialize(updated),
            "oldStatus": existing["status"],
            "refundedEntries": refund_count,
            "totalRefundedSparks": total_refunded_sparks,
            "totalRefundedCoins": total_refunded_coins,
            "refundedUsers": refunded_users,
            "title": existing["title"],
        }

    result = await run_in_transaction(_tx)
    await _write_giveaway_audit(
        admin,
        EnumAuditAction.GIVEAWAY_CANCEL,
        giveaway_oid,
        result["oldStatus"],
        "cancelled",
        reason=reason,
        metadata={
            "refundedEntries": result["refundedEntries"],
            "totalRefundedSparks": result["totalRefundedSparks"],
            "totalRefundedCoins": result["totalRefundedCoins"],
        },
    )
    for uid_str, amts in result["refundedUsers"].items():
        parts = []
        if amts.get("COIN", 0) > 0:
            parts.append(f"{amts['COIN']} {config.coin.coin_name}")
        if amts.get("SPARKS", 0) > 0:
            parts.append(f"{amts['SPARKS']} {config.coin.sparks_name}")
        refund_summary = " and ".join(parts) if parts else "0"
        fire_and_forget(
            post_notification(
                title="Giveaway Cancelled & Refunded",
                message=f"'{result['title']}' was cancelled. {refund_summary} refunded to your wallet.",
                to_id=uid_str,
                notification_type=EnumNotificationType.GIVEAWAY,
                data={"type": "giveaway_refund", "giveawayId": str(giveaway_oid)},
            )
        )
    return result


async def mark_prize_delivered(
    admin: AuthUserPayload, giveaway_id: str, winner_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    giveaway_oid = _oid(giveaway_id, "giveaway ID")
    winner_oid = _oid(winner_id, "winner ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    now = utcnow()

    w_col = GiveawayWinner.get_pymongo_collection()
    updated = await w_col.find_one_and_update(
        {
            "_id": winner_oid,
            "giveawayId": giveaway_oid,
            "status": {"$in": ["pending_claim", "claimed"]},
        },
        {
            "$set": {
                "status": "prize_delivered",
                "deliveredAt": now,
                "deliveredBy": admin_oid,
                "updatedAt": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise ApiError(status.CONFLICT, "Winner not found or not deliverable")

    remaining = await w_col.count_documents(
        {
            "giveawayId": giveaway_oid,
            "status": {"$in": ["pending_claim", "claimed"]},
        }
    )
    if remaining == 0:
        await Giveaway.get_pymongo_collection().update_one(
            {"_id": giveaway_oid, "status": "drawn"},
            {
                "$set": {
                    "status": "prize_delivered",
                    "prizeDeliveredAt": now,
                    "updatedBy": admin_oid,
                    "updatedAt": now,
                }
            },
        )

    await _write_giveaway_audit(
        admin,
        EnumAuditAction.GIVEAWAY_PRIZE_DELIVERED,
        giveaway_oid,
        updated.get("status", "claimed"),
        "prize_delivered",
        note=payload.get("note"),
        metadata={"winnerId": str(winner_oid)},
    )
    fire_and_forget(
        post_notification(
            title="Giveaway Prize Delivered",
            message="Your giveaway prize has been marked as delivered.",
            to_id=str(updated["winnerUserId"]),
            notification_type=EnumNotificationType.GIVEAWAY,
            data={"type": "giveaway_delivered", "giveawayId": str(giveaway_oid)},
        )
    )
    return serialize(updated)


async def retry_winner_notify(
    admin: AuthUserPayload, giveaway_id: str, winner_id: str
) -> dict[str, Any]:
    giveaway_oid = _oid(giveaway_id, "giveaway ID")
    winner_oid = _oid(winner_id, "winner ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    await dispatch_winner_notifications(giveaway_oid, admin_oid, winner_oid)
    doc = await GiveawayWinner.get_pymongo_collection().find_one({"_id": winner_oid})
    if not doc:
        raise ApiError(status.NOT_FOUND, "Winner not found")
    return serialize(doc)


async def send_winner_chat_message(
    admin: AuthUserPayload, giveaway_id: str, winner_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    giveaway_oid = _oid(giveaway_id, "giveaway ID")
    winner_oid = _oid(winner_id, "winner ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    giveaway, winner = await asyncio.gather(
        Giveaway.get_pymongo_collection().find_one({"_id": giveaway_oid}),
        GiveawayWinner.get_pymongo_collection().find_one(
            {"_id": winner_oid, "giveawayId": giveaway_oid}
        ),
    )
    if not giveaway or not winner:
        raise ApiError(status.NOT_FOUND, "Giveaway or winner not found")

    chat_oid = await _send_winner_admin_chat(
        admin_oid=admin_oid,
        winner_user_oid=winner["winnerUserId"],
        giveaway_title=giveaway["title"],
        giveaway_oid=giveaway_oid,
        winner_oid=winner_oid,
        prize_summary=giveaway.get("prizeSummary", ""),
        custom_message=str(payload["message"]),
        client_temp_id=f"admin_follow:{winner_oid}:{int(utcnow().timestamp() * 1000)}",
    )
    if chat_oid and not winner.get("chatId"):
        await GiveawayWinner.get_pymongo_collection().update_one(
            {"_id": winner_oid}, {"$set": {"chatId": chat_oid, "updatedAt": utcnow()}}
        )
    return {"chatId": str(chat_oid) if chat_oid else None, "sent": True}


async def list_admin_giveaways(query_params: dict[str, Any]) -> dict[str, Any]:
    await sync_giveaway_lifecycle_statuses()
    page = max(1, int(query_params.get("page", 1)))
    limit = max(1, min(50, int(query_params.get("limit", 20))))
    skip = (page - 1) * limit
    status_filter = str(query_params.get("status", "all")).strip().lower()

    filter_query: dict[str, Any] = {"isDeleted": {"$ne": True}}
    if status_filter and status_filter != "all":
        filter_query["status"] = status_filter

    col = Giveaway.get_pymongo_collection()
    docs, total = await asyncio.gather(
        col.find(filter_query)
        .sort([("createdAt", -1)])
        .skip(skip)
        .limit(limit)
        .to_list(length=limit),
        col.count_documents(filter_query),
    )
    total_page = (total + limit - 1) // limit if total > 0 else 1
    return {
        "data": serialize(docs),
        "meta": {"page": page, "limit": limit, "total": total, "totalPage": total_page},
    }


async def get_admin_giveaway_detail(giveaway_id: str) -> dict[str, Any]:
    await sync_giveaway_lifecycle_statuses()
    giveaway_oid = _oid(giveaway_id, "giveaway ID")
    doc = await Giveaway.get_pymongo_collection().find_one(
        {"_id": giveaway_oid, "isDeleted": {"$ne": True}}
    )
    if not doc:
        raise ApiError(status.NOT_FOUND, "Giveaway not found")

    top_pipeline: list[dict[str, Any]] = [
        {"$match": {"giveawayId": giveaway_oid, "isVoided": {"$ne": True}}},
        {
            "$group": {
                "_id": "$authId",
                "entries": {"$sum": "$entryCount"},
                "sparksSpent": {"$sum": "$totalCostSparks"},
            }
        },
        {"$sort": {"entries": -1}},
        {"$limit": 10},
    ]

    top_cursor = await GiveawayEntry.get_pymongo_collection().aggregate(top_pipeline)
    winners, audits, top_rows = await asyncio.gather(
        GiveawayWinner.get_pymongo_collection()
        .find({"giveawayId": giveaway_oid})
        .sort([("rank", 1), ("createdAt", -1)])
        .to_list(length=100),
        GiveawayDrawAudit.get_pymongo_collection()
        .find({"giveawayId": giveaway_oid})
        .sort([("attemptNumber", -1)])
        .to_list(length=20),
        top_cursor.to_list(length=10),
    )

    auth_oids = list(
        {w["winnerAuthId"] for w in winners} | {r["_id"] for r in top_rows}
    )
    user_map: dict[str, dict[str, Any]] = {}
    if auth_oids:
        users = (
            await User.get_pymongo_collection()
            .find(
                {"authId": {"$in": auth_oids}},
                {"authId": 1, "name": 1, "email": 1, "profile_image": 1, "winnerBadge": 1},
            )
            .to_list(length=len(auth_oids))
        )
        user_map = {str(u["authId"]): u for u in users}

    enriched_winners = []
    for w in winners:
        u = user_map.get(str(w["winnerAuthId"]), {})
        item = serialize(w)
        item["winnerName"] = u.get("name") or "Player"
        item["winnerEmail"] = u.get("email") or ""
        item["winnerImage"] = u.get("profile_image")
        enriched_winners.append(item)

    top_participants = []
    for r in top_rows:
        u = user_map.get(str(r["_id"]), {})
        top_participants.append(
            {
                "authId": str(r["_id"]),
                "name": u.get("name") or "Player",
                "email": u.get("email") or "",
                "entries": int(r["entries"]),
                "sparksSpent": int(r["sparksSpent"]),
            }
        )

    return {
        "giveaway": serialize(doc),
        "winners": enriched_winners,
        "drawAudits": serialize(audits),
        "topParticipants": top_participants,
    }


async def list_giveaway_entries(
    giveaway_id: str, query_params: dict[str, Any]
) -> dict[str, Any]:
    giveaway_oid = _oid(giveaway_id, "giveaway ID")
    page = max(1, int(query_params.get("page", 1)))
    limit = max(1, min(100, int(query_params.get("limit", 25))))
    skip = (page - 1) * limit

    col = GiveawayEntry.get_pymongo_collection()
    docs, total = await asyncio.gather(
        col.find({"giveawayId": giveaway_oid})
        .sort([("createdAt", -1)])
        .skip(skip)
        .limit(limit)
        .to_list(length=limit),
        col.count_documents({"giveawayId": giveaway_oid}),
    )

    auth_oids = list({d["authId"] for d in docs})
    user_map: dict[str, dict[str, Any]] = {}
    if auth_oids:
        users = (
            await User.get_pymongo_collection()
            .find({"authId": {"$in": auth_oids}}, {"authId": 1, "name": 1, "email": 1})
            .to_list(length=len(auth_oids))
        )
        user_map = {str(u["authId"]): u for u in users}

    items = []
    for d in docs:
        u = user_map.get(str(d["authId"]), {})
        item = serialize(d)
        item["userName"] = u.get("name") or "Player"
        item["userEmail"] = u.get("email") or ""
        items.append(item)

    total_page = (total + limit - 1) // limit if total > 0 else 1
    return {
        "data": items,
        "meta": {"page": page, "limit": limit, "total": total, "totalPage": total_page},
    }


async def get_giveaway_fraud_flags(giveaway_id: str) -> dict[str, Any]:
    """Detects shared IP or shared deviceId clusters across distinct user accounts."""
    giveaway_oid = _oid(giveaway_id, "giveaway ID")
    col = GiveawayEntry.get_pymongo_collection()

    ip_pipeline: list[dict[str, Any]] = [
        {"$match": {"giveawayId": giveaway_oid, "ipAddress": {"$nin": ["", "unknown"]}}},
        {
            "$group": {
                "_id": "$ipAddress",
                "authIds": {"$addToSet": "$authId"},
                "totalEntries": {"$sum": "$entryCount"},
            }
        },
        {"$addFields": {"userCount": {"$size": "$authIds"}}},
        {"$match": {"userCount": {"$gt": 1}}},
        {"$sort": {"userCount": -1, "totalEntries": -1}},
        {"$limit": 50},
    ]
    device_pipeline: list[dict[str, Any]] = [
        {"$match": {"giveawayId": giveaway_oid, "deviceId": {"$nin": [None, ""]}}},
        {
            "$group": {
                "_id": "$deviceId",
                "authIds": {"$addToSet": "$authId"},
                "totalEntries": {"$sum": "$entryCount"},
            }
        },
        {"$addFields": {"userCount": {"$size": "$authIds"}}},
        {"$match": {"userCount": {"$gt": 1}}},
        {"$sort": {"userCount": -1, "totalEntries": -1}},
        {"$limit": 50},
    ]

    ip_cursor, device_cursor = await asyncio.gather(
        col.aggregate(ip_pipeline),
        col.aggregate(device_pipeline),
    )
    shared_ips, shared_devices = await asyncio.gather(
        ip_cursor.to_list(length=50),
        device_cursor.to_list(length=50),
    )
    return {
        "sharedIps": serialize(shared_ips),
        "sharedDevices": serialize(shared_devices),
    }


async def export_giveaway_entries_csv(giveaway_id: str) -> str:
    giveaway_oid = _oid(giveaway_id, "giveaway ID")
    entries = (
        await GiveawayEntry.get_pymongo_collection()
        .find({"giveawayId": giveaway_oid})
        .sort([("ticketStart", 1)])
        .to_list(length=100000)
    )
    auth_oids = list({e["authId"] for e in entries})
    user_map: dict[str, dict[str, Any]] = {}
    if auth_oids:
        users = (
            await User.get_pymongo_collection()
            .find({"authId": {"$in": auth_oids}}, {"authId": 1, "name": 1, "email": 1})
            .to_list(length=len(auth_oids))
        )
        user_map = {str(u["authId"]): u for u in users}

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "EntryID",
            "AuthID",
            "Name",
            "Email",
            "eFootballID",
            "EntryCount",
            "PriceSnapshot",
            "TotalSparks",
            "TicketStart",
            "TicketEnd",
            "Voided",
            "DeviceID",
            "IPAddress",
            "CreatedAt",
        ]
    )
    for e in entries:
        u = user_map.get(str(e["authId"]), {})
        writer.writerow(
            [
                str(e["_id"]),
                str(e["authId"]),
                u.get("name", ""),
                u.get("email", ""),
                e.get("userEfootballId") or "",
                e["entryCount"],
                e["pricePerEntrySnapshot"],
                e["totalCostSparks"],
                e["ticketStart"],
                e["ticketEnd"],
                bool(e.get("isVoided", False)),
                e.get("deviceId") or "",
                e.get("ipAddress") or "",
                e["createdAt"].isoformat() if e.get("createdAt") else "",
            ]
        )
    return buf.getvalue()
