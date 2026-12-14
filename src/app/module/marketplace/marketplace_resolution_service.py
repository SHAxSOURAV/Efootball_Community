"""Marketplace Disputes, 10-Hour Auto-Release & Admin Ratio Split / Compensation."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Literal

from bson import ObjectId
from pymongo import ReturnDocument

from src.app.module.admin.audit_log_model import AuditLog
from src.app.module.marketplace.marketplace_chat_service import (
    append_system_message,
    escalate_thread_to_admin,
)
from src.app.module.marketplace.marketplace_model import (
    MarketplaceListing,
    MarketplaceOrder,
    MarketplaceThread,
)
from src.app.module.marketplace.marketplace_search_service import (
    index_listing_in_typesense,
)
from src.app.module.marketplace.marketplace_service import (
    refresh_seller_trust_scores,
)
from src.app.module.user.user_model import User
from src.app.module.wallet.wallet_ledger_service import (
    apply_wallet_ledger_mutation,
    run_in_transaction,
)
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
from src.util.logger import logger
from src.util.post_notification import post_notification, resolve_profile_user_ids
from src.util.serialize import serialize


def _oid(val: Any, label: str = "ID") -> ObjectId:
    try:
        return ObjectId(str(val))
    except Exception as exc:
        raise ApiError(status.BAD_REQUEST, f"Invalid {label} format") from exc


async def emit_order_update(thread: dict[str, Any], order_data: dict[str, Any]) -> None:
    rooms = {str(thread["sellerAuthId"]), str(thread["buyerAuthId"])}
    if thread.get("adminEscalated"):
        rooms.add("admin")
    payload = {"threadId": str(thread["_id"]), "order": order_data}
    for room in rooms:
        try:
            await sio.emit(EnumSocketEvent.MARKETPLACE_ORDER_UPDATED, payload, room=room)
        except Exception:
            pass


async def notify_marketplace_users(
    auth_ids: list[str], title: str, message: str, thread_id: str
) -> None:
    uid_map = await resolve_profile_user_ids(auth_ids)
    for aid in auth_ids:
        uid = uid_map.get(aid)
        if uid:
            fire_and_forget(
                post_notification(
                    title=title,
                    message=message,
                    to_id=uid,
                    notification_type=EnumNotificationType.MARKETPLACE,
                    data={"type": "marketplace_chat", "threadId": thread_id},
                )
            )


async def dispute_order(
    user_data: AuthUserPayload, order_id: str, reason: str
) -> dict[str, Any]:
    actor_auth_oid = _oid(user_data["authId"], "authId")
    order_oid = _oid(order_id, "orderId")
    now = utcnow()

    updated = await MarketplaceOrder.get_pymongo_collection().find_one_and_update(
        {
            "_id": order_oid,
            "$or": [{"buyerAuthId": actor_auth_oid}, {"sellerAuthId": actor_auth_oid}],
            "status": {"$in": ["ESCROW_HELD", "DELIVERED_PENDING_CONFIRMATION"]},
        },
        {
            "$set": {
                "status": "DISPUTED",
                "autoReleasePaused": True,
                "disputedAt": now,
                "disputedByAuthId": actor_auth_oid,
                "disputeReason": reason.strip(),
                "updatedAt": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise ApiError(status.CONFLICT, "Order cannot be disputed in its current state")

    thread = await MarketplaceThread.get_pymongo_collection().find_one(
        {"_id": updated["threadId"]}
    )
    order_data = serialize(updated)
    if thread:
        actor_doc = await User.get_pymongo_collection().find_one(
            {"authId": actor_auth_oid}, {"name": 1}
        )
        actor_name = (actor_doc or {}).get("name") or "Participant"
        thread = await escalate_thread_to_admin(
            thread, actor_auth_oid, actor_name, reason=reason.strip()
        )
        await append_system_message(
            thread=thread,
            sender_auth_oid=actor_auth_oid,
            sender_role="SYSTEM",
            sender_name="Escrow Guard",
            message_type="DISPUTE",
            body=f"Dispute opened by {actor_name}: {reason.strip()}. Auto-release timer is paused pending admin review.",
        )
        await emit_order_update(thread, order_data)
        counterparty_auth = (
            str(updated["sellerAuthId"])
            if str(actor_auth_oid) == str(updated["buyerAuthId"])
            else str(updated["buyerAuthId"])
        )
        fire_and_forget(
            notify_marketplace_users(
                [counterparty_auth],
                "Escrow Dispute Opened",
                f"{actor_name} opened a dispute on '{thread['listingTitle']}'. Auto-release is paused for admin review.",
                str(thread["_id"]),
            )
        )
        fire_and_forget(
            post_notification(
                title="Marketplace Escrow Disputed",
                message=f"{actor_name} disputed '{thread['listingTitle']}' ({reason.strip()[:120]})",
                to_id=None,
                notification_type=EnumNotificationType.MARKETPLACE,
                data={
                    "type": "marketplace_dispute",
                    "orderId": str(order_oid),
                    "threadId": str(thread["_id"]),
                    "listingId": str(updated["listingId"]),
                },
            )
        )
    return order_data


async def auto_release_overdue_orders() -> int:
    """Releases escrow to seller when buyer does not respond or dispute within 10h."""
    now = utcnow()
    due_orders = (
        await MarketplaceOrder.get_pymongo_collection()
        .find(
            {
                "status": "DELIVERED_PENDING_CONFIRMATION",
                "autoReleasePaused": {"$ne": True},
                "autoReleaseAt": {"$lte": now},
            },
            {"_id": 1},
        )
        .limit(100)
        .to_list(length=100)
    )
    released_count = 0
    for row in due_orders:
        order_oid = row["_id"]
        try:
            async def _tx(session: Any, oid: ObjectId = order_oid) -> dict[str, Any] | None:
                order_doc = await MarketplaceOrder.get_pymongo_collection().find_one_and_update(
                    {
                        "_id": oid,
                        "status": "DELIVERED_PENDING_CONFIRMATION",
                        "autoReleasePaused": {"$ne": True},
                        "autoReleaseAt": {"$lte": now},
                    },
                    {
                        "$set": {
                            "status": "AUTO_RELEASED",
                            "resolvedAt": now,
                            "resolutionNote": "Auto-released after 10h buyer confirmation timeout",
                            "updatedAt": now,
                        }
                    },
                    return_document=ReturnDocument.AFTER,
                    session=session,
                )
                if not order_doc:
                    return None
                amount = int(order_doc["amountCoins"])
                await MarketplaceOrder.get_pymongo_collection().update_one(
                    {"_id": oid},
                    {"$set": {"sellerPayoutCoins": amount}},
                    session=session,
                )
                order_doc["sellerPayoutCoins"] = amount
                await apply_wallet_ledger_mutation(
                    auth_oid=order_doc["sellerAuthId"],
                    user_oid=order_doc["sellerUserId"],
                    ledger_type="MARKETPLACE_RELEASE",
                    currency="COIN",
                    amount=amount,
                    reference_id=str(oid),
                    idempotency_key=f"mkt_release:{oid}",
                    note=f"10h auto-release for escrow order {oid}",
                    check_ban=False,
                    require_unfrozen=False,
                    session=session,
                )
                await MarketplaceListing.get_pymongo_collection().update_one(
                    {"_id": order_doc["listingId"]},
                    {"$set": {"status": "SOLD", "updatedAt": now}},
                    session=session,
                )
                await MarketplaceThread.get_pymongo_collection().update_one(
                    {"_id": order_doc["threadId"]},
                    {"$set": {"status": "COMPLETED", "updatedAt": now}},
                    session=session,
                )
                return order_doc

            released_doc = await run_in_transaction(_tx)
            if released_doc:
                released_count += 1
                fire_and_forget(refresh_seller_trust_scores(released_doc["sellerAuthId"]))
                thread = await MarketplaceThread.get_pymongo_collection().find_one(
                    {"_id": released_doc["threadId"]}
                )
                if thread:
                    await append_system_message(
                        thread=thread,
                        sender_auth_oid=released_doc["sellerAuthId"],
                        sender_role="SYSTEM",
                        sender_name="Escrow Guard",
                        message_type="SYSTEM",
                        body=f"10-hour window elapsed with no dispute. {released_doc['amountCoins']} COIN auto-released to seller.",
                    )
                    await emit_order_update(thread, serialize(released_doc))
                    await notify_marketplace_users(
                        [str(released_doc["sellerAuthId"]), str(released_doc["buyerAuthId"])],
                        "Escrow Auto-Released",
                        f"{released_doc['amountCoins']} COIN auto-released to seller after 10h confirmation window.",
                        str(thread["_id"]),
                    )
        except Exception as exc:
            logger.error(f"Auto-release failed for order {order_oid}: {exc}")
    return released_count


async def send_escrow_deadline_reminders() -> int:
    """Notifies buyers ~2h before 10h auto-release triggers."""
    now = utcnow()
    warn_cutoff = now + timedelta(hours=2)
    order_col = MarketplaceOrder.get_pymongo_collection()
    candidates = (
        await order_col.find(
            {
                "status": "DELIVERED_PENDING_CONFIRMATION",
                "autoReleasePaused": {"$ne": True},
                "autoReleaseWarningSentAt": None,
                "autoReleaseAt": {"$gt": now, "$lte": warn_cutoff},
            },
            {"_id": 1},
        )
        .limit(100)
        .to_list(length=100)
    )
    sent = 0
    for row in candidates:
        claimed = await order_col.find_one_and_update(
            {
                "_id": row["_id"],
                "status": "DELIVERED_PENDING_CONFIRMATION",
                "autoReleasePaused": {"$ne": True},
                "autoReleaseWarningSentAt": None,
            },
            {"$set": {"autoReleaseWarningSentAt": now, "updatedAt": now}},
            return_document=ReturnDocument.AFTER,
        )
        if not claimed:
            continue
        thread = await MarketplaceThread.get_pymongo_collection().find_one(
            {"_id": claimed["threadId"]}, {"_id": 1, "listingTitle": 1}
        )
        title = (thread or {}).get("listingTitle") or "your trade"
        fire_and_forget(
            notify_marketplace_users(
                [str(claimed["buyerAuthId"])],
                "Confirm Delivery — Auto-Release Soon",
                f"Less than 2 hours left to confirm '{title}' or open a dispute before {int(claimed['amountCoins'])} COIN releases to the seller.",
                str(claimed["threadId"]),
            )
        )
        sent += 1
    return sent


async def admin_resolve_order(
    admin_user: AuthUserPayload, order_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    admin_auth_oid = _oid(admin_user["authId"], "admin authId")
    order_oid = _oid(order_id, "orderId")
    mode = payload["mode"]
    buyer_comp = int(payload.get("buyerCompensation") or 0)
    seller_comp = int(payload.get("sellerCompensation") or 0)
    raw_currency = str(payload.get("compensationCurrency") or "COIN").upper()
    comp_currency: Literal["COIN", "SPARKS"] = (
        "SPARKS" if raw_currency == "SPARKS" else "COIN"
    )
    note = str(payload["resolutionNote"]).strip()
    relist_listing = bool(payload.get("relistListing", False))
    now = utcnow()

    async def _tx(session: Any) -> dict[str, Any]:
        existing = await MarketplaceOrder.get_pymongo_collection().find_one(
            {"_id": order_oid}, session=session
        )
        if not existing:
            raise ApiError(status.NOT_FOUND, "Escrow order not found")
        if existing["status"] not in (
            "ESCROW_HELD",
            "DELIVERED_PENDING_CONFIRMATION",
            "DISPUTED",
        ):
            raise ApiError(status.CONFLICT, f"Order already resolved ({existing['status']})")

        amount = int(existing["amountCoins"])
        if mode == "FULL_SELLER":
            buyer_coins, seller_coins = 0, amount
            new_status = "COMPLETED"
        elif mode == "FULL_BUYER":
            buyer_coins, seller_coins = amount, 0
            new_status = "REFUNDED"
        else:
            pct = int(payload["buyerPercent"])
            buyer_coins = (amount * pct) // 100
            seller_coins = amount - buyer_coins
            new_status = "SPLIT_RESOLVED"

        order_doc = await MarketplaceOrder.get_pymongo_collection().find_one_and_update(
            {
                "_id": order_oid,
                "status": {"$in": ["ESCROW_HELD", "DELIVERED_PENDING_CONFIRMATION", "DISPUTED"]},
            },
            {
                "$set": {
                    "status": new_status,
                    "buyerPayoutCoins": buyer_coins,
                    "sellerPayoutCoins": seller_coins,
                    "buyerCompensationCoins": buyer_comp,
                    "sellerCompensationCoins": seller_comp,
                    "compensationCurrency": comp_currency,
                    "resolvedAt": now,
                    "resolvedByAuthId": admin_auth_oid,
                    "resolutionNote": note,
                    "updatedAt": now,
                }
            },
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        if not order_doc:
            raise ApiError(status.CONFLICT, "Order resolution race conflict")

        if buyer_coins > 0:
            await apply_wallet_ledger_mutation(
                auth_oid=order_doc["buyerAuthId"],
                user_oid=order_doc["buyerUserId"],
                ledger_type="MARKETPLACE_REFUND",
                currency="COIN",
                amount=buyer_coins,
                reference_id=str(order_oid),
                idempotency_key=f"mkt_refund:{order_oid}",
                note=f"Admin escrow resolution ({mode}): {note}",
                performed_by=admin_auth_oid,
                check_ban=False,
                require_unfrozen=False,
                session=session,
            )
        if seller_coins > 0:
            await apply_wallet_ledger_mutation(
                auth_oid=order_doc["sellerAuthId"],
                user_oid=order_doc["sellerUserId"],
                ledger_type="MARKETPLACE_RELEASE",
                currency="COIN",
                amount=seller_coins,
                reference_id=str(order_oid),
                idempotency_key=f"mkt_release:{order_oid}",
                note=f"Admin escrow resolution ({mode}): {note}",
                performed_by=admin_auth_oid,
                check_ban=False,
                require_unfrozen=False,
                session=session,
            )
        if buyer_comp > 0:
            await apply_wallet_ledger_mutation(
                auth_oid=order_doc["buyerAuthId"],
                user_oid=order_doc["buyerUserId"],
                ledger_type="MARKETPLACE_COMPENSATION",
                currency=comp_currency,
                amount=buyer_comp,
                reference_id=str(order_oid),
                idempotency_key=f"mkt_comp_buyer:{order_oid}",
                note=f"Admin buyer compensation: {note}",
                performed_by=admin_auth_oid,
                check_ban=False,
                require_unfrozen=False,
                session=session,
            )
        if seller_comp > 0:
            await apply_wallet_ledger_mutation(
                auth_oid=order_doc["sellerAuthId"],
                user_oid=order_doc["sellerUserId"],
                ledger_type="MARKETPLACE_COMPENSATION",
                currency=comp_currency,
                amount=seller_comp,
                reference_id=str(order_oid),
                idempotency_key=f"mkt_comp_seller:{order_oid}",
                note=f"Admin seller compensation: {note}",
                performed_by=admin_auth_oid,
                check_ban=False,
                require_unfrozen=False,
                session=session,
            )

        next_listing_status = (
            "SOLD"
            if seller_coins > 0 and not relist_listing
            else ("ACTIVE" if relist_listing else "ARCHIVED")
        )
        await MarketplaceListing.get_pymongo_collection().update_one(
            {"_id": order_doc["listingId"], "status": {"$ne": "SUSPENDED_BY_BAN"}},
            {"$set": {"status": next_listing_status, "activeOrderId": None, "updatedAt": now}},
            session=session,
        )
        await MarketplaceThread.get_pymongo_collection().update_one(
            {"_id": order_doc["threadId"]},
            {"$set": {"status": "COMPLETED", "updatedAt": now}},
            session=session,
        )
        await AuditLog.get_pymongo_collection().insert_one(
            {
                "action": EnumAuditAction.MARKETPLACE_ORDER_RESOLVED,
                "performedBy": admin_auth_oid,
                "performedByRole": admin_user.get("role", EnumUserRole.ADMIN),
                "targetAuthId": order_doc["sellerAuthId"],
                "targetUserId": order_doc["sellerUserId"],
                "targetEmail": "",
                "targetRole": EnumUserRole.USER,
                "reason": note,
                "metadata": {
                    "orderId": str(order_oid),
                    "mode": mode,
                    "buyerPayoutCoins": buyer_coins,
                    "sellerPayoutCoins": seller_coins,
                    "buyerCompensation": buyer_comp,
                    "sellerCompensation": seller_comp,
                    "compensationCurrency": comp_currency,
                },
                "isDeleted": False,
                "deletedAt": None,
                "createdAt": now,
                "updatedAt": now,
            },
            session=session,
        )
        return order_doc

    order_doc = await run_in_transaction(_tx)
    order_data = serialize(order_doc)
    fire_and_forget(refresh_seller_trust_scores(order_doc["sellerAuthId"]))

    listing_after = await MarketplaceListing.get_pymongo_collection().find_one(
        {"_id": order_doc["listingId"]}
    )
    if listing_after and listing_after.get("status") == "ACTIVE":
        fire_and_forget(index_listing_in_typesense(listing_after))

    thread = await MarketplaceThread.get_pymongo_collection().find_one(
        {"_id": order_doc["threadId"]}
    )
    if thread:
        summary = (
            f"Admin resolved escrow ({mode}): Buyer {order_doc['buyerPayoutCoins']} COIN, "
            f"Seller {order_doc['sellerPayoutCoins']} COIN. Note: {note}"
        )
        await append_system_message(
            thread=thread,
            sender_auth_oid=admin_auth_oid,
            sender_role="ADMIN",
            sender_name="Admin Resolution",
            message_type="ADMIN_ACTION",
            body=summary,
        )
        await emit_order_update(thread, order_data)
        await notify_marketplace_users(
            [str(order_doc["buyerAuthId"]), str(order_doc["sellerAuthId"])],
            "Admin Resolved Escrow",
            summary,
            str(thread["_id"]),
        )
    return order_data


async def freeze_active_orders_for_banned_user(target_auth_oid: ObjectId, reason: str) -> int:
    """Freezes pending escrow deals when a user is banned/suspended so auto-release cannot fire."""
    now = utcnow()
    col = MarketplaceOrder.get_pymongo_collection()
    rows = await col.find(
        {
            "$or": [{"buyerAuthId": target_auth_oid}, {"sellerAuthId": target_auth_oid}],
            "status": {"$in": ["ESCROW_HELD", "DELIVERED_PENDING_CONFIRMATION"]},
        }
    ).to_list(length=100)
    if not rows:
        return 0
    for row in rows:
        await col.update_one(
            {"_id": row["_id"], "status": {"$in": ["ESCROW_HELD", "DELIVERED_PENDING_CONFIRMATION"]}},
            {
                "$set": {
                    "status": "DISPUTED",
                    "autoReleasePaused": True,
                    "disputedAt": now,
                    "disputedByAuthId": target_auth_oid,
                    "disputeReason": f"Account restricted: {reason}",
                    "updatedAt": now,
                }
            },
        )
        thread = await MarketplaceThread.get_pymongo_collection().find_one(
            {"_id": row["threadId"]}
        )
        if thread:
            await escalate_thread_to_admin(
                thread, target_auth_oid, "System Guard", reason=f"User restricted: {reason}"
            )
    return len(rows)
