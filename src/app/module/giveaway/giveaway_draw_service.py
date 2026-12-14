"""Provably Fair CSPRNG Winner Draw, Badge Sync, Redraw & Winner Notification Pipeline."""

import hashlib
import secrets
from datetime import timedelta
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession

from src.app.module.admin.admin_model import Admin
from src.app.module.admin.audit_log_model import AuditLog
from src.app.module.auth.auth_model import Auth
from src.app.module.chat.chat_model import Chat
from src.app.module.chat.message_model import Message
from src.app.module.giveaway.giveaway_model import (
    Giveaway,
    GiveawayDrawAudit,
    GiveawayEntry,
    GiveawayWinner,
)
from src.app.module.user.author_sync_service import sync_author_profile_change
from src.app.module.user.user_model import User
from src.app.module.wallet.wallet_ledger_service import run_in_transaction
from src.connection.socket_server import sio
from src.error.api_error import ApiError
from src.socket.presence_service import has_active_sockets
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.cache_helpers import distributed_lock
from src.util.email_helpers import EmailHelpers
from src.util.enum import (
    EnumAuditAction,
    EnumNotificationType,
    EnumSocketEvent,
    EnumUserRole,
)
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.logger import error_logger
from src.util.post_notification import post_notification, post_notification_batch
from src.util.serialize import serialize

WINNER_CLAIM_HOURS = 72


def _oid(value: Any, label: str = "ID") -> ObjectId:
    try:
        return ObjectId(str(value))
    except Exception as exc:
        raise ApiError(status.BAD_REQUEST, f"Invalid {label} format") from exc


async def sync_user_winner_badge(auth_oid: ObjectId) -> None:
    """Recomputes active winnerBadge ('🏆') on User from non-revoked GiveawayWinner rows."""
    active_wins = (
        await GiveawayWinner.get_pymongo_collection()
        .find(
            {
                "winnerAuthId": auth_oid,
                "status": {"$in": ["pending_claim", "claimed", "prize_delivered"]},
            },
            {"giveawayId": 1, "createdAt": 1},
        )
        .to_list(length=50)
    )
    now = utcnow()
    if active_wins:
        badges = [
            {
                "code": "giveaway_winner",
                "emoji": "🏆",
                "giveawayId": w["giveawayId"],
                "awardedAt": w.get("createdAt") or now,
                "revokedAt": None,
            }
            for w in active_wins
        ]
        winner_badge: str | None = "🏆"
    else:
        badges = []
        winner_badge = None

    updated_user = await User.get_pymongo_collection().find_one_and_update(
        {"authId": auth_oid},
        {"$set": {"badges": badges, "winnerBadge": winner_badge, "updatedAt": now}},
        return_document=ReturnDocument.AFTER,
    )
    if updated_user:
        await sync_author_profile_change(auth_oid, updated_user)


