import asyncio

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from pymongo.errors import (
    AutoReconnect,
    NetworkTimeout,
    ServerSelectionTimeoutError,
)

from src.app.module.announcement.announcement_analytics_service import (
    reconcile_announcement_counters,
)
from src.app.module.giveaway.giveaway_draw_service import (
    auto_draw_ended_giveaways,
    expire_overdue_winner_claims,
    send_winner_claim_reminders,
)
from src.app.module.giveaway.giveaway_entry_service import (
    sync_giveaway_lifecycle_statuses,
)
from src.app.module.marketplace.marketplace_resolution_service import (
    auto_release_overdue_orders,
    send_escrow_deadline_reminders,
)
from src.app.module.referral.daily_bonus_service import send_daily_streak_reminders
from src.app.module.wallet.wallet_service import (
    expire_stale_topups,
    reconcile_wallets_and_ledgers,
)
from src.jobs.otp_cleanup_job import cleanup_expired_otp_fields
from src.jobs.s3_retention_cleanup_job import s3_retention_cleanup_job
from src.jobs.soft_delete_cleanup_job import purge_expired_soft_deleted_accounts
from src.util.logger import logger

scheduler: AsyncIOScheduler | None = None


async def _cleanup_tick() -> None:
    try:
        await asyncio.gather(
            cleanup_expired_otp_fields("activation"),
            cleanup_expired_otp_fields("verification"),
        )
    except (AutoReconnect, ServerSelectionTimeoutError, NetworkTimeout) as error:
        logger.warning(
            f"OTP cleanup skipped (transient MongoDB connectivity issue): {type(error).__name__}"
        )
    except Exception as error:
        logger.error(f"Error removing expired code: {error}")


async def _purge_soft_deleted_tick() -> None:
    try:
        await purge_expired_soft_deleted_accounts()
    except (AutoReconnect, ServerSelectionTimeoutError, NetworkTimeout) as error:
        logger.warning(
            f"Soft-delete purge skipped (transient MongoDB connectivity issue): {type(error).__name__}"
        )
    except Exception as error:
        logger.error(f"Error purging 30-day soft deleted accounts: {error}")


async def _s3_retention_tick() -> None:
    try:
        await s3_retention_cleanup_job()
    except Exception as error:
        logger.error(f"Error during S3 media retention cleanup: {error}")


async def _coin_reconciliation_tick() -> None:
    try:
        await expire_stale_topups()
        await reconcile_wallets_and_ledgers()
    except Exception as error:
        logger.error(f"Error during daily coin reconciliation: {error}")


async def _announcement_reconciliation_tick() -> None:
    try:
        await reconcile_announcement_counters()
    except Exception as error:
        logger.error(f"Error during announcement counter reconciliation: {error}")


async def _giveaway_lifecycle_tick() -> None:
    try:
        await sync_giveaway_lifecycle_statuses()
        await auto_draw_ended_giveaways()
        await send_winner_claim_reminders()
        await expire_overdue_winner_claims()
    except Exception as error:
        logger.error(f"Error during giveaway lifecycle tick: {error}")


async def _marketplace_escrow_tick() -> None:
    try:
        await send_escrow_deadline_reminders()
        await auto_release_overdue_orders()
    except Exception as error:
        logger.error(f"Error during marketplace 10h auto-release tick: {error}")


async def _daily_streak_reminder_tick() -> None:
    try:
        await send_daily_streak_reminders()
    except Exception as error:
        logger.error(f"Error during daily bonus streak reminder tick: {error}")


def start_jobs() -> None:
    """Called after the DB connection is established, so importing app modules
    (e.g. in tests) never starts background jobs."""
    global scheduler

    scheduler = AsyncIOScheduler()
    scheduler.add_job(_cleanup_tick, CronTrigger.from_crontab("* * * * *"))
    # Run soft-deleted accounts purge daily at midnight
    scheduler.add_job(_purge_soft_deleted_tick, CronTrigger.from_crontab("0 0 * * *"))
    # Run S3 media retention cleanup daily at 03:00 UTC
    scheduler.add_job(_s3_retention_tick, CronTrigger.from_crontab("0 3 * * *"))
    # Run stale top-up expiry + wallet/ledger reconciliation daily at 02:00 UTC
    scheduler.add_job(_coin_reconciliation_tick, CronTrigger.from_crontab("0 2 * * *"))
    # Reconcile announcement read/ack counters every 30 minutes
    scheduler.add_job(
        _announcement_reconciliation_tick, CronTrigger.from_crontab("*/30 * * * *")
    )
    # Transition scheduled/active/ended giveaways, auto-draw ended winners, and expire 72h claims
    scheduler.add_job(
        _giveaway_lifecycle_tick, IntervalTrigger(seconds=15)
    )
    # Release escrow coins automatically 10h after seller delivery if buyer has not responded
    scheduler.add_job(
        _marketplace_escrow_tick, IntervalTrigger(minutes=2)
    )
    # Evening Daily Bonus streak-at-risk reminder (21:00 Asia/Dhaka)
    scheduler.add_job(
        _daily_streak_reminder_tick,
        CronTrigger(hour=21, minute=0, timezone="Asia/Dhaka"),
    )
    scheduler.start()

    logger.info(
        "Background jobs started (OTP cleanup + soft delete purge + S3 media retention)"
    )


def stop_jobs() -> None:
    global scheduler

    if scheduler is not None:
        scheduler.shutdown(wait=False)
        scheduler = None
