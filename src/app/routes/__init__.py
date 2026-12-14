from typing import Any

from fastapi import APIRouter

from src.app.module.admin.admin_routes import router as admin_routes
from src.app.module.announcement.announcement_routes import (
    admin_router as announcement_admin_routes,
)
from src.app.module.announcement.announcement_routes import (
    api_router as announcement_routes,
)
from src.app.module.auth.auth_routes import router as auth_routes
from src.app.module.chat.chat_routes import router as chat_routes
from src.app.module.feedback.feedback_routes import router as feedback_routes
from src.app.module.giveaway.giveaway_routes import (
    admin_router as giveaway_admin_routes,
)
from src.app.module.giveaway.giveaway_routes import (
    router as giveaway_routes,
)
from src.app.module.legal.legal_routes import (
    admin_router as legal_admin_routes,
)
from src.app.module.legal.legal_routes import (
    api_router as legal_routes,
)
from src.app.module.manage.manage_routes import router as manage_routes
from src.app.module.marketplace.marketplace_routes import (
    admin_router as marketplace_admin_routes,
)
from src.app.module.marketplace.marketplace_routes import (
    router as marketplace_routes,
)
from src.app.module.notification.notification_routes import (
    router as notification_routes,
)
from src.app.module.payment.payment_routes import router as payment_routes
from src.app.module.post.post_routes import router as post_routes
from src.app.module.referral.referral_routes import (
    admin_router as referral_admin_routes,
)
from src.app.module.referral.referral_routes import (
    router as referral_routes,
)
from src.app.module.release.release_routes import (
    admin_router as release_admin_routes,
)
from src.app.module.release.release_routes import (
    api_router as release_routes,
)
from src.app.module.review.review_routes import router as review_routes
from src.app.module.room.room_routes import router as room_routes
from src.app.module.subscription.subscription_routes import (
    router as subscription_routes,
)
from src.app.module.user.user_routes import router as user_routes
from src.app.module.wallet.wallet_routes import (
    admin_router as wallet_admin_routes,
)
from src.app.module.wallet.wallet_routes import (
    router as wallet_routes,
)

router = APIRouter(prefix="/api/v1")

module_routes: list[dict[str, Any]] = [
    {"path": "/auth", "route": auth_routes},
    {"path": "/user", "route": user_routes},
    {"path": "/admin/legal", "route": legal_admin_routes},
    {"path": "/admin/announcements", "route": announcement_admin_routes},
    {"path": "/admin/coins", "route": wallet_admin_routes},
    {"path": "/admin/giveaways", "route": giveaway_admin_routes},
    {"path": "/admin/rewards", "route": referral_admin_routes},
    {"path": "/admin/releases", "route": release_admin_routes},
    {"path": "/admin/marketplace", "route": marketplace_admin_routes},
    {"path": "/admin", "route": admin_routes},
    {"path": "/marketplace", "route": marketplace_routes},
    {"path": "/app-version", "route": release_routes},
    {"path": "/announcements", "route": announcement_routes},
    {"path": "/giveaways", "route": giveaway_routes},
    {"path": "/rewards", "route": referral_routes},
    {"path": "/legal", "route": legal_routes},
    {"path": "/manage", "route": manage_routes},
    {"path": "/notification", "route": notification_routes},
    {"path": "/subscription", "route": subscription_routes},
    {"path": "/payment", "route": payment_routes},
    {"path": "/post", "route": post_routes},
    {"path": "/feedback", "route": feedback_routes},
    {"path": "/review", "route": review_routes},
    {"path": "/room", "route": room_routes},
    {"path": "/wallet", "route": wallet_routes},
    {"path": "/chat", "route": chat_routes},
]

for route in module_routes:
    router.include_router(route["route"], prefix=route["path"])