async def _send_winner_admin_chat(
    *,
    admin_oid: ObjectId,
    winner_user_oid: ObjectId,
    giveaway_title: str,
    giveaway_oid: ObjectId,
    winner_oid: ObjectId,
    prize_summary: str,
    custom_message: str | None = None,
    client_temp_id: str | None = None,
) -> ObjectId | None:
    admin_doc = await Admin.get_pymongo_collection().find_one(
        {"authId": admin_oid}, {"_id": 1}
    ) or await Admin.get_pymongo_collection().find_one({}, {"_id": 1})
    if not admin_doc:
        return None

    admin_profile_oid = admin_doc["_id"]
    chat_col = Chat.get_pymongo_collection()
    chat = await chat_col.find_one(
        {"participants": {"$all": [admin_profile_oid, winner_user_oid]}}
    )
    now = utcnow()
    if not chat:
        ins = await chat_col.insert_one(
            {
                "participants": [admin_profile_oid, winner_user_oid],
                "isDeleted": False,
                "deletedAt": None,
                "createdAt": now,
                "updatedAt": now,
            }
        )
        chat_oid = ins.inserted_id
    else:
        chat_oid = chat["_id"]

    temp_id = client_temp_id or f"giveaway_win:{giveaway_oid}:{winner_oid}"
    msg_col = Message.get_pymongo_collection()
    existing_msg = await msg_col.find_one(
        {"chatId": chat_oid, "sender": admin_profile_oid, "clientTempId": temp_id}
    )
    if existing_msg:
        return chat_oid

    msg_text = custom_message or (
        f"Congratulations! You won '{giveaway_title}' (Prize: {prize_summary}). "
        f"Please reply here within 72 hours with your receiving details to claim your prize."
    )
    receiver_online = await has_active_sockets(str(winner_user_oid))
    msg_doc: dict[str, Any] = {
        "chatId": chat_oid,
        "sender": admin_profile_oid,
        "receiver": winner_user_oid,
        "message": msg_text,
        "photos": [],
        "status": "delivered" if receiver_online else "sent",
        "deliveredAt": now if receiver_online else None,
        "readAt": None,
        "isRead": False,
        "clientTempId": temp_id,
        "isDeleted": False,
        "deletedAt": None,
        "createdAt": now,
        "updatedAt": now,
    }
    ins_msg = await msg_col.insert_one(msg_doc)
    msg_doc["_id"] = ins_msg.inserted_id
    await chat_col.update_one({"_id": chat_oid}, {"$set": {"updatedAt": now}})

    try:
        await sio.emit(
            EnumSocketEvent.SEND_MESSAGE,
            serialize(msg_doc),
            room=str(winner_user_oid),
        )
    except Exception as exc:
        error_logger.error(f"Winner chat socket emit error: {exc}")

    return chat_oid


async def dispatch_winner_notifications(
    giveaway_oid: ObjectId,
    admin_auth_oid: ObjectId,
    winner_id: ObjectId | None = None,
) -> None:
    """Idempotently delivers badge, in-app/push notification, email, and 1-to-1 chat."""
    giveaway = await Giveaway.get_pymongo_collection().find_one({"_id": giveaway_oid})
    if not giveaway:
        return

    query: dict[str, Any] = {
        "giveawayId": giveaway_oid,
        "status": {"$in": ["pending_claim", "claimed"]},
    }
    if winner_id is not None:
        query["_id"] = winner_id

    winners = await GiveawayWinner.get_pymongo_collection().find(query).to_list(length=50)
    if not winners:
        return

    winner_col = GiveawayWinner.get_pymongo_collection()
    for w in winners:
        now = utcnow()
        auth_oid = w["winnerAuthId"]
        user_oid = w["winnerUserId"]
        user_doc = await User.get_pymongo_collection().find_one(
            {"authId": auth_oid}, {"name": 1, "email": 1}
        )
        winner_name = (user_doc or {}).get("name") or "Player"
        winner_email = (user_doc or {}).get("email") or ""

        # 1. Award 🏆 badge
        if not w.get("badgeAwardedAt"):
            await sync_user_winner_badge(auth_oid)
            await winner_col.update_one(
                {"_id": w["_id"]}, {"$set": {"badgeAwardedAt": now, "updatedAt": now}}
            )

        # 2. In-app + Socket.IO + OneSignal Push
        if not w.get("notifSentAt"):
            try:
                await post_notification(
                    title="Giveaway Winner!",
                    message=f"You won '{giveaway['title']}'. Tap to confirm your eFootball ID within 72 hours.",
                    to_id=str(user_oid),
                    sender_id=str(admin_auth_oid),
                    notification_type=EnumNotificationType.GIVEAWAY,
                    data={
                        "type": "giveaway_winner",
                        "giveawayId": str(giveaway_oid),
                        "winnerId": str(w["_id"]),
                    },
                )
                await winner_col.update_one(
                    {"_id": w["_id"]}, {"$set": {"notifSentAt": now, "updatedAt": now}}
                )
            except Exception as exc:
                error_logger.error(f"Winner notification error ({w['_id']}): {exc}")

        # 3. Email notification
        if w.get("emailStatus") != "sent" and winner_email:
            try:
                await EmailHelpers.send_giveaway_winner_email(
                    winner_email,
                    {
                        "name": winner_name,
                        "giveawayTitle": giveaway["title"],
                        "prizeSummary": giveaway.get("prizeSummary", ""),
                        "winningTicket": w["winningTicket"],
                        "claimHours": WINNER_CLAIM_HOURS,
                    },
                )
                await winner_col.update_one(
                    {"_id": w["_id"]},
                    {"$set": {"emailStatus": "sent", "emailError": None, "updatedAt": now}},
                )
            except Exception as exc:
                await winner_col.update_one(
                    {"_id": w["_id"]},
                    {
                        "$set": {
                            "emailStatus": "failed",
                            "emailError": str(exc)[:300],
                            "updatedAt": now,
                        }
                    },
                )

        # 4. Automated 1-to-1 Admin Chat thread + message
        if not w.get("chatMessageSentAt"):
            try:
                chat_oid = await _send_winner_admin_chat(
                    admin_oid=admin_auth_oid,
                    winner_user_oid=user_oid,
                    giveaway_title=giveaway["title"],
                    giveaway_oid=giveaway_oid,
                    winner_oid=w["_id"],
                    prize_summary=giveaway.get("prizeSummary", ""),
                )
                if chat_oid:
                    await winner_col.update_one(
                        {"_id": w["_id"]},
                        {
                            "$set": {
                                "chatId": chat_oid,
                                "chatMessageSentAt": now,
                                "updatedAt": now,
                            }
                        },
                    )
            except Exception as exc:
                error_logger.error(f"Winner chat creation error ({w['_id']}): {exc}")


