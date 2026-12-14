"""User-Facing Giveaway Listing, Entry Purchase & Winner Prize Claim Service."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.errors import DuplicateKeyError

from src.app.module.auth.auth_model import Auth
from src.app.module.giveaway.giveaway_draw_service import auto_draw_ended_giveaways
from src.app.module.giveaway.giveaway_model import (
    Giveaway,
    GiveawayEntry,
    GiveawayWinner,
)
from src.app.module.giveaway.giveaway_notification_service import (
    dispatch_pending_giveaway_launch_notifications,
)
from src.app.module.referral.referral_service import confirm_referral_if_eligible
from src.app.module.user.user_model import User
from src.app.module.wallet.wallet_ledger_service import (
    apply_wallet_ledger_mutation,
    get_active_coin_ban_for_auth,
    resolve_wallet_balances,
    run_in_transaction,
)
from src.app.module.wallet.wallet_model import Wallet
from src.config import config
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.cache_helpers import distributed_lock
from src.util.enum import EnumNotificationType, EnumUserRole
from src.util.fire_and_forget import fire_and_forget
from src.util.http_status import status
from src.util.post_notification import post_notification
from src.util.serialize import serialize

OFFICIAL_RULES_NOTICE = (
    "No purchase necessary. Free daily Sparks are available. "
    "Apple and Google are not sponsors or involved in any giveaway."
)


def _oid(value: Any, label: str = "ID") -> ObjectId:
    try:
        return ObjectId(str(value))
    except Exception as exc:
        raise ApiError(status.BAD_REQUEST, f"Invalid {label} format") from exc


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


async def sync_giveaway_lifecycle_statuses() -> None:
    """Promotes scheduled->active and active->ended giveaways based on server UTC clock."""
    now = utcnow()
    col = Giveaway.get_pymongo_collection()
    activated, _ = await asyncio.gather(
        col.update_many(
            {
                "isDeleted": {"$ne": True},
                "status": "scheduled",
                "startAt": {"$lte": now},
                "endAt": {"$gt": now},
            },
            {"$set": {"status": "active", "updatedAt": now}},
        ),
        col.update_many(
            {
                "isDeleted": {"$ne": True},
                "status": {"$in": ["scheduled", "active"]},
                "endAt": {"$lte": now},
            },
            {"$set": {"status": "ended", "updatedAt": now}},
        ),
    )
    if getattr(activated, "modified_count", 0) > 0:
        fire_and_forget(dispatch_pending_giveaway_launch_notifications())


async def _get_user_entry_counts(
    auth_oid: ObjectId, giveaway_oids: list[ObjectId]
) -> dict[str, int]:
    if not giveaway_oids:
        return {}
    pipeline: list[dict[str, Any]] = [
        {
            "$match": {
                "authId": auth_oid,
                "giveawayId": {"$in": giveaway_oids},
                "isVoided": {"$ne": True},
            }
        },
        {"$group": {"_id": "$giveawayId", "count": {"$sum": "$entryCount"}}},
    ]
    cursor = await GiveawayEntry.get_pymongo_collection().aggregate(pipeline)
    rows = await cursor.to_list(length=len(giveaway_oids))
    return {str(r["_id"]): int(r["count"]) for r in rows}


async def _get_public_winners_map(
    giveaway_oids: list[ObjectId],
) -> dict[str, list[dict[str, Any]]]:
    if not giveaway_oids:
        return {}
    winners = (
        await GiveawayWinner.get_pymongo_collection()
        .find(
            {
                "giveawayId": {"$in": giveaway_oids},
                "status": {"$nin": ["revoked", "forfeited"]},
            },
            {
                "_id": 1,
                "giveawayId": 1,
                "rank": 1,
                "winningTicket": 1,
                "winnerAuthId": 1,
                "winnerUserId": 1,
                "status": 1,
                "claimDeadlineAt": 1,
                "claimedAt": 1,
                "deliveredAt": 1,
                "chatId": 1,
            },
        )
        .sort([("rank", 1)])
        .to_list(length=200)
    )
    if not winners:
        return {}

    auth_oids = list({w["winnerAuthId"] for w in winners})
    users = (
        await User.get_pymongo_collection()
        .find(
            {"authId": {"$in": auth_oids}},
            {
                "authId": 1,
                "name": 1,
                "profile_image": 1,
                "winnerBadge": 1,
                "playStyle": 1,
                "favoriteFormation": 1,
            },
        )
        .to_list(length=len(auth_oids))
    )
    user_map = {str(u["authId"]): u for u in users}

    grouped: dict[str, list[dict[str, Any]]] = {}
    for w in winners:
        gid = str(w["giveawayId"])
        u = user_map.get(str(w["winnerAuthId"]), {})
        grouped.setdefault(gid, []).append(
            serialize(
                {
                    "_id": w["_id"],
                    "rank": w["rank"],
                    "winningTicket": w["winningTicket"],
                    "winnerAuthId": w["winnerAuthId"],
                    "winnerUserId": w.get("winnerUserId"),
                    "winnerName": u.get("name") or "Player",
                    "winnerImage": u.get("profile_image"),
                    "winnerBadge": u.get("winnerBadge") or "🏆",
                    "winnerPlayStyle": u.get("playStyle"),
                    "winnerFormation": u.get("favoriteFormation"),
                    "status": w["status"],
                    "claimDeadlineAt": w.get("claimDeadlineAt"),
                    "claimedAt": w.get("claimedAt"),
                    "deliveredAt": w.get("deliveredAt"),
                    "chatId": w.get("chatId"),
                }
            )
        )
    return grouped


async def _ensure_ended_giveaways_drawn() -> None:
    pending = await Giveaway.get_pymongo_collection().find_one(
        {"isDeleted": {"$ne": True}, "status": "ended", "totalEntries": {"$gt": 0}},
        {"_id": 1},
    )
    if pending:
        await auto_draw_ended_giveaways()


async def list_user_giveaways(
    user_data: AuthUserPayload, query_params: dict[str, Any]
) -> dict[str, Any]:
    """Lists active, scheduled, and recent giveaways with user's entry counts."""
    await sync_giveaway_lifecycle_statuses()
    await _ensure_ended_giveaways_drawn()
    auth_oid = _oid(user_data["authId"], "authId")
    status_filter = str(query_params.get("status", "")).strip().lower()

    filter_query: dict[str, Any] = {
        "isDeleted": {"$ne": True},
        "status": {"$in": ["active", "scheduled", "ended", "drawn", "prize_delivered"]},
    }
    if status_filter and status_filter != "all":
        filter_query["status"] = status_filter

    docs = (
        await Giveaway.get_pymongo_collection()
        .find(filter_query)
        .sort([("status", 1), ("endAt", 1), ("createdAt", -1)])
        .limit(40)
        .to_list(length=40)
    )
    gids = [d["_id"] for d in docs]
    my_counts, winners_map, wallet = await asyncio.gather(
        _get_user_entry_counts(auth_oid, gids),
        _get_public_winners_map(gids),
        Wallet.get_pymongo_collection().find_one(
            {"authId": auth_oid},
            {
                "coinBalance": 1,
                "sparksBalance": 1,
                "balance": 1,
                "withdrawableBalance": 1,
                "bonusBalance": 1,
                "isFrozen": 1,
            },
        ),
    )

    coin_bal, sparks_bal = resolve_wallet_balances(wallet)
    items = []
    for d in docs:
        gid = str(d["_id"])
        item = serialize(d)
        item["myEntries"] = my_counts.get(gid, 0)
        item["winners"] = winners_map.get(gid, [])
        item["myWin"] = next(
            (w for w in item["winners"] if w["winnerAuthId"] == str(auth_oid)),
            None,
        )
        items.append(item)

    return {
        "data": items,
        "meta": {
            "coinName": config.coin.coin_name,
            "sparksName": config.coin.sparks_name,
            "sparksPerCoin": config.coin.sparks_per_coin,
            "coinBalance": coin_bal,
            "sparksBalance": sparks_bal,
            "officialRulesNotice": OFFICIAL_RULES_NOTICE,
        },
    }


