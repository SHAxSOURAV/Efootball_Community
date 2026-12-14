"""Home Promotional Sparks Engine with Anti-Farming, Pair Collusion Defense & Clawback."""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.errors import DuplicateKeyError

from src.app.module.admin.audit_log_model import AuditLog
from src.app.module.auth.auth_model import Auth
from src.app.module.referral.promo_sparks_model import (
    PromoEventType,
    PromoRewardEvent,
    PromoSparksConfig,
)
from src.app.module.user.user_model import User
from src.app.module.wallet.wallet_ledger_service import (
    apply_wallet_ledger_mutation,
    run_in_transaction,
)
from src.connection.connect_redis import get_redis_client
from src.error.api_error import ApiError
from src.util.base_document import utcnow
from src.util.cache_helpers import cached_get_or_set, distributed_lock
from src.util.enum import EnumAuditAction, EnumNotificationType, EnumUserRole
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.logger import logger
from src.util.post_notification import post_notification
from src.util.serialize import serialize

_PROMO_CACHE_KEY = "promo_sparks:config"


def _oid(value: Any, label: str = "ID") -> ObjectId:
    try:
        return ObjectId(str(value))
    except Exception as exc:
        raise ApiError(status.BAD_REQUEST, f"Invalid {label} format") from exc


def _today_str(tz_name: str, now_utc: datetime | None = None) -> str:
    try:
        tz = ZoneInfo(tz_name or "Asia/Dhaka")
    except Exception:
        tz = ZoneInfo("Asia/Dhaka")
    return (now_utc or utcnow()).astimezone(tz).date().isoformat()


def _meaningful_char_count(text: str) -> int:
    return sum(1 for ch in text if ch.isalnum())


async def invalidate_promo_config_cache() -> None:
    client = get_redis_client()
    if client is None:
        return
    try:
        await client.unlink(f"cache:{_PROMO_CACHE_KEY}")
    except Exception as exc:
        logger.warning(f"Failed to unlink promo config cache: {exc}")


