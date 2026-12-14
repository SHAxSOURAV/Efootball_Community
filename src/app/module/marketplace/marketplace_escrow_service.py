"""Marketplace Offers, ACID Coin Escrow Hold, Seller Delivery & Buyer Confirmation."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from pymongo import ReturnDocument

from src.app.module.marketplace.marketplace_chat_service import append_system_message
from src.app.module.marketplace.marketplace_model import (
    MarketplaceListing,
    MarketplaceOffer,
    MarketplaceOrder,
    MarketplaceThread,
)
from src.app.module.marketplace.marketplace_resolution_service import (
    _oid,
    emit_order_update,
    notify_marketplace_users,
)
from src.app.module.marketplace.marketplace_search_service import (
    remove_listing_from_typesense,
)
from src.app.module.marketplace.marketplace_service import (
    refresh_seller_trust_scores,
)
from src.app.module.user.user_model import User
from src.app.module.wallet.wallet_ledger_service import (
    apply_wallet_ledger_mutation,
    get_active_coin_ban_for_auth,
    run_in_transaction,
)
from src.connection.socket_server import sio
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.enum import EnumSocketEvent
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.serialize import serialize

AUTO_RELEASE_HOURS = 10


async def create_offer(
    user_data: AuthUserPayload, thread_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    seller_auth_oid = _oid(user_data["authId"], "authId")
    thread_oid = _oid(thread_id, "threadId")
    amount = int(payload["amountCoins"])
    note = str(payload.get("note") or "").strip() or None

    thread = await MarketplaceThread.get_pymongo_collection().find_one({"_id": thread_oid})
    if not thread:
        raise ApiError(status.NOT_FOUND, "Trade conversation not found")
    if thread["sellerAuthId"] != seller_auth_oid:
        raise ApiError(status.FORBIDDEN, "Only the seller can send a price offer")
    if thread.get("activeOrderId"):
        raise ApiError(status.CONFLICT, "An escrow order already exists for this chat")

    listing = await MarketplaceListing.get_pymongo_collection().find_one(
        {"_id": thread["listingId"], "isDeleted": {"$ne": True}}
    )
    if not listing or listing["status"] != "ACTIVE":
        raise ApiError(status.CONFLICT, "Listing is no longer active for offers")

    now = utcnow()
    await MarketplaceOffer.get_pymongo_collection().update_many(
        {"threadId": thread_oid, "status": "PENDING"},
        {"$set": {"status": "SUPERSEDED", "updatedAt": now}},
    )

    offer = MarketplaceOffer(
        threadId=thread_oid,
        listingId=thread["listingId"],
        sellerAuthId=seller_auth_oid,
        buyerAuthId=thread["buyerAuthId"],
        amountCoins=amount,
        note=note,
        version=1,
        status="PENDING",
    )
    await offer.insert()
    await MarketplaceThread.get_pymongo_collection().update_one(
        {"_id": thread_oid},
        {"$set": {"activeOfferId": offer.id, "updatedAt": now}},
    )

    offer_dict = serialize(offer.model_dump(by_alias=True))
    seller_doc = await User.get_pymongo_collection().find_one(
        {"authId": seller_auth_oid}, {"name": 1}
    )
    seller_name = (seller_doc or {}).get("name") or "Seller"

    await append_system_message(
        thread=thread,
        sender_auth_oid=seller_auth_oid,
        sender_role="SELLER",
        sender_name=seller_name,
        message_type="OFFER",
        body=f"Offer sent: {amount} COIN" + (f" ({note})" if note else ""),
        offer_id=offer.id,
        offer_snapshot=offer_dict,
    )
    await notify_marketplace_users(
        [str(thread["buyerAuthId"])],
        "New Marketplace Offer",
        f"{seller_name} sent an offer of {amount} COIN for '{thread['listingTitle']}'.",
        str(thread_oid),
    )
    return offer_dict


async def edit_offer(
    user_data: AuthUserPayload, offer_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    seller_auth_oid = _oid(user_data["authId"], "authId")
    offer_oid = _oid(offer_id, "offerId")
    amount = int(payload["amountCoins"])
    note = str(payload.get("note") or "").strip() or None
    now = utcnow()

    updated = await MarketplaceOffer.get_pymongo_collection().find_one_and_update(
        {"_id": offer_oid, "sellerAuthId": seller_auth_oid, "status": "PENDING"},
        {
            "$set": {"amountCoins": amount, "note": note, "updatedAt": now},
            "$inc": {"version": 1},
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise ApiError(
            status.CONFLICT,
            "Offer cannot be edited because it was already accepted, cancelled, or not found",
        )

    thread = await MarketplaceThread.get_pymongo_collection().find_one(
        {"_id": updated["threadId"]}
    )
    offer_dict = serialize(updated)
    if thread:
        seller_doc = await User.get_pymongo_collection().find_one(
            {"authId": seller_auth_oid}, {"name": 1}
        )
        seller_name = (seller_doc or {}).get("name") or "Seller"
        await append_system_message(
            thread=thread,
            sender_auth_oid=seller_auth_oid,
            sender_role="SELLER",
            sender_name=seller_name,
            message_type="OFFER",
            body=f"Offer updated to {amount} COIN (v{updated['version']})"
            + (f" ({note})" if note else ""),
            offer_id=offer_oid,
            offer_snapshot=offer_dict,
        )
        fire_and_forget(
            notify_marketplace_users(
                [str(thread["buyerAuthId"])],
                "Trade Offer Updated",
                f"{seller_name} updated the offer on '{thread['listingTitle']}' to {amount} COIN.",
                str(thread["_id"]),
            )
        )
    return offer_dict


async def accept_offer(
    user_data: AuthUserPayload, offer_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    buyer_auth_oid = _oid(user_data["authId"], "authId")
    buyer_user_oid = _oid(user_data["userId"], "userId")
    offer_oid = _oid(offer_id, "offerId")
    expected_version = int(payload["expectedVersion"])
    expected_amount = int(payload["expectedAmountCoins"])
    device_id = payload.get("deviceId")

    active_ban = await get_active_coin_ban_for_auth(buyer_auth_oid, device_id)
    if active_ban:
        raise ApiError(
            status.FORBIDDEN,
            f"Wallet restricted: {active_ban.get('reason', 'Policy violation')}",
        )

    offer_pre = await MarketplaceOffer.get_pymongo_collection().find_one(
        {"_id": offer_oid, "buyerAuthId": buyer_auth_oid}
    )
    if not offer_pre:
        raise ApiError(status.NOT_FOUND, "Offer not found")

    thread = await MarketplaceThread.get_pymongo_collection().find_one(
        {"_id": offer_pre["threadId"]}
    )
    if not thread:
        raise ApiError(status.NOT_FOUND, "Trade thread not found")

    seller_user = await User.get_pymongo_collection().find_one(
        {"authId": thread["sellerAuthId"]}, {"_id": 1}
    )
    seller_user_oid = (seller_user or {}).get("_id") or thread["sellerUserId"]
    now = utcnow()

    async def _tx(session: Any) -> dict[str, Any]:
        # Optimistic concurrency lock prevents TOCTOU if seller edited offer simultaneously
        accepted_offer = await MarketplaceOffer.get_pymongo_collection().find_one_and_update(
            {
                "_id": offer_oid,
                "buyerAuthId": buyer_auth_oid,
                "status": "PENDING",
                "version": expected_version,
                "amountCoins": expected_amount,
            },
            {"$set": {"status": "ACCEPTED", "acceptedAt": now, "updatedAt": now}},
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        if not accepted_offer:
            raise ApiError(
                status.CONFLICT,
                "Offer was modified or is no longer pending. Refresh to see the latest offer price.",
            )

        locked_listing = await MarketplaceListing.get_pymongo_collection().find_one_and_update(
            {
                "_id": thread["listingId"],
                "status": "ACTIVE",
                "isDeleted": {"$ne": True},
            },
            {"$set": {"status": "IN_ESCROW", "updatedAt": now}},
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        if not locked_listing:
            raise ApiError(
                status.CONFLICT,
                "This listing was just reserved or sold in another deal.",
            )

        ledger_doc, _ = await apply_wallet_ledger_mutation(
            auth_oid=buyer_auth_oid,
            user_oid=buyer_user_oid,
            ledger_type="MARKETPLACE_ESCROW_HOLD",
            currency="COIN",
            amount=-expected_amount,
            reference_id=str(offer_oid),
            idempotency_key=f"mkt_hold:{offer_oid}",
            note=f"Escrow hold for '{thread['listingTitle']}'",
            performed_by=buyer_auth_oid,
            device_id=device_id,
            session=session,
        )

        order_doc: dict[str, Any] = {
            "listingId": thread["listingId"],
            "threadId": thread["_id"],
            "offerId": offer_oid,
            "sellerAuthId": thread["sellerAuthId"],
            "sellerUserId": seller_user_oid,
            "buyerAuthId": buyer_auth_oid,
            "buyerUserId": buyer_user_oid,
            "amountCoins": expected_amount,
            "status": "ESCROW_HELD",
            "escrowLedgerId": str(ledger_doc["_id"]),
            "acceptedAt": now,
            "deliveredAt": None,
            "deliveryNote": None,
            "autoReleaseAt": None,
            "autoReleasePaused": False,
            "disputedAt": None,
            "disputedByAuthId": None,
            "disputeReason": None,
            "resolvedAt": None,
            "resolvedByAuthId": None,
            "resolutionNote": None,
            "buyerPayoutCoins": 0,
            "sellerPayoutCoins": 0,
            "buyerCompensationCoins": 0,
            "sellerCompensationCoins": 0,
            "compensationCurrency": "COIN",
            "isDeleted": False,
            "deletedAt": None,
            "createdAt": now,
            "updatedAt": now,
        }
        ins = await MarketplaceOrder.get_pymongo_collection().insert_one(
            order_doc, session=session
        )
        order_doc["_id"] = ins.inserted_id

        await MarketplaceListing.get_pymongo_collection().update_one(
            {"_id": thread["listingId"]},
            {"$set": {"activeOrderId": ins.inserted_id, "updatedAt": now}},
            session=session,
        )
        await MarketplaceThread.get_pymongo_collection().update_one(
            {"_id": thread["_id"]},
            {
                "$set": {
                    "activeOrderId": ins.inserted_id,
                    "activeOfferId": offer_oid,
                    "updatedAt": now,
                }
            },
            session=session,
        )
        await MarketplaceOffer.get_pymongo_collection().update_many(
            {
                "listingId": thread["listingId"],
                "_id": {"$ne": offer_oid},
                "status": "PENDING",
            },
            {"$set": {"status": "SUPERSEDED", "updatedAt": now}},
            session=session,
        )
        return order_doc

    order_doc = await run_in_transaction(_tx)
    order_data = serialize(order_doc)
    fire_and_forget(remove_listing_from_typesense(str(thread["listingId"])))
    try:
        await sio.emit(
            EnumSocketEvent.MARKETPLACE_LISTING_UNAVAILABLE,
            {"listingId": str(thread["listingId"]), "status": "IN_ESCROW"},
            room="app_users",
        )
    except Exception:
        pass

    await append_system_message(
        thread=thread,
        sender_auth_oid=buyer_auth_oid,
        sender_role="SYSTEM",
        sender_name="Escrow Guard",
        message_type="SYSTEM",
        body=f"Offer accepted. {expected_amount} COIN held in escrow. Seller may now deliver the account.",
    )
    await emit_order_update(thread, order_data)
    await notify_marketplace_users(
        [str(thread["sellerAuthId"])],
        "Offer Accepted — Escrow Funded",
        f"{expected_amount} COIN is held in escrow for '{thread['listingTitle']}'. Deliver the ID to start the 10h confirmation window.",
        str(thread["_id"]),
    )
    competing_threads = (
        await MarketplaceThread.get_pymongo_collection()
        .find(
            {
                "listingId": thread["listingId"],
                "_id": {"$ne": thread["_id"]},
                "isDeleted": {"$ne": True},
            },
            {"_id": 1, "buyerAuthId": 1},
        )
        .limit(100)
        .to_list(length=100)
    )
    for comp in competing_threads:
        comp_buyer = str(comp.get("buyerAuthId") or "")
        if comp_buyer and comp_buyer != str(buyer_auth_oid):
            fire_and_forget(
                notify_marketplace_users(
                    [comp_buyer],
                    "Listing Reserved in Another Deal",
                    f"'{thread['listingTitle']}' is now in escrow with another buyer.",
                    str(comp["_id"]),
                )
            )
    return order_data


async def mark_order_delivered(
    user_data: AuthUserPayload, order_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    seller_auth_oid = _oid(user_data["authId"], "authId")
    order_oid = _oid(order_id, "orderId")
    note = str(payload.get("deliveryNote") or "").strip() or None
    now = utcnow()
    auto_release_at = now + timedelta(hours=AUTO_RELEASE_HOURS)

    updated = await MarketplaceOrder.get_pymongo_collection().find_one_and_update(
        {"_id": order_oid, "sellerAuthId": seller_auth_oid, "status": "ESCROW_HELD"},
        {
            "$set": {
                "status": "DELIVERED_PENDING_CONFIRMATION",
                "deliveredAt": now,
                "deliveryNote": note,
                "autoReleaseAt": auto_release_at,
                "autoReleasePaused": False,
                "updatedAt": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise ApiError(status.CONFLICT, "Order cannot be marked delivered in current state")

    thread = await MarketplaceThread.get_pymongo_collection().find_one(
        {"_id": updated["threadId"]}
    )
    order_data = serialize(updated)
    if thread:
        await append_system_message(
            thread=thread,
            sender_auth_oid=seller_auth_oid,
            sender_role="SELLER",
            sender_name="Seller Delivery",
            message_type="DELIVERY",
            body=(
                f"Seller marked account as delivered. Buyer has {AUTO_RELEASE_HOURS}h to confirm OK "
                "or report an issue before coins auto-release."
                + (f" Note: {note}" if note else "")
            ),
        )
        await emit_order_update(thread, order_data)
        await notify_marketplace_users(
            [str(updated["buyerAuthId"])],
            "Account Delivered — Confirm within 10h",
            f"Verify '{thread['listingTitle']}' and confirm release or report an issue within 10 hours.",
            str(thread["_id"]),
        )
    return order_data


async def confirm_order_delivery(
    user_data: AuthUserPayload, order_id: str
) -> dict[str, Any]:
    buyer_auth_oid = _oid(user_data["authId"], "authId")
    order_oid = _oid(order_id, "orderId")
    now = utcnow()

    async def _tx(session: Any) -> dict[str, Any]:
        order_doc = await MarketplaceOrder.get_pymongo_collection().find_one_and_update(
            {
                "_id": order_oid,
                "buyerAuthId": buyer_auth_oid,
                "status": {"$in": ["ESCROW_HELD", "DELIVERED_PENDING_CONFIRMATION"]},
            },
            {
                "$set": {
                    "status": "COMPLETED",
                    "resolvedAt": now,
                    "resolvedByAuthId": buyer_auth_oid,
                    "resolutionNote": "Confirmed by buyer",
                    "updatedAt": now,
                }
            },
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        if not order_doc:
            raise ApiError(status.CONFLICT, "Order cannot be confirmed in current state")

        amount = int(order_doc["amountCoins"])
        await MarketplaceOrder.get_pymongo_collection().update_one(
            {"_id": order_oid},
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
            reference_id=str(order_oid),
            idempotency_key=f"mkt_release:{order_oid}",
            note=f"Escrow released by buyer confirmation (Order {order_oid})",
            performed_by=buyer_auth_oid,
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

    order_doc = await run_in_transaction(_tx)
    order_data = serialize(order_doc)
    fire_and_forget(refresh_seller_trust_scores(order_doc["sellerAuthId"]))
    thread = await MarketplaceThread.get_pymongo_collection().find_one(
        {"_id": order_doc["threadId"]}
    )
    if thread:
        await append_system_message(
            thread=thread,
            sender_auth_oid=buyer_auth_oid,
            sender_role="SYSTEM",
            sender_name="Escrow Guard",
            message_type="SYSTEM",
            body=f"Buyer confirmed delivery. {order_doc['amountCoins']} COIN released to seller. Mutual review is now unlocked.",
        )
        await emit_order_update(thread, order_data)
        await notify_marketplace_users(
            [str(order_doc["sellerAuthId"])],
            "Escrow Released",
            f"Buyer confirmed '{thread['listingTitle']}'. {order_doc['amountCoins']} COIN credited to your wallet.",
            str(thread["_id"]),
        )
    return order_data