async def _load_eligible_tickets(
    giveaway_oid: ObjectId,
    exclude_auth_oids: set[ObjectId],
    session: AsyncClientSession | None = None,
) -> tuple[list[dict[str, Any]], int, int, str]:
    entries = (
        await GiveawayEntry.get_pymongo_collection()
        .find(
            {"giveawayId": giveaway_oid, "isVoided": {"$ne": True}},
            {
                "_id": 1,
                "authId": 1,
                "userId": 1,
                "ticketStart": 1,
                "ticketEnd": 1,
                "entryCount": 1,
            },
            session=session,
        )
        .sort([("ticketStart", 1)])
        .to_list(length=100000)
    )
    if not entries:
        return [], 0, 0, ""

    auth_oids = list({e["authId"] for e in entries})
    auths = (
        await Auth.get_pymongo_collection()
        .find(
            {"_id": {"$in": auth_oids}},
            {"role": 1, "isBlocked": 1, "isDeleted": 1, "isActive": 1},
            session=session,
        )
        .to_list(length=len(auth_oids))
    )
    eligible_auths = {
        a["_id"]
        for a in auths
        if not a.get("isBlocked")
        and not a.get("isDeleted")
        and a.get("isActive")
        and a.get("role") not in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN)
        and a["_id"] not in exclude_auth_oids
    }

    eligible_entries = [e for e in entries if e["authId"] in eligible_auths]
    if not eligible_entries:
        return [], 0, 0, ""

    hasher = hashlib.sha256()
    total_tickets = 0
    unique_users: set[ObjectId] = set()
    for e in eligible_entries:
        cnt = int(e["entryCount"])
        total_tickets += cnt
        unique_users.add(e["authId"])
        hasher.update(
            f"{e['_id']}:{e['authId']}:{e['ticketStart']}-{e['ticketEnd']}|".encode()
        )

    return eligible_entries, total_tickets, len(unique_users), hasher.hexdigest()


def _pick_weighted_entry(
    pool: list[dict[str, Any]],
) -> tuple[dict[str, Any], int]:
    total = sum(int(e["entryCount"]) for e in pool)
    offset = secrets.randbelow(total)
    acc = 0
    for e in pool:
        cnt = int(e["entryCount"])
        if offset < acc + cnt:
            winning_ticket = int(e["ticketStart"]) + (offset - acc)
            return e, winning_ticket
        acc += cnt
    last = pool[-1]
    return last, int(last["ticketStart"])