async def get_user_giveaway_detail(
    user_data: AuthUserPayload, giveaway_id: str
) -> dict[str, Any]:
    """Returns full details, ticket ranges, and public winner cards for one giveaway."""
    await sync_giveaway_lifecycle_statuses()
    await _ensure_ended_giveaways_drawn()
    auth_oid = _oid(user_data["authId"], "authId")
    giveaway_oid = _oid(giveaway_id, "giveaway ID")

    doc = await Giveaway.get_pymongo_collection().find_one(
        {"_id": giveaway_oid, "isDeleted": {"$ne": True}, "status": {"$ne": "draft"}}
    )
    if not doc:
        raise ApiError(status.NOT_FOUND, "Giveaway not found")

    my_entries_docs, winners_map = await asyncio.gather(
        GiveawayEntry.get_pymongo_collection()
        .find(
            {"giveawayId": giveaway_oid, "authId": auth_oid, "isVoided": {"$ne": True}}
        )
        .sort([("createdAt", -1)])
        .to_list(length=50),
        _get_public_winners_map([giveaway_oid]),
    )

    my_entries_count = sum(int(e["entryCount"]) for e in my_entries_docs)
    my_sparks_spent = sum(int(e.get("totalCostSparks") or 0) for e in my_entries_docs)
    my_coins_spent = sum(int(e.get("totalCostCoins") or 0) for e in my_entries_docs)
    winners = winners_map.get(str(giveaway_oid), [])

    item = serialize(doc)
    item["myEntries"] = my_entries_count
    item["myTotalCostSparks"] = my_sparks_spent
    item["myTotalCostCoins"] = my_coins_spent
    item["myTickets"] = [
        serialize(
            {
                "_id": e["_id"],
                "entryCount": e["entryCount"],
                "ticketStart": e["ticketStart"],
                "ticketEnd": e["ticketEnd"],
                "paidCurrency": e.get("paidCurrency"),
                "paidAmount": e.get("paidAmount") or e.get("totalCostSparks") or 0,
                "totalCostSparks": e.get("totalCostSparks") or 0,
                "totalCostCoins": e.get("totalCostCoins") or 0,
                "createdAt": e["createdAt"],
            }
        )
        for e in my_entries_docs
    ]
    item["winners"] = winners
    item["myWin"] = next(
        (w for w in winners if w["winnerAuthId"] == str(auth_oid)), None
    )
    item["officialRulesNotice"] = OFFICIAL_RULES_NOTICE
    return item