async def _fetch_or_seed_promo_config() -> dict[str, Any]:
    now = utcnow()
    doc = await PromoSparksConfig.get_pymongo_collection().find_one_and_update(
        {"key": "default"},
        {
            "$setOnInsert": {
                "key": "default",
                "isEnabled": True,
                "timezone": "Asia/Dhaka",
                "postCreateRewardSparks": 2,
                "maxPostRewardsPerDay": 2,
                "commentAuthorRewardSparks": 1,
                "commentPostOwnerRewardSparks": 1,
                "maxCommentRewardsPerDay": 3,
                "likePostOwnerRewardSparks": 1,
                "maxLikeRewardsPerDay": 5,
                "dailyCapSparks": 10,
                "maxRewardsPerPostLifetime": 10,
                "minPostChars": 25,
                "minCommentChars": 8,
                "commentCooldownSeconds": 30,
                "maxPairInteractionsDaily": 1,
                "blockSameDeviceOrIp": True,
                "clawbackWindowHours": 24,
                "updatedBy": None,
                "isDeleted": False,
                "deletedAt": None,
                "createdAt": now,
                "updatedAt": now,
            }
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return serialize(doc or {})


async def get_promo_config() -> dict[str, Any]:
    cfg = await cached_get_or_set(
        cache_key=_PROMO_CACHE_KEY,
        fetch_func=_fetch_or_seed_promo_config,
        base_ttl_seconds=60,
        cache_null=False,
    )
    return cfg or await _fetch_or_seed_promo_config()


async def _get_user_today_usage(
    auth_oid: ObjectId, date_str: str, session: AsyncClientSession | None = None
) -> dict[str, int]:
    col = PromoRewardEvent.get_pymongo_collection()
    as_actor_rows, as_author_rows = await asyncio.gather(
        col.find(
            {"actorAuthId": auth_oid, "dateStr": date_str, "status": "credited"},
            {"eventType": 1, "actorRewardSparks": 1},
            session=session,
        ).to_list(length=100),
        col.find(
            {
                "targetAuthorAuthId": auth_oid,
                "dateStr": date_str,
                "status": "credited",
                "eventType": {"$in": ["POST_LIKE", "POST_COMMENT"]},
            },
            {"eventType": 1, "authorRewardSparks": 1},
            session=session,
        ).to_list(length=100),
    )

    post_count = 0
    comment_count = 0
    total_sparks = 0
    for r in as_actor_rows:
        et = r.get("eventType")
        if et == "POST_CREATE":
            post_count += 1
        elif et == "POST_COMMENT":
            comment_count += 1
        total_sparks += int(r.get("actorRewardSparks") or 0)

    like_received_count = 0
    for r in as_author_rows:
        if r.get("eventType") == "POST_LIKE":
            like_received_count += 1
        total_sparks += int(r.get("authorRewardSparks") or 0)

    return {
        "totalSparks": total_sparks,
        "postCount": post_count,
        "commentCount": comment_count,
        "likeReceivedCount": like_received_count,
    }


async def _shares_device_or_ip(
    actor_oid: ObjectId,
    author_oid: ObjectId,
    ip_address: str,
) -> bool:
    auth_col = Auth.get_pymongo_collection()
    actor_doc, author_doc = await asyncio.gather(
        auth_col.find_one(
            {"_id": actor_oid},
            {"signupDeviceId": 1, "signupIp": 1, "isBlocked": 1, "isDeleted": 1},
        ),
        auth_col.find_one(
            {"_id": author_oid},
            {"signupDeviceId": 1, "signupIp": 1, "isBlocked": 1, "isDeleted": 1},
        ),
    )
    if not actor_doc or not author_doc:
        return True
    if actor_doc.get("isBlocked") or actor_doc.get("isDeleted"):
        return True
    if author_doc.get("isBlocked") or author_doc.get("isDeleted"):
        return True

    actor_dev = str(actor_doc.get("signupDeviceId") or "").strip()
    author_dev = str(author_doc.get("signupDeviceId") or "").strip()
    if actor_dev and author_dev and actor_dev == author_dev:
        return True

    actor_ip = str(actor_doc.get("signupIp") or "").strip()
    author_ip = str(author_doc.get("signupIp") or "").strip()
    if actor_ip and author_ip and actor_ip != "unknown" and actor_ip == author_ip:
        return True
    if ip_address and ip_address != "unknown" and author_ip and ip_address == author_ip:
        return True
    return False


async def _acquire_comment_guards(
    actor_oid: ObjectId, text: str, cooldown_seconds: int
) -> bool:
    client = get_redis_client()
    if client is None:
        return True
    cd_key = f"promo:comment_cd:{actor_oid}"
    dup_key = f"promo:last_comment:{actor_oid}"
    digest = hashlib.sha256(text.strip().lower().encode("utf-8")).hexdigest()[:24]
    try:
        prev_digest = await client.get(dup_key)
        if prev_digest == digest:
            return False
        if cooldown_seconds > 0:
            acquired = await client.set(cd_key, "1", nx=True, ex=cooldown_seconds)
            if not acquired:
                return False
        await client.set(dup_key, digest, ex=600)
    except Exception:
        return True
    return True


def _ledger_type_for_event(event_type: PromoEventType) -> str:
    if event_type == "POST_CREATE":
        return "PROMO_POST_REWARD"
    if event_type == "POST_LIKE":
        return "PROMO_LIKE_REWARD"
    return "PROMO_COMMENT_REWARD"


async def _credit_promo_event(
    *,
    event_type: PromoEventType,
    dedup_key: str,
    actor_auth_id: str,
    target_author_auth_id: str,
    post_id: str,
    comment_id: str | None = None,
    ip_address: str = "unknown",
    cfg: dict[str, Any],
) -> int:
    """Validates caps/anti-fraud and credits Sparks inside an atomic transaction.

    Returns the Sparks credited to the acting user (`actorRewardSparks`).
    """
    actor_oid = _oid(actor_auth_id, "actor authId")
    author_oid = _oid(target_author_auth_id, "author authId")
    post_oid = _oid(post_id, "postId")
    comment_oid = _oid(comment_id, "commentId") if comment_id else None
    today_str = _today_str(str(cfg.get("timezone") or "Asia/Dhaka"))

    if event_type in ("POST_LIKE", "POST_COMMENT") and actor_oid == author_oid:
        return 0

    if event_type in ("POST_LIKE", "POST_COMMENT") and cfg.get("blockSameDeviceOrIp", True):
        if await _shares_device_or_ip(actor_oid, author_oid, ip_address):
            return 0

    lock_key = f"promo_award:{min(str(actor_oid), str(author_oid))}:{today_str}"
    async with distributed_lock(lock_key, timeout_seconds=5, acquire_timeout=2.0) as locked:
        if not locked:
            return 0

        event_col = PromoRewardEvent.get_pymongo_collection()
        if await event_col.find_one({"dedupKey": dedup_key}, {"_id": 1}):
            return 0

        if event_type in ("POST_LIKE", "POST_COMMENT"):
            pair_cap = max(1, int(cfg.get("maxPairInteractionsDaily") or 1))
            pair_cnt = await event_col.count_documents(
                {
                    "actorAuthId": actor_oid,
                    "targetAuthorAuthId": author_oid,
                    "dateStr": today_str,
                    "status": "credited",
                    "eventType": {"$in": ["POST_LIKE", "POST_COMMENT"]},
                }
            )
            if pair_cnt >= pair_cap:
                return 0

        daily_cap = max(0, int(cfg.get("dailyCapSparks") or 0))
        if daily_cap <= 0:
            return 0

        actor_usage = await _get_user_today_usage(actor_oid, today_str)
        author_usage = (
            actor_usage
            if actor_oid == author_oid
            else await _get_user_today_usage(author_oid, today_str)
        )

        actor_amt = 0
        author_amt = 0

        if event_type == "POST_CREATE":
            if actor_usage["postCount"] < int(cfg.get("maxPostRewardsPerDay") or 0):
                raw_amt = int(cfg.get("postCreateRewardSparks") or 0)
                actor_amt = min(raw_amt, max(0, daily_cap - actor_usage["totalSparks"]))
        elif event_type == "POST_COMMENT":
            if actor_usage["commentCount"] < int(cfg.get("maxCommentRewardsPerDay") or 0):
                raw_actor = int(cfg.get("commentAuthorRewardSparks") or 0)
                actor_amt = min(raw_actor, max(0, daily_cap - actor_usage["totalSparks"]))
            raw_author = int(cfg.get("commentPostOwnerRewardSparks") or 0)
            author_amt = min(raw_author, max(0, daily_cap - author_usage["totalSparks"]))
        elif event_type == "POST_LIKE":
            if author_usage["likeReceivedCount"] < int(cfg.get("maxLikeRewardsPerDay") or 0):
                raw_author = int(cfg.get("likePostOwnerRewardSparks") or 0)
                author_amt = min(raw_author, max(0, daily_cap - author_usage["totalSparks"]))

        if event_type in ("POST_LIKE", "POST_COMMENT") and author_amt > 0:
            post_cap = max(0, int(cfg.get("maxRewardsPerPostLifetime") or 0))
            if post_cap > 0:
                post_events = await event_col.find(
                    {
                        "postId": post_oid,
                        "status": "credited",
                        "eventType": {"$in": ["POST_LIKE", "POST_COMMENT"]},
                    },
                    {"authorRewardSparks": 1},
                ).to_list(length=100)
                post_earned = sum(int(e.get("authorRewardSparks") or 0) for e in post_events)
                author_amt = min(author_amt, max(0, post_cap - post_earned))

        if actor_amt <= 0 and author_amt <= 0:
            return 0

        user_col = User.get_pymongo_collection()
        actor_user, author_user = await asyncio.gather(
            user_col.find_one({"authId": actor_oid}, {"_id": 1}),
            user_col.find_one({"authId": author_oid}, {"_id": 1}),
        )
        if actor_amt > 0 and not actor_user:
            actor_amt = 0
        if author_amt > 0 and not author_user:
            author_amt = 0
        if actor_amt <= 0 and author_amt <= 0:
            return 0

        ledger_type = _ledger_type_for_event(event_type)

        async def _tx(session: AsyncClientSession | None) -> int:
            now = utcnow()
            actor_ledger_id: str | None = None
            author_ledger_id: str | None = None
            credited_actor = 0
            credited_author = 0

            if actor_amt > 0 and actor_user:
                try:
                    led, _ = await apply_wallet_ledger_mutation(
                        auth_oid=actor_oid,
                        user_oid=actor_user["_id"],
                        ledger_type=ledger_type,  # type: ignore[arg-type]
                        currency="SPARKS",
                        amount=actor_amt,
                        reference_id=str(post_oid),
                        idempotency_key=f"promo:{dedup_key}:actor",
                        note=f"Home promo Sparks ({event_type.lower()})",
                        check_ban=True,
                        require_unfrozen=True,
                        session=session,
                    )
                    actor_ledger_id = str(led["_id"])
                    credited_actor = actor_amt
                except ApiError:
                    credited_actor = 0

            if author_amt > 0 and author_user:
                try:
                    led, _ = await apply_wallet_ledger_mutation(
                        auth_oid=author_oid,
                        user_oid=author_user["_id"],
                        ledger_type=ledger_type,  # type: ignore[arg-type]
                        currency="SPARKS",
                        amount=author_amt,
                        reference_id=str(post_oid),
                        idempotency_key=f"promo:{dedup_key}:author",
                        note=f"Home engagement Sparks ({event_type.lower()})",
                        check_ban=True,
                        require_unfrozen=True,
                        session=session,
                    )
                    author_ledger_id = str(led["_id"])
                    credited_author = author_amt
                except ApiError:
                    credited_author = 0

            if credited_actor <= 0 and credited_author <= 0:
                return 0

            await event_col.insert_one(
                {
                    "eventType": event_type,
                    "dateStr": today_str,
                    "dedupKey": dedup_key,
                    "actorAuthId": actor_oid,
                    "targetAuthorAuthId": author_oid,
                    "postId": post_oid,
                    "commentId": comment_oid,
                    "actorUserId": actor_user["_id"] if actor_user else None,
                    "authorUserId": author_user["_id"] if author_user else None,
                    "actorRewardSparks": credited_actor,
                    "authorRewardSparks": credited_author,
                    "actorLedgerId": actor_ledger_id,
                    "authorLedgerId": author_ledger_id,
                    "status": "credited",
                    "clawedBackAt": None,
                    "clawbackReason": None,
                    "deviceId": None,
                    "ipAddress": ip_address or "unknown",
                    "isDeleted": False,
                    "deletedAt": None,
                    "createdAt": now,
                    "updatedAt": now,
                },
                session=session,
            )
            return credited_actor

        try:
            return await run_in_transaction(_tx)
        except DuplicateKeyError:
            return 0
        except Exception as exc:
            logger.warning(f"Promo reward skipped ({dedup_key}): {exc}")
            return 0


async def award_post_create_sparks(
    *,
    author_auth_id: str,
    post_id: str,
    headline: str | None,
    body: str,
    photos: list[str],
    ip_address: str = "unknown",
) -> int:
    cfg = await get_promo_config()
    if not cfg.get("isEnabled", False):
        return 0
    combined = f"{headline or ''} {body}".strip()
    min_chars = max(0, int(cfg.get("minPostChars") or 25))
    if not photos and _meaningful_char_count(combined) < min_chars:
        return 0
    return await _credit_promo_event(
        event_type="POST_CREATE",
        dedup_key=f"post:{post_id}",
        actor_auth_id=author_auth_id,
        target_author_auth_id=author_auth_id,
        post_id=post_id,
        ip_address=ip_address,
        cfg=cfg,
    )


async def award_post_like_sparks(
    *,
    liker_auth_id: str,
    post_author_auth_id: str,
    post_id: str,
    ip_address: str = "unknown",
) -> int:
    cfg = await get_promo_config()
    if not cfg.get("isEnabled", False):
        return 0
    return await _credit_promo_event(
        event_type="POST_LIKE",
        dedup_key=f"like:{post_id}:{liker_auth_id}",
        actor_auth_id=liker_auth_id,
        target_author_auth_id=post_author_auth_id,
        post_id=post_id,
        ip_address=ip_address,
        cfg=cfg,
    )


async def award_post_comment_sparks(
    *,
    commenter_auth_id: str,
    post_author_auth_id: str,
    post_id: str,
    comment_id: str,
    text: str,
    ip_address: str = "unknown",
) -> int:
    cfg = await get_promo_config()
    if not cfg.get("isEnabled", False):
        return 0
    cleaned = text.strip()
    min_chars = max(1, int(cfg.get("minCommentChars") or 8))
    if len(cleaned) < min_chars or _meaningful_char_count(cleaned) < max(4, min_chars // 2):
        return 0
    if commenter_auth_id == post_author_auth_id:
        return 0
    cooldown = max(0, int(cfg.get("commentCooldownSeconds") or 30))
    if not await _acquire_comment_guards(_oid(commenter_auth_id), cleaned, cooldown):
        return 0
    return await _credit_promo_event(
        event_type="POST_COMMENT",
        dedup_key=f"comment:{post_id}:{commenter_auth_id}",
        actor_auth_id=commenter_auth_id,
        target_author_auth_id=post_author_auth_id,
        post_id=post_id,
        comment_id=comment_id,
        ip_address=ip_address,
        cfg=cfg,
    )


async def _clawback_events(events: list[dict[str, Any]], reason: str) -> int:
    if not events:
        return 0
    event_col = PromoRewardEvent.get_pymongo_collection()
    user_col = User.get_pymongo_collection()
    clawed_total = 0

    for ev in events:
        ev_oid = ev["_id"]

        pending_notices: list[dict[str, Any]] = []

        async def _tx(
            session: AsyncClientSession | None,
            event: dict[str, Any] = ev,
            notices: list[dict[str, Any]] = pending_notices,
        ) -> int:
            now = utcnow()
            locked = await event_col.find_one_and_update(
                {"_id": event["_id"], "status": "credited"},
                {
                    "$set": {
                        "status": "clawed_back",
                        "clawedBackAt": now,
                        "clawbackReason": reason,
                        "updatedAt": now,
                    }
                },
                return_document=ReturnDocument.AFTER,
                session=session,
            )
            if not locked:
                return 0

            reclaimed = 0
            actor_amt = int(event.get("actorRewardSparks") or 0)
            author_amt = int(event.get("authorRewardSparks") or 0)
            actor_uid = event.get("actorUserId")
            author_uid = event.get("authorUserId")

            if actor_amt > 0:
                if not actor_uid:
                    u = await user_col.find_one({"authId": event["actorAuthId"]}, {"_id": 1}, session=session)
                    actor_uid = u["_id"] if u else None
                if actor_uid:
                    actor_ledger, actor_created = await apply_wallet_ledger_mutation(
                        auth_oid=event["actorAuthId"],
                        user_oid=actor_uid,
                        ledger_type="PROMO_REWARD_CLAWBACK",
                        currency="SPARKS",
                        amount=-actor_amt,
                        reference_id=str(event["postId"]),
                        idempotency_key=f"promo_clawback:{event['_id']}:actor",
                        note=reason,
                        check_ban=False,
                        require_unfrozen=False,
                        allow_negative=True,
                        freeze_on_shortfall=True,
                        session=session,
                    )
                    reclaimed += actor_amt
                    if actor_created:
                        notices.append(
                            {
                                "userId": str(actor_uid),
                                "amount": actor_amt,
                                "frozen": int(actor_ledger["balanceAfter"]) < 0,
                                "postId": str(event["postId"]),
                            }
                        )

            if author_amt > 0:
                if not author_uid:
                    u = await user_col.find_one({"authId": event["targetAuthorAuthId"]}, {"_id": 1}, session=session)
                    author_uid = u["_id"] if u else None
                if author_uid:
                    author_ledger, author_created = await apply_wallet_ledger_mutation(
                        auth_oid=event["targetAuthorAuthId"],
                        user_oid=author_uid,
                        ledger_type="PROMO_REWARD_CLAWBACK",
                        currency="SPARKS",
                        amount=-author_amt,
                        reference_id=str(event["postId"]),
                        idempotency_key=f"promo_clawback:{event['_id']}:author",
                        note=reason,
                        check_ban=False,
                        require_unfrozen=False,
                        allow_negative=True,
                        freeze_on_shortfall=True,
                        session=session,
                    )
                    reclaimed += author_amt
                    if author_created:
                        notices.append(
                            {
                                "userId": str(author_uid),
                                "amount": author_amt,
                                "frozen": int(author_ledger["balanceAfter"]) < 0,
                                "postId": str(event["postId"]),
                            }
                        )

            return reclaimed

        try:
            clawed_total += await run_in_transaction(_tx)
            for n in pending_notices:
                frozen = bool(n["frozen"])
                msg = (
                    f"{n['amount']} promo Sparks were reclaimed ({reason}), causing a negative balance. Your wallet is temporarily frozen."
                    if frozen
                    else f"{n['amount']} promotional Sparks were reclaimed. Reason: {reason}."
                )
                fire_and_forget(
                    post_notification(
                        title="Wallet Frozen — Promo Clawback" if frozen else "Promo Sparks Reclaimed",
                        message=msg,
                        to_id=n["userId"],
                        notification_type=(
                            EnumNotificationType.SECURITY if frozen else EnumNotificationType.REWARD
                        ),
                        data={
                            "type": "wallet" if frozen else "referral_reward",
                            "action": "promo_clawback",
                            "postId": n["postId"],
                            "walletFrozen": str(frozen).lower(),
                        },
                    )
                )
        except Exception as exc:
            logger.warning(f"Failed promo clawback for event {ev_oid}: {exc}")

    return clawed_total


async def clawback_promo_rewards_for_post(
    post_id: str, *, by_admin: bool = False, reason: str = "Post removed"
) -> int:
    cfg = await get_promo_config()
    window_hours = max(0, int(cfg.get("clawbackWindowHours") or 24))
    post_oid = _oid(post_id, "postId")
    query: dict[str, Any] = {"postId": post_oid, "status": "credited"}
    if not by_admin and window_hours > 0:
        query["createdAt"] = {"$gte": utcnow() - timedelta(hours=window_hours)}
    elif not by_admin and window_hours <= 0:
        return 0
    events = await PromoRewardEvent.get_pymongo_collection().find(query).to_list(length=200)
    return await _clawback_events(events, reason)


async def clawback_promo_rewards_for_comment(
    comment_id: str, *, by_admin: bool = False, reason: str = "Comment removed"
) -> int:
    cfg = await get_promo_config()
    window_hours = max(0, int(cfg.get("clawbackWindowHours") or 24))
    comment_oid = _oid(comment_id, "commentId")
    query: dict[str, Any] = {"commentId": comment_oid, "status": "credited"}
    if not by_admin and window_hours > 0:
        query["createdAt"] = {"$gte": utcnow() - timedelta(hours=window_hours)}
    elif not by_admin and window_hours <= 0:
        return 0
    events = await PromoRewardEvent.get_pymongo_collection().find(query).to_list(length=20)
    return await _clawback_events(events, reason)


async def get_user_promo_status(auth_id: str) -> dict[str, Any]:
    cfg = await get_promo_config()
    today_str = _today_str(str(cfg.get("timezone") or "Asia/Dhaka"))
    usage = await _get_user_today_usage(_oid(auth_id, "authId"), today_str)
    daily_cap = max(0, int(cfg.get("dailyCapSparks") or 10))
    return {
        "isEnabled": bool(cfg.get("isEnabled", True)),
        "dailyCapSparks": daily_cap,
        "earnedTodaySparks": usage["totalSparks"],
        "remainingTodaySparks": max(0, daily_cap - usage["totalSparks"]),
        "rewards": {
            "postCreate": int(cfg.get("postCreateRewardSparks") or 0),
            "commentGive": int(cfg.get("commentAuthorRewardSparks") or 0),
            "commentReceive": int(cfg.get("commentPostOwnerRewardSparks") or 0),
            "likeReceive": int(cfg.get("likePostOwnerRewardSparks") or 0),
        },
        "limits": {
            "maxPostsDaily": int(cfg.get("maxPostRewardsPerDay") or 0),
            "maxCommentsDaily": int(cfg.get("maxCommentRewardsPerDay") or 0),
            "maxLikesDaily": int(cfg.get("maxLikeRewardsPerDay") or 0),
            "minPostChars": int(cfg.get("minPostChars") or 25),
            "minCommentChars": int(cfg.get("minCommentChars") or 8),
        },
    }


async def admin_get_promo_config_with_stats() -> dict[str, Any]:
    cfg = await _fetch_or_seed_promo_config()
    today_str = _today_str(str(cfg.get("timezone") or "Asia/Dhaka"))
    col = PromoRewardEvent.get_pymongo_collection()
    agg_cursor = await col.aggregate(
        [
            {"$match": {"dateStr": today_str}},
            {
                "$group": {
                    "_id": "$status",
                    "events": {"$sum": 1},
                    "sparks": {
                        "$sum": {
                            "$add": [
                                {"$ifNull": ["$actorRewardSparks", 0]},
                                {"$ifNull": ["$authorRewardSparks", 0]},
                            ]
                        }
                    },
                }
            },
        ]
    )
    rows = await agg_cursor.to_list(length=10)
    by_status = {str(r["_id"]): r for r in rows}
    credited = by_status.get("credited", {})
    clawed = by_status.get("clawed_back", {})
    return {
        "config": cfg,
        "stats": {
            "dateStr": today_str,
            "creditedEventsToday": int(credited.get("events") or 0),
            "creditedSparksToday": int(credited.get("sparks") or 0),
            "clawedBackToday": int(clawed.get("events") or 0),
        },
    }


async def admin_update_promo_config(
    admin: Mapping[str, Any], payload: Mapping[str, Any]
) -> dict[str, Any]:
    await _fetch_or_seed_promo_config()
    admin_oid = _oid(admin["authId"], "admin authId")
    updates = {k: v for k, v in payload.items() if v is not None}
    updates["updatedBy"] = admin_oid
    updates["updatedAt"] = utcnow()

    updated = await PromoSparksConfig.get_pymongo_collection().find_one_and_update(
        {"key": "default"},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    await invalidate_promo_config_cache()
    await AuditLog.get_pymongo_collection().insert_one(
        {
            "action": EnumAuditAction.PROMO_CONFIG_UPDATE,
            "performedBy": admin_oid,
            "performedByRole": admin.get("role", EnumUserRole.ADMIN),
            "oldStatus": "CONFIG",
            "newStatus": "ENABLED" if (updated or {}).get("isEnabled") else "DISABLED",
            "metadata": {"updatedFields": list(updates.keys())},
            "isDeleted": False,
            "deletedAt": None,
            "createdAt": utcnow(),
            "updatedAt": utcnow(),
        }
    )
    return serialize(updated or {})