async def _emit_giveaway_updated(giveaway_oid: ObjectId, new_status: str) -> None:
    try:
        await sio.emit(
            EnumSocketEvent.GIVEAWAY_UPDATED,
            {"giveawayId": str(giveaway_oid), "status": new_status},
            room="app_users",
        )
    except Exception as exc:
        error_logger.error(f"Giveaway socket emit error ({giveaway_oid}): {exc}")


async def _execute_giveaway_draw(
    *,
    actor_oid: ObjectId,
    actor_role: str,
    giveaway_oid: ObjectId,
    is_auto: bool = False,
) -> dict[str, Any] | None:
    async def _tx(session: AsyncClientSession | None) -> dict[str, Any] | None:
        now = utcnow()
        g_col = Giveaway.get_pymongo_collection()
        giveaway = await g_col.find_one(
            {"_id": giveaway_oid, "isDeleted": {"$ne": True}}, session=session
        )
        if not giveaway:
            if is_auto:
                return None
            raise ApiError(status.NOT_FOUND, "Giveaway not found")

        if giveaway["status"] == "active" and giveaway["endAt"] <= now:
            await g_col.update_one(
                {"_id": giveaway_oid, "status": "active"},
                {"$set": {"status": "ended", "updatedAt": now}},
                session=session,
            )
            giveaway["status"] = "ended"

        if giveaway["status"] != "ended":
            if is_auto:
                return None
            raise ApiError(
                status.CONFLICT,
                f"Giveaway must be in 'ended' state to draw winners (current: {giveaway['status']})",
            )

        existing_winners = (
            await GiveawayWinner.get_pymongo_collection()
            .find({"giveawayId": giveaway_oid}, {"winnerAuthId": 1}, session=session)
            .to_list(length=100)
        )
        exclude_auths = {w["winnerAuthId"] for w in existing_winners}

        pool, total_tickets, total_users, freeze_hash = await _load_eligible_tickets(
            giveaway_oid, exclude_auths, session=session
        )
        if total_tickets == 0 or total_users == 0:
            if is_auto:
                return None
            raise ApiError(
                status.BAD_REQUEST,
                "No eligible entries to draw a winner. Cancel the giveaway instead.",
            )

        winner_target = int(giveaway.get("winnerCount") or 1)
        allow_multi = bool(giveaway.get("allowMultipleWinsPerUser", False))
        seed_hex = secrets.token_hex(32)

        audit_count = await GiveawayDrawAudit.get_pymongo_collection().count_documents(
            {"giveawayId": giveaway_oid}, session=session
        )
        audit_doc: dict[str, Any] = {
            "giveawayId": giveaway_oid,
            "attemptNumber": audit_count + 1,
            "drawnBy": actor_oid,
            "drawnAt": now,
            "totalEligibleEntries": total_tickets,
            "totalEligibleUsers": total_users,
            "entriesFreezeHash": freeze_hash,
            "seedHex": seed_hex,
            "status": "completed",
            "notes": "Automatic draw on giveaway completion" if is_auto else None,
            "isDeleted": False,
            "deletedAt": None,
            "createdAt": now,
            "updatedAt": now,
        }
        ins_audit = await GiveawayDrawAudit.get_pymongo_collection().insert_one(
            audit_doc, session=session
        )
        audit_oid = ins_audit.inserted_id

        locked = await g_col.find_one_and_update(
            {"_id": giveaway_oid, "status": "ended"},
            {
                "$set": {
                    "status": "drawn",
                    "drawnAt": now,
                    "entriesFreezeHash": freeze_hash,
                    "updatedBy": actor_oid,
                    "updatedAt": now,
                }
            },
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        if not locked:
            if is_auto:
                return None
            raise ApiError(status.CONFLICT, "Giveaway was already drawn concurrently")

        selected: list[dict[str, Any]] = []
        remaining_pool = list(pool)
        claim_deadline = now + timedelta(hours=WINNER_CLAIM_HOURS)

        for rank in range(1, winner_target + 1):
            if not remaining_pool:
                break
            chosen_entry, winning_ticket = _pick_weighted_entry(remaining_pool)
            winner_doc: dict[str, Any] = {
                "giveawayId": giveaway_oid,
                "drawAuditId": audit_oid,
                "rank": rank,
                "winningTicket": winning_ticket,
                "winningEntryId": chosen_entry["_id"],
                "winnerAuthId": chosen_entry["authId"],
                "winnerUserId": chosen_entry["userId"],
                "status": "pending_claim",
                "claimDeadlineAt": claim_deadline,
                "claimedAt": None,
                "submittedEfootballId": None,
                "deliveredAt": None,
                "deliveredBy": None,
                "revokedAt": None,
                "revokeReason": None,
                "notifSentAt": None,
                "claimReminderSentAt": None,
                "emailStatus": "pending",
                "emailError": None,
                "chatId": None,
                "chatMessageSentAt": None,
                "badgeAwardedAt": None,
                "isDeleted": False,
                "deletedAt": None,
                "createdAt": now,
                "updatedAt": now,
            }
            ins_w = await GiveawayWinner.get_pymongo_collection().insert_one(
                winner_doc, session=session
            )
            winner_doc["_id"] = ins_w.inserted_id
            selected.append(winner_doc)
            if not allow_multi:
                remaining_pool = [
                    e for e in remaining_pool if e["authId"] != chosen_entry["authId"]
                ]

        await AuditLog.get_pymongo_collection().insert_one(
            {
                "action": EnumAuditAction.GIVEAWAY_DRAW,
                "performedBy": actor_oid,
                "performedByRole": actor_role,
                "targetAuthId": None,
                "targetUserId": None,
                "targetEmail": None,
                "targetRole": None,
                "reason": None,
                "internalNote": (
                    f"Auto-drew {len(selected)} winner(s) on giveaway end"
                    if is_auto
                    else f"Drew {len(selected)} winner(s)"
                ),
                "oldStatus": "ended",
                "newStatus": "drawn",
                "metadata": {
                    "giveawayId": str(giveaway_oid),
                    "freezeHash": freeze_hash,
                    "totalEligibleEntries": total_tickets,
                    "totalEligibleUsers": total_users,
                    "autoDrawn": is_auto,
                },
                "isDeleted": False,
                "deletedAt": None,
                "createdAt": now,
                "updatedAt": now,
            },
            session=session,
        )

        return {"giveaway": serialize(locked), "winners": serialize(selected)}

    result = await run_in_transaction(_tx)
    if result is not None:
        fire_and_forget(dispatch_winner_notifications(giveaway_oid, actor_oid))
        fire_and_forget(dispatch_participant_results_notifications(giveaway_oid))
        fire_and_forget(_emit_giveaway_updated(giveaway_oid, "drawn"))
    return result


async def dispatch_participant_results_notifications(giveaway_oid: ObjectId) -> int:
    """Notifies non-winning entrants that giveaway winners have been drawn."""
    giveaway = await Giveaway.get_pymongo_collection().find_one(
        {"_id": giveaway_oid}, {"title": 1}
    )
    if not giveaway:
        return 0

    winners = (
        await GiveawayWinner.get_pymongo_collection()
        .find({"giveawayId": giveaway_oid}, {"winnerAuthId": 1})
        .to_list(length=200)
    )
    winner_auths = [w["winnerAuthId"] for w in winners if w.get("winnerAuthId")]
    entry_query: dict[str, Any] = {
        "giveawayId": giveaway_oid,
        "isVoided": {"$ne": True},
    }
    if winner_auths:
        entry_query["authId"] = {"$nin": winner_auths}

    title = "Giveaway Results Announced"
    message = (
        f"Winners for '{giveaway.get('title', 'Giveaway')}' have been drawn. "
        "Tap to view the results!"
    )
    data = {"type": "giveaway_ended", "giveawayId": str(giveaway_oid)}
    cursor = (
        GiveawayEntry.get_pymongo_collection()
        .find(entry_query, {"userId": 1})
        .batch_size(500)
    )
    seen_users: set[str] = set()
    batch: list[str] = []
    sent_total = 0

    async for entry in cursor:
        uid = str(entry.get("userId") or "")
        if not uid or uid in seen_users:
            continue
        seen_users.add(uid)
        batch.append(uid)
        if len(batch) >= 500:
            sent_total += await post_notification_batch(
                recipient_user_ids=batch,
                title=title,
                message=message,
                notification_type=EnumNotificationType.GIVEAWAY,
                data=data,
            )
            batch = []

    if batch:
        sent_total += await post_notification_batch(
            recipient_user_ids=batch,
            title=title,
            message=message,
            notification_type=EnumNotificationType.GIVEAWAY,
            data=data,
        )
    return sent_total


async def draw_giveaway_winners(
    admin: AuthUserPayload, giveaway_id: str
) -> dict[str, Any]:
    """Draws provably fair CSPRNG winners for an ended giveaway."""
    giveaway_oid = _oid(giveaway_id, "giveaway ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    async with distributed_lock(f"giveaway:draw:{giveaway_oid}", timeout_seconds=15):
        result = await _execute_giveaway_draw(
            actor_oid=admin_oid,
            actor_role=admin.get("role", EnumUserRole.ADMIN),
            giveaway_oid=giveaway_oid,
            is_auto=False,
        )
    assert result is not None
    return result


async def auto_draw_ended_giveaways() -> int:
    """Automatically draws winners for ended giveaways that have eligible entries."""
    candidates = (
        await Giveaway.get_pymongo_collection()
        .find(
            {
                "isDeleted": {"$ne": True},
                "status": "ended",
                "totalEntries": {"$gt": 0},
            },
            {"_id": 1, "createdBy": 1},
        )
        .limit(20)
        .to_list(length=20)
    )
    if not candidates:
        return 0

    drawn_count = 0
    fallback_admin_oid: ObjectId | None = None
    for g in candidates:
        gid = g["_id"]
        actor_oid = g.get("createdBy")
        if actor_oid is None:
            if fallback_admin_oid is None:
                admin_auth = await Auth.get_pymongo_collection().find_one(
                    {
                        "role": {"$in": [EnumUserRole.SUPER_ADMIN, EnumUserRole.ADMIN]},
                        "isDeleted": {"$ne": True},
                    },
                    {"_id": 1},
                )
                fallback_admin_oid = admin_auth["_id"] if admin_auth else gid
            actor_oid = fallback_admin_oid

        try:
            async with distributed_lock(f"giveaway:draw:{gid}", timeout_seconds=15) as acquired:
                if not acquired:
                    continue
                res = await _execute_giveaway_draw(
                    actor_oid=actor_oid,
                    actor_role="SYSTEM_AUTO",
                    giveaway_oid=gid,
                    is_auto=True,
                )
                if res is not None:
                    drawn_count += 1
        except Exception as exc:
            error_logger.error(f"Auto-draw failed for giveaway {gid}: {exc}")

    return drawn_count


async def revoke_and_redraw_winner(
    admin: AuthUserPayload,
    giveaway_id: str,
    winner_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Revokes a winner (removing 🏆 badge if no other active wins) and optionally redraws."""
    if admin.get("role") != EnumUserRole.SUPER_ADMIN:
        raise ApiError(
            status.FORBIDDEN, "Only Super Admin can revoke or redraw a giveaway winner"
        )
    giveaway_oid = _oid(giveaway_id, "giveaway ID")
    winner_oid = _oid(winner_id, "winner ID")
    admin_oid = _oid(admin["authId"], "admin authId")
    reason = str(payload["reason"])
    do_redraw = bool(payload.get("redraw", True))

    async def _tx(session: AsyncClientSession | None) -> dict[str, Any]:
        now = utcnow()
        w_col = GiveawayWinner.get_pymongo_collection()
        revoked = await w_col.find_one_and_update(
            {
                "_id": winner_oid,
                "giveawayId": giveaway_oid,
                "status": {"$in": ["pending_claim", "claimed", "forfeited"]},
            },
            {
                "$set": {
                    "status": "revoked",
                    "revokedAt": now,
                    "revokeReason": reason,
                    "updatedAt": now,
                }
            },
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        if not revoked:
            raise ApiError(
                status.CONFLICT, "Winner cannot be revoked (not found or already delivered/revoked)"
            )

        replacement: dict[str, Any] | None = None
        if do_redraw:
            prior = (
                await w_col.find(
                    {"giveawayId": giveaway_oid}, {"winnerAuthId": 1}, session=session
                )
                .to_list(length=200)
            )
            exclude_auths = {p["winnerAuthId"] for p in prior}
            pool, total_tickets, total_users, freeze_hash = await _load_eligible_tickets(
                giveaway_oid, exclude_auths, session=session
            )
            if total_tickets > 0 and pool:
                chosen_entry, winning_ticket = _pick_weighted_entry(pool)
                audit_count = await GiveawayDrawAudit.get_pymongo_collection().count_documents(
                    {"giveawayId": giveaway_oid}, session=session
                )
                ins_audit = await GiveawayDrawAudit.get_pymongo_collection().insert_one(
                    {
                        "giveawayId": giveaway_oid,
                        "attemptNumber": audit_count + 1,
                        "drawnBy": admin_oid,
                        "drawnAt": now,
                        "totalEligibleEntries": total_tickets,
                        "totalEligibleUsers": total_users,
                        "entriesFreezeHash": freeze_hash,
                        "seedHex": secrets.token_hex(32),
                        "status": "completed",
                        "notes": f"Redraw replacing winner {winner_oid}: {reason}",
                        "isDeleted": False,
                        "deletedAt": None,
                        "createdAt": now,
                        "updatedAt": now,
                    },
                    session=session,
                )
                replacement = {
                    "giveawayId": giveaway_oid,
                    "drawAuditId": ins_audit.inserted_id,
                    "rank": revoked["rank"],
                    "winningTicket": winning_ticket,
                    "winningEntryId": chosen_entry["_id"],
                    "winnerAuthId": chosen_entry["authId"],
                    "winnerUserId": chosen_entry["userId"],
                    "status": "pending_claim",
                    "claimDeadlineAt": now + timedelta(hours=WINNER_CLAIM_HOURS),
                    "claimedAt": None,
                    "submittedEfootballId": None,
                    "deliveredAt": None,
                    "deliveredBy": None,
                    "revokedAt": None,
                    "revokeReason": None,
                    "notifSentAt": None,
                    "claimReminderSentAt": None,
                    "emailStatus": "pending",
                    "emailError": None,
                    "chatId": None,
                    "chatMessageSentAt": None,
                    "badgeAwardedAt": None,
                    "isDeleted": False,
                    "deletedAt": None,
                    "createdAt": now,
                    "updatedAt": now,
                }
                ins_rep = await w_col.insert_one(replacement, session=session)
                replacement["_id"] = ins_rep.inserted_id

        await AuditLog.get_pymongo_collection().insert_one(
            {
                "action": EnumAuditAction.GIVEAWAY_WINNER_REVOKED,
                "performedBy": admin_oid,
                "performedByRole": admin.get("role", EnumUserRole.SUPER_ADMIN),
                "targetAuthId": revoked["winnerAuthId"],
                "targetUserId": revoked["winnerUserId"],
                "reason": reason,
                "oldStatus": revoked.get("status", "pending_claim"),
                "newStatus": "revoked",
                "metadata": {
                    "giveawayId": str(giveaway_oid),
                    "revokedWinnerId": str(winner_oid),
                    "replacementWinnerId": str(replacement["_id"]) if replacement else None,
                },
                "isDeleted": False,
                "deletedAt": None,
                "createdAt": now,
                "updatedAt": now,
            },
            session=session,
        )

        return {
            "revokedAuthId": revoked["winnerAuthId"],
            "revoked": serialize(revoked),
            "replacement": serialize(replacement) if replacement else None,
            "replacementId": replacement["_id"] if replacement else None,
        }

    res = await run_in_transaction(_tx)
    await sync_user_winner_badge(res["revokedAuthId"])
    if res.get("replacementId"):
        fire_and_forget(
            dispatch_winner_notifications(giveaway_oid, admin_oid, res["replacementId"])
        )
    return {
        "revoked": res["revoked"],
        "replacement": res["replacement"],
    }


async def send_winner_claim_reminders() -> int:
    """Reminds unclaimed winners when <= 24h remains in their 72h claim window."""
    now = utcnow()
    warn_cutoff = now + timedelta(hours=24)
    w_col = GiveawayWinner.get_pymongo_collection()
    candidates = (
        await w_col.find(
            {
                "status": "pending_claim",
                "claimReminderSentAt": None,
                "claimDeadlineAt": {"$gt": now, "$lte": warn_cutoff},
            },
            {"_id": 1},
        )
        .limit(100)
        .to_list(length=100)
    )
    if not candidates:
        return 0

    sent = 0
    g_col = Giveaway.get_pymongo_collection()
    title_cache: dict[str, str] = {}
    for row in candidates:
        claimed = await w_col.find_one_and_update(
            {
                "_id": row["_id"],
                "status": "pending_claim",
                "claimReminderSentAt": None,
            },
            {"$set": {"claimReminderSentAt": now, "updatedAt": now}},
            return_document=ReturnDocument.AFTER,
        )
        if not claimed:
            continue
        gid_str = str(claimed["giveawayId"])
        if gid_str not in title_cache:
            g = await g_col.find_one({"_id": claimed["giveawayId"]}, {"title": 1})
            title_cache[gid_str] = str((g or {}).get("title") or "Giveaway")
        fire_and_forget(
            post_notification(
                title="24h Left to Claim Your Prize!",
                message=f"Submit your eFootball ID before the deadline for '{title_cache[gid_str]}' or your prize will be forfeited.",
                to_id=str(claimed["winnerUserId"]),
                notification_type=EnumNotificationType.GIVEAWAY,
                data={
                    "type": "giveaway_claim_reminder",
                    "giveawayId": gid_str,
                    "winnerId": str(claimed["_id"]),
                },
            )
        )
        sent += 1
    return sent


async def expire_overdue_winner_claims() -> int:
    """Marks un-claimed winners past their 72h deadline as forfeited and notifies them."""
    now = utcnow()
    w_col = GiveawayWinner.get_pymongo_collection()
    overdue = (
        await w_col.find(
            {"status": "pending_claim", "claimDeadlineAt": {"$lte": now}},
            {"_id": 1},
        )
        .limit(100)
        .to_list(length=100)
    )
    if not overdue:
        return 0

    expired_count = 0
    g_col = Giveaway.get_pymongo_collection()
    title_cache: dict[str, str] = {}
    for row in overdue:
        forfeited = await w_col.find_one_and_update(
            {"_id": row["_id"], "status": "pending_claim"},
            {"$set": {"status": "forfeited", "updatedAt": now}},
            return_document=ReturnDocument.AFTER,
        )
        if not forfeited:
            continue
        expired_count += 1
        gid_str = str(forfeited["giveawayId"])
        if gid_str not in title_cache:
            g = await g_col.find_one({"_id": forfeited["giveawayId"]}, {"title": 1})
            title_cache[gid_str] = str((g or {}).get("title") or "Giveaway")
        fire_and_forget(
            post_notification(
                title="Giveaway Prize Forfeited",
                message=f"The 72-hour claim window for '{title_cache[gid_str]}' expired before submission.",
                to_id=str(forfeited["winnerUserId"]),
                notification_type=EnumNotificationType.GIVEAWAY,
                data={"type": "giveaway_forfeited", "giveawayId": gid_str},
            )
        )
    return expired_count