async def enter_giveaway(
    user_data: AuthUserPayload,
    giveaway_id: str,
    payload: dict[str, Any],
    ip_address: str,
    user_agent: str,
) -> dict[str, Any]:
    """Atomically purchases 1..N giveaway entries using Sparks inside a MongoDB transaction."""
    role = user_data.get("role", EnumUserRole.USER)
    if role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN):
        raise ApiError(status.FORBIDDEN, "Staff accounts cannot enter giveaways")

    auth_oid = _oid(user_data["authId"], "authId")
    user_oid = _oid(user_data["userId"], "userId")
    giveaway_oid = _oid(giveaway_id, "giveaway ID")
    entry_count = int(payload["entryCount"])
    pay_with = str(payload.get("payWith") or "SPARKS").upper()
    idem_key = str(payload["idempotencyKey"])
    device_id = payload.get("deviceId")
    user_efootball_id = payload.get("userEfootballId")

    lock_key = f"giveaway:enter:{giveaway_oid}:{auth_oid}"
    async with distributed_lock(lock_key, timeout_seconds=15) as acquired:
        if not acquired:
            raise ApiError(
                status.CONFLICT,
                "Another entry request is in progress. Please try again.",
            )
        async def _tx(session: AsyncClientSession | None) -> dict[str, Any]:
            now = utcnow()
            entry_col = GiveawayEntry.get_pymongo_collection()

            # 1. Idempotency replay check
            replay = await entry_col.find_one(
                {
                    "giveawayId": giveaway_oid,
                    "authId": auth_oid,
                    "idempotencyKey": idem_key,
                },
                session=session,
            )
            if replay:
                wallet = await Wallet.get_pymongo_collection().find_one(
                    {"authId": auth_oid},
                    {
                        "coinBalance": 1,
                        "sparksBalance": 1,
                        "balance": 1,
                        "withdrawableBalance": 1,
                        "bonusBalance": 1,
                    },
                    session=session,
                )
                c_bal, s_bal = resolve_wallet_balances(wallet)
                return {
                    "entry": serialize(replay),
                    "coinBalance": c_bal,
                    "sparksBalance": s_bal,
                    "replayed": True,
                }

            # 2. Validate giveaway & strict server clock window
            giveaway = await Giveaway.get_pymongo_collection().find_one(
                {"_id": giveaway_oid, "isDeleted": {"$ne": True}},
                session=session,
            )
            if not giveaway:
                raise ApiError(status.NOT_FOUND, "Giveaway not found")

            g_status = giveaway.get("status")
            start_at = _aware(giveaway.get("startAt"))
            end_at = _aware(giveaway.get("endAt"))
            if g_status not in ("active", "scheduled"):
                raise ApiError(
                    status.BAD_REQUEST,
                    f"Giveaway is not open for entries (status: {g_status})",
                )
            if start_at and now < start_at:
                raise ApiError(status.BAD_REQUEST, "Giveaway has not started yet")
            if end_at and now >= end_at:
                raise ApiError(status.BAD_REQUEST, "Giveaway entry window has closed")

            # 3. Validate account eligibility
            auth_doc = await Auth.get_pymongo_collection().find_one(
                {"_id": auth_oid},
                {
                    "isActive": 1,
                    "isBlocked": 1,
                    "isDeleted": 1,
                    "isVerified": 1,
                    "createdAt": 1,
                },
                session=session,
            )
            if not auth_doc or auth_doc.get("isDeleted") or auth_doc.get("isBlocked"):
                raise ApiError(status.FORBIDDEN, "Account is restricted")
            if giveaway.get("requireVerifiedEmail", True) and not auth_doc.get(
                "isActive"
            ):
                raise ApiError(
                    status.FORBIDDEN,
                    "Please verify your email before entering giveaways",
                )
            min_age_hours = int(giveaway.get("minAccountAgeHours") or 0)
            created_at = _aware(auth_doc.get("createdAt"))
            if min_age_hours > 0 and created_at:
                if created_at > now - timedelta(hours=min_age_hours):
                    raise ApiError(
                        status.FORBIDDEN,
                        f"Account must be at least {min_age_hours} hours old to enter",
                    )

            # 4. Validate per-request & per-user entry limits
            max_per_req = int(giveaway.get("maxEntriesPerRequest") or 100)
            if entry_count > max_per_req:
                raise ApiError(
                    status.BAD_REQUEST,
                    f"Maximum {max_per_req} entries allowed per request",
                )

            existing_cursor = entry_col.find(
                {
                    "giveawayId": giveaway_oid,
                    "authId": auth_oid,
                    "isVoided": {"$ne": True},
                },
                {"entryCount": 1},
                session=session,
            )
            existing_rows = await existing_cursor.to_list(length=500)
            existing_count = sum(int(r["entryCount"]) for r in existing_rows)

            max_per_user = giveaway.get("maxEntriesPerUser")
            if max_per_user is not None:
                cap = int(max_per_user)
                if existing_count + entry_count > cap:
                    remaining = max(0, cap - existing_count)
                    if cap == 1:
                        raise ApiError(
                            status.BAD_REQUEST,
                            "This giveaway allows 1 entry per user",
                        )
                    raise ApiError(
                        status.BAD_REQUEST,
                        f"Entry limit reached ({cap} max per user, {remaining} remaining)",
                    )

            # 5. Debit selected currency (COIN or Sparks) or check ban if free giveaway
            sparks_per_coin = max(1, config.coin.sparks_per_coin)
            currency_mode = str(giveaway.get("currencyMode") or "sparks_and_coin")
            price_sparks = int(giveaway.get("entryPriceSparks") or 0)
            raw_price_coins = giveaway.get("entryPriceCoins")
            if raw_price_coins is not None:
                price_coins = int(raw_price_coins)
            elif price_sparks > 0 and price_sparks % sparks_per_coin == 0:
                price_coins = price_sparks // sparks_per_coin
            else:
                price_coins = 0

            is_free = (currency_mode == "sparks_and_coin" and price_sparks == 0) or (
                currency_mode == "coin_only" and price_coins == 0
            )

            ledger_id_str: str | None = None
            paid_currency: str | None = None
            unit_price = 0
            total_cost = 0
            total_cost_sparks = 0
            total_cost_coins = 0

            if not is_free:
                if currency_mode == "coin_only":
                    if pay_with != "COIN":
                        raise ApiError(
                            status.BAD_REQUEST,
                            f"This giveaway only accepts {config.coin.coin_name}",
                        )
                    paid_currency = "COIN"
                    unit_price = price_coins
                else:
                    if pay_with == "COIN":
                        if price_coins <= 0:
                            raise ApiError(
                                status.BAD_REQUEST,
                                f"This legacy giveaway only accepts {config.coin.sparks_name}",
                            )
                        paid_currency = "COIN"
                        unit_price = price_coins
                    else:
                        paid_currency = "SPARKS"
                        unit_price = price_sparks

                total_cost = entry_count * unit_price
                if paid_currency == "COIN":
                    total_cost_coins = total_cost
                else:
                    total_cost_sparks = total_cost

                ledger_doc, _ = await apply_wallet_ledger_mutation(
                    auth_oid=auth_oid,
                    user_oid=user_oid,
                    ledger_type="GIVEAWAY_ENTRY",
                    currency="COIN" if paid_currency == "COIN" else "SPARKS",
                    amount=-total_cost,
                    reference_id=str(giveaway_oid),
                    idempotency_key=f"giveaway:{giveaway_oid}:{idem_key}",
                    note=f"Giveaway entry x{entry_count} ({paid_currency}): {giveaway.get('title', '')}",
                    device_id=device_id,
                    check_ban=True,
                    require_unfrozen=True,
                    session=session,
                )
                ledger_id_str = str(ledger_doc["_id"])
            else:
                ban = await get_active_coin_ban_for_auth(
                    auth_oid, device_id, session=session
                )
                if ban:
                    raise ApiError(
                        status.FORBIDDEN,
                        f"Wallet access suspended: {ban.get('reason', 'Policy violation')}",
                    )

            wallet_after = await Wallet.get_pymongo_collection().find_one(
                {"authId": auth_oid},
                {
                    "coinBalance": 1,
                    "sparksBalance": 1,
                    "balance": 1,
                    "withdrawableBalance": 1,
                    "bonusBalance": 1,
                },
                session=session,
            )
            coin_bal, sparks_bal = resolve_wallet_balances(wallet_after)

            # 6. Atomically allocate contiguous ticket sequence on Giveaway
            prev_giveaway = await Giveaway.get_pymongo_collection().find_one_and_update(
                {
                    "_id": giveaway_oid,
                    "isDeleted": {"$ne": True},
                    "status": {"$in": ["active", "scheduled"]},
                    "endAt": {"$gt": now},
                },
                {
                    "$inc": {
                        "nextTicketSeq": entry_count,
                        "totalEntries": entry_count,
                        "totalSparksSpent": total_cost_sparks,
                        "totalCoinsSpent": total_cost_coins,
                        "uniqueParticipants": 1 if existing_count == 0 else 0,
                    },
                    "$set": {"status": "active", "updatedAt": now},
                },
                return_document=ReturnDocument.BEFORE,
                session=session,
            )
            if not prev_giveaway:
                raise ApiError(
                    status.CONFLICT, "Giveaway closed while processing your entry"
                )

            ticket_start = int(prev_giveaway.get("nextTicketSeq") or 1)
            ticket_end = ticket_start + entry_count - 1

            entry_doc: dict[str, Any] = {
                "giveawayId": giveaway_oid,
                "authId": auth_oid,
                "userId": user_oid,
                "entryCount": entry_count,
                "pricePerEntrySnapshot": unit_price,
                "paidCurrency": paid_currency,
                "paidAmount": total_cost,
                "totalCostSparks": total_cost_sparks,
                "totalCostCoins": total_cost_coins,
                "ticketStart": ticket_start,
                "ticketEnd": ticket_end,
                "userEfootballId": user_efootball_id,
                "ledgerId": ledger_id_str,
                "idempotencyKey": idem_key,
                "deviceId": device_id,
                "ipAddress": ip_address,
                "userAgent": user_agent[:300],
                "isVoided": False,
                "voidReason": None,
                "voidedAt": None,
                "isDeleted": False,
                "deletedAt": None,
                "createdAt": now,
                "updatedAt": now,
            }
            try:
                ins = await entry_col.insert_one(entry_doc, session=session)
                entry_doc["_id"] = ins.inserted_id
            except DuplicateKeyError:
                replay_after = await entry_col.find_one(
                    {
                        "giveawayId": giveaway_oid,
                        "authId": auth_oid,
                        "idempotencyKey": idem_key,
                    },
                    session=session,
                )
                if replay_after:
                    return {
                        "entry": serialize(replay_after),
                        "coinBalance": coin_bal,
                        "sparksBalance": sparks_bal,
                        "replayed": True,
                    }
                raise

            return {
                "entry": serialize(entry_doc),
                "myEntries": existing_count + entry_count,
                "coinBalance": coin_bal,
                "sparksBalance": sparks_bal,
                "officialRulesNotice": OFFICIAL_RULES_NOTICE,
                "replayed": False,
            }

        result = await run_in_transaction(_tx)
    if not result.get("replayed"):
        fire_and_forget(confirm_referral_if_eligible(auth_oid, "giveaway_entry"))
    return result


