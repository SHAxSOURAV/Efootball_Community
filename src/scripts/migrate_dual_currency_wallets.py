"""One-time idempotent migration from single-bucket Sparks to dual-currency COIN + Sparks.

Run from backend/:
    uv run python -m src.scripts.migrate_dual_currency_wallets
"""

import asyncio
from typing import Any

from pymongo.errors import DuplicateKeyError

from src.app.module.giveaway.giveaway_model import Giveaway
from src.app.module.wallet.wallet_ledger_service import resolve_wallet_balances
from src.app.module.wallet.wallet_model import (
    CoinLedger,
    TopUpRequest,
    Wallet,
    WithdrawRequest,
)
from src.config import config
from src.connection.connect_db import connect_db, disconnect_db
from src.util.base_document import utcnow
from src.util.logger import logger


async def migrate_dual_currency_wallets() -> dict[str, Any]:
    """Safely migrates legacy wallets, ledgers, pending requests, and giveaways."""
    now = utcnow()
    bdt_per_coin = max(1, config.coin.bdt_per_coin)
    sparks_per_coin = max(1, config.coin.sparks_per_coin)

    # 1. Tag legacy ledger rows lacking `currency` so historical rows stay immutable
    ledger_col = CoinLedger.get_pymongo_collection()
    legacy_ledger_res = await ledger_col.update_many(
        {"currency": {"$exists": False}},
        {"$set": {"currency": "LEGACY", "updatedAt": now}},
    )

    # 2. Convert legacy wallets & insert idempotent CURRENCY_MIGRATION opening ledger rows
    wallet_col = Wallet.get_pymongo_collection()
    wallets = await wallet_col.find({}).to_list(length=200000)
    wallets_migrated = 0
    for w in wallets:
        if w.get("coinBalance") is not None and w.get("sparksBalance") is not None:
            continue
        coin_bal, sparks_bal = resolve_wallet_balances(w)
        await wallet_col.update_one(
            {"_id": w["_id"]},
            {
                "$set": {
                    "coinBalance": coin_bal,
                    "sparksBalance": sparks_bal,
                    "updatedAt": now,
                }
            },
        )
        for cur, amt in (("COIN", coin_bal), ("SPARKS", sparks_bal)):
            if amt == 0:
                continue
            try:
                await ledger_col.insert_one(
                    {
                        "userId": w["userId"],
                        "authId": w["authId"],
                        "currency": cur,
                        "type": "CURRENCY_MIGRATION",
                        "amount": amt,
                        "balanceAfter": amt,
                        "referenceId": f"migrate_v2:{w['_id']}",
                        "idempotencyKey": f"migrate_v2:{cur.lower()}:{w['authId']}",
                        "note": f"Migrated legacy balance to {cur}",
                        "performedBy": None,
                        "isDeleted": False,
                        "deletedAt": None,
                        "createdAt": now,
                        "updatedAt": now,
                    }
                )
            except DuplicateKeyError:
                pass
        wallets_migrated += 1

    # 3. Scale legacy PENDING top-ups (old 1:1 rate -> 10 BDT = 1 COIN)
    topup_col = TopUpRequest.get_pymongo_collection()
    pending_topups = await topup_col.find(
        {"status": "PENDING", "bdtPerCoin": {"$exists": False}}
    ).to_list(length=5000)
    topups_updated = 0
    for t in pending_topups:
        amt_bdt = int(t.get("amountBdt") or 0)
        if amt_bdt % bdt_per_coin == 0:
            await topup_col.update_one(
                {"_id": t["_id"]},
                {
                    "$set": {
                        "currency": "COIN",
                        "bdtPerCoin": bdt_per_coin,
                        "requestedCoins": amt_bdt // bdt_per_coin,
                        "updatedAt": now,
                    }
                },
            )
            topups_updated += 1

    # 4. Scale legacy PENDING withdrawals
    wd_col = WithdrawRequest.get_pymongo_collection()
    pending_withdraws = await wd_col.find(
        {"status": "PENDING", "bdtPerCoin": {"$exists": False}}
    ).to_list(length=5000)
    withdraws_updated = 0
    for wd in pending_withdraws:
        old_req = int(wd.get("requestedCoins") or 0)
        new_req = max(1, old_req // bdt_per_coin)
        await wd_col.update_one(
            {"_id": wd["_id"]},
            {
                "$set": {
                    "currency": "COIN",
                    "bdtPerCoin": bdt_per_coin,
                    "requestedCoins": new_req,
                    "updatedAt": now,
                }
            },
        )
        withdraws_updated += 1

    # 5. Backfill Giveaways with currencyMode and entryPriceCoins
    g_col = Giveaway.get_pymongo_collection()
    giveaways = await g_col.find({"currencyMode": {"$exists": False}}).to_list(
        length=5000
    )
    giveaways_updated = 0
    for g in giveaways:
        sp = int(g.get("entryPriceSparks") or 0)
        cp = sp // sparks_per_coin if (sp > 0 and sp % sparks_per_coin == 0) else 0
        await g_col.update_one(
            {"_id": g["_id"]},
            {
                "$set": {
                    "currencyMode": "sparks_and_coin",
                    "entryPriceCoins": cp,
                    "totalCoinsSpent": int(g.get("totalCoinsSpent") or 0),
                    "updatedAt": now,
                }
            },
        )
        giveaways_updated += 1

    summary = {
        "legacyLedgersTagged": int(legacy_ledger_res.modified_count or 0),
        "walletsMigrated": wallets_migrated,
        "pendingTopupsUpdated": topups_updated,
        "pendingWithdrawsUpdated": withdraws_updated,
        "giveawaysUpdated": giveaways_updated,
    }
    logger.info(f"Dual-currency migration complete: {summary}")
    return summary


async def _main() -> None:
    await connect_db()
    try:
        result = await migrate_dual_currency_wallets()
        print("Migration complete:", result)
    finally:
        await disconnect_db()


if __name__ == "__main__":
    asyncio.run(_main())
