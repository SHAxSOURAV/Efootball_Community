"""Idempotent Batched Launch Notifications for Active Giveaways."""

import asyncio
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument

from src.app.module.auth.auth_model import Auth
from src.app.module.giveaway.giveaway_model import Giveaway
from src.connection.socket_server import sio
from src.util.base_document import utcnow
from src.util.enum import EnumNotificationType, EnumSocketEvent, EnumUserRole
from src.util.logger import error_logger, logger
from src.util.post_notification import post_notification_batch, resolve_profile_user_ids

LAUNCH_BATCH_SIZE = 500


def _active_player_filter() -> dict[str, Any]:
    return {
        "role": EnumUserRole.USER,
        "isDeleted": {"$ne": True},
        "isBlocked": {"$ne": True},
        "isActive": True,
        "status": "ACTIVE",
    }


def _build_launch_copy(giveaway: dict[str, Any]) -> tuple[str, str]:
    title_raw = str(giveaway.get("title") or "New Giveaway").strip()
    prize_raw = str(giveaway.get("prizeSummary") or "Exclusive Rewards").strip()
    mode = str(giveaway.get("currencyMode") or "sparks_and_coin")
    price_sparks = int(giveaway.get("entryPriceSparks") or 0)
    price_coins = int(giveaway.get("entryPriceCoins") or 0)
    if mode == "coin_only":
        entry_label = "Free entry" if price_coins <= 0 else f"{price_coins} COIN/entry"
    elif price_sparks <= 0:
        entry_label = "Free entry"
    elif price_coins > 0:
        entry_label = f"{price_sparks} Sparks or {price_coins} COIN/entry"
    else:
        entry_label = f"{price_sparks} Sparks/entry"
    title = f"New Giveaway: {title_raw}"
    message = f"Win {prize_raw}! {entry_label} — tap to enter now."
    return title[:120], message[:240]


async def _emit_giveaway_list_refresh(giveaway_id: str) -> None:
    try:
        await sio.emit(
            EnumSocketEvent.GIVEAWAY_UPDATED,
            {"giveawayId": giveaway_id, "action": "launched"},
            room="app_users",
        )
    except Exception as exc:
        logger.warning(f"Giveaway socket refresh emit failed: {exc}")


async def broadcast_giveaway_launch(giveaway_oid: ObjectId) -> int:
    """Atomically claims launchNotifSentAt and notifies all active users in batches."""
    now = utcnow()
    giveaway = await Giveaway.get_pymongo_collection().find_one_and_update(
        {
            "_id": giveaway_oid,
            "isDeleted": {"$ne": True},
            "status": "active",
            "launchNotifSentAt": None,
            "endAt": {"$gt": now},
        },
        {"$set": {"launchNotifSentAt": now, "updatedAt": now}},
        return_document=ReturnDocument.AFTER,
    )
    if not giveaway:
        return 0

    giveaway_id_str = str(giveaway_oid)
    await _emit_giveaway_list_refresh(giveaway_id_str)

    title, message = _build_launch_copy(giveaway)
    data = {
        "type": EnumNotificationType.GIVEAWAY,
        "action": "giveaway_live",
        "giveawayId": giveaway_id_str,
    }
    image = giveaway.get("gameplanScreenshot") or None

    total_sent = 0
    try:
        cursor = Auth.get_pymongo_collection().find(
            _active_player_filter(), {"_id": 1}
        )
        auth_batch: list[str] = []
        async for auth_doc in cursor:
            auth_batch.append(str(auth_doc["_id"]))
            if len(auth_batch) >= LAUNCH_BATCH_SIZE:
                total_sent += await _dispatch_batch(
                    auth_batch, title, message, data, image
                )
                auth_batch = []
                await asyncio.sleep(0.05)

        if auth_batch:
            total_sent += await _dispatch_batch(auth_batch, title, message, data, image)

        logger.info(
            f"Giveaway launch notification sent: giveawayId={giveaway_id_str} recipients={total_sent}"
        )
    except Exception as exc:
        error_logger.error(
            f"Giveaway launch notification failed for {giveaway_id_str}: {exc}"
        )

    return total_sent


async def _dispatch_batch(
    auth_ids: list[str],
    title: str,
    message: str,
    data: dict[str, Any],
    image: str | None,
) -> int:
    id_map = await resolve_profile_user_ids(auth_ids)
    recipient_user_ids = [id_map[aid] for aid in auth_ids if aid in id_map]
    if not recipient_user_ids:
        return 0
    return await post_notification_batch(
        recipient_user_ids=recipient_user_ids,
        title=title,
        message=message,
        notification_type=EnumNotificationType.GIVEAWAY,
        data=data,
        image=image,
    )


async def dispatch_pending_giveaway_launch_notifications() -> int:
    """Finds active giveaways missing launchNotifSentAt and broadcasts them once."""
    now = utcnow()
    rows = (
        await Giveaway.get_pymongo_collection()
        .find(
            {
                "isDeleted": {"$ne": True},
                "status": "active",
                "launchNotifSentAt": None,
                "endAt": {"$gt": now},
            },
            {"_id": 1},
        )
        .to_list(length=20)
    )
    sent_total = 0
    for row in rows:
        sent_total += await broadcast_giveaway_launch(row["_id"])
    return sent_total