async def claim_giveaway_prize(
    user_data: AuthUserPayload, giveaway_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """Allows a selected winner to confirm their receiving eFootball ID within 72h."""
    auth_oid = _oid(user_data["authId"], "authId")
    giveaway_oid = _oid(giveaway_id, "giveaway ID")
    efootball_id = str(payload["efootballId"])
    now = utcnow()

    winner_col = GiveawayWinner.get_pymongo_collection()
    winner = await winner_col.find_one(
        {"giveawayId": giveaway_oid, "winnerAuthId": auth_oid}
    )
    if not winner:
        raise ApiError(status.NOT_FOUND, "You are not a winner of this giveaway")

    if winner.get("status") in ("revoked", "forfeited"):
        raise ApiError(status.BAD_REQUEST, "Your win is no longer active")
    if winner.get("status") == "prize_delivered":
        raise ApiError(status.BAD_REQUEST, "Prize has already been delivered")

    deadline = _aware(winner.get("claimDeadlineAt"))
    if winner.get("status") == "pending_claim" and deadline and deadline < now:
        raise ApiError(status.BAD_REQUEST, "Claim window has expired")

    updated = await winner_col.find_one_and_update(
        {
            "_id": winner["_id"],
            "status": {"$in": ["pending_claim", "claimed"]},
        },
        {
            "$set": {
                "status": "claimed",
                "submittedEfootballId": efootball_id,
                "claimedAt": winner.get("claimedAt") or now,
                "updatedAt": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise ApiError(status.CONFLICT, "Unable to update prize claim")

    giveaway = await Giveaway.get_pymongo_collection().find_one(
        {"_id": giveaway_oid}, {"title": 1}
    )
    fire_and_forget(
        post_notification(
            title="Giveaway Winner Claimed Prize",
            message=f"Winner submitted eFootball ID ({efootball_id}) for {(giveaway or {}).get('title', 'Giveaway')}.",
            to_id=None,
            notification_type=EnumNotificationType.GIVEAWAY,
            data={"type": "giveaway_claim", "giveawayId": str(giveaway_oid)},
        )
    )
    return serialize(updated)
