import sys
from datetime import UTC, datetime

from beanie import init_beanie
from pymongo import AsyncMongoClient

from src.app.module.admin.admin_model import Admin
from src.app.module.admin.audit_log_model import AuditLog
from src.app.module.announcement.announcement_model import (
    Announcement,
    AnnouncementAcknowledgement,
    AnnouncementTarget,
    AnnouncementVersion,
)
from src.app.module.auth.auth_model import Auth
from src.app.module.auth.session_model import Session
from src.app.module.chat.chat_model import Chat
from src.app.module.chat.message_model import Message
from src.app.module.feedback.feedback_model import Feedback, FeedbackVote
from src.app.module.giveaway.giveaway_model import (
    Giveaway,
    GiveawayDrawAudit,
    GiveawayEntry,
    GiveawayWinner,
)
from src.app.module.legal.legal_model import LegalDocument, UserConsentLog
from src.app.module.manage.manage_model import (
    FAQ,
    AboutUs,
    ContactUs,
    PrivacyPolicy,
    TermsConditions,
)
from src.app.module.marketplace.marketplace_model import (
    MarketplaceListing,
    MarketplaceMessage,
    MarketplaceOffer,
    MarketplaceOrder,
    MarketplaceReview,
    MarketplaceThread,
)
from src.app.module.notification.admin_notification_model import AdminNotification
from src.app.module.notification.notification_model import Notification
from src.app.module.payment.payment_model import Payment
from src.app.module.post.post_interaction_model import (
    PostComment,
    PostCommentReaction,
    PostLike,
)
from src.app.module.post.post_model import Post
from src.app.module.post.post_report_model import PostReport
from src.app.module.referral.daily_bonus_model import (
    DailyBonusClaim,
    DailyBonusConfig,
    DailyBonusState,
)
from src.app.module.referral.promo_sparks_model import (
    PromoRewardEvent,
    PromoSparksConfig,
)
from src.app.module.referral.referral_model import (
    DisposableEmailDomain,
    Referral,
    ReferralConfig,
)
from src.app.module.release.release_model import AppRelease
from src.app.module.review.review_model import Review
from src.app.module.room.room_model import MatchRoom, RoomCopy
from src.app.module.subscription.subscription_model import Subscription
from src.app.module.user.user_model import User
from src.app.module.user.user_social_model import UserBlock, UserFollow
from src.app.module.wallet.wallet_model import (
    CoinBan,
    CoinLedger,
    TopUpRequest,
    Wallet,
    WalletConfig,
    WithdrawRequest,
)
from src.config import config

DOCUMENT_MODELS = [
    Auth,
    Session,
    User,
    UserFollow,
    UserBlock,
    Admin,
    AuditLog,
    Announcement,
    AnnouncementVersion,
    AnnouncementTarget,
    AnnouncementAcknowledgement,
    TermsConditions,
    PrivacyPolicy,
    FAQ,
    AboutUs,
    ContactUs,
    Feedback,
    FeedbackVote,
    LegalDocument,
    UserConsentLog,
    Review,
    Notification,
    AdminNotification,
    Subscription,
    Payment,
    Post,
    PostLike,
    PostComment,
    PostCommentReaction,
    PostReport,
    MatchRoom,
    RoomCopy,
    Wallet,
    WalletConfig,
    TopUpRequest,
    WithdrawRequest,
    CoinLedger,
    CoinBan,
    Chat,
    Message,
    Giveaway,
    GiveawayEntry,
    GiveawayDrawAudit,
    GiveawayWinner,
    ReferralConfig,
    DisposableEmailDomain,
    Referral,
    DailyBonusConfig,
    DailyBonusState,
    DailyBonusClaim,
    PromoSparksConfig,
    PromoRewardEvent,
    AppRelease,
    MarketplaceListing,
    MarketplaceThread,
    MarketplaceMessage,
    MarketplaceOffer,
    MarketplaceOrder,
    MarketplaceReview,
]

client: AsyncMongoClient | None = None


async def connect_db() -> None:
    global client
    if client is not None:
        return
    try:
        client = AsyncMongoClient(
            config.database_url,
            tz_aware=True,
            tzinfo=UTC,
            maxPoolSize=100,
            minPoolSize=1,
            maxIdleTimeMS=300000,
            connectTimeoutMS=10000,
            serverSelectionTimeoutMS=15000,
            retryReads=True,
            retryWrites=True,
        )
        db = (
            client[config.database_name]
            if config.database_name
            else client.get_default_database()
        )
        # Drop legacy sparse-unique referralCode index so Beanie builds the partial unique index cleanly
        if "auths" in await db.list_collection_names():
            auth_indexes = await db["auths"].index_information()
            ref_idx = auth_indexes.get("referralCode_1")
            if ref_idx and "partialFilterExpression" not in ref_idx:
                await db["auths"].drop_index("referralCode_1")
        await init_beanie(database=db, document_models=DOCUMENT_MODELS)
        print(
            f"DB connection successful! [{db.name}] at {datetime.now().strftime('%c')}"
        )
    except Exception as err:
        print("DB Connection Error:", err, file=sys.stderr)
        sys.exit(1)


async def disconnect_db() -> None:
    global client
    if client is not None:
        await client.close()
        client = None


def is_db_up() -> bool:
    return client is not None


def get_mongo_client() -> AsyncMongoClient | None:
    return client
