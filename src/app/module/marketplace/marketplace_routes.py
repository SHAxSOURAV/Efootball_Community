from fastapi import APIRouter, Depends

from src.app.middleware.auth import auth
from src.app.middleware.validate_request import validate_request
from src.app.module.marketplace.marketplace_controller import MarketplaceController
from src.app.module.marketplace.marketplace_validation import MarketplaceValidation
from src.config import config

router = APIRouter()
admin_router = APIRouter()

# Protection rules & media signature
router.add_api_route(
    "/rules",
    MarketplaceController.get_protection_rules,
    methods=["GET"],
    summary="Get buyer and seller escrow protection rules",
)
router.add_api_route(
    "/upload-signature",
    MarketplaceController.get_upload_signature,
    methods=["POST"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Issue signed Cloudinary upload params for marketplace gameplan images",
)

# Listings & Search
router.add_api_route(
    "/listings",
    MarketplaceController.list_marketplace,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user, is_accessible=False))],
    summary="Search and list active Buy & Sell marketplace accounts",
)
router.add_api_route(
    "/listings/me",
    MarketplaceController.get_my_listings,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="List current user's marketplace listings",
)
router.add_api_route(
    "/listings",
    MarketplaceController.create_listing,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(MarketplaceValidation.create_listing)),
    ],
    summary="Create a new eFootball account listing",
)
router.add_api_route(
    "/listings/{listing_id}",
    MarketplaceController.get_listing_detail,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user, is_accessible=False))],
    summary="Get single listing details",
)
router.add_api_route(
    "/listings/{listing_id}",
    MarketplaceController.update_listing,
    methods=["PATCH"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(MarketplaceValidation.update_listing)),
    ],
    summary="Update or archive own active listing",
)

# Trade Chat Threads & Non-Deletable Messages
router.add_api_route(
    "/listings/{listing_id}/thread",
    MarketplaceController.start_or_get_thread,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(MarketplaceValidation.start_thread)),
    ],
    summary="Start or open trade conversation (enforces fixed-price coin gate)",
)
router.add_api_route(
    "/threads",
    MarketplaceController.list_my_threads,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="List buyer/seller trade conversations with cursor pagination",
)
router.add_api_route(
    "/threads/{thread_id}/messages",
    MarketplaceController.get_thread_messages,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Get immutable trade messages (accessible to buyer, seller, or admin if escalated)",
)
router.add_api_route(
    "/threads/{thread_id}/messages",
    MarketplaceController.send_trade_message,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(MarketplaceValidation.send_message)),
    ],
    summary="Send message or @admin escalation in trade chat",
)

# Offers & Escrow Lifecycle
router.add_api_route(
    "/threads/{thread_id}/offers",
    MarketplaceController.create_offer,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(MarketplaceValidation.create_offer)),
    ],
    summary="Seller sends a 10-multiplier COIN offer",
)
router.add_api_route(
    "/offers/{offer_id}",
    MarketplaceController.edit_offer,
    methods=["PATCH"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(MarketplaceValidation.edit_offer)),
    ],
    summary="Seller edits pending offer before buyer accepts",
)
router.add_api_route(
    "/offers/{offer_id}/accept",
    MarketplaceController.accept_offer,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(MarketplaceValidation.accept_offer)),
    ],
    summary="Buyer accepts offer and locks COIN in escrow",
)
router.add_api_route(
    "/orders/{order_id}/deliver",
    MarketplaceController.deliver_order,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(MarketplaceValidation.deliver_order)),
    ],
    summary="Seller marks account delivered (starts 10h confirmation timer)",
)
router.add_api_route(
    "/orders/{order_id}/confirm",
    MarketplaceController.confirm_order,
    methods=["POST"],
    dependencies=[Depends(auth(config.auth_level.user))],
    summary="Buyer confirms delivery and releases escrow COIN to seller",
)
router.add_api_route(
    "/orders/{order_id}/dispute",
    MarketplaceController.dispute_order,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(MarketplaceValidation.dispute_order)),
    ],
    summary="Open dispute, pause 10h auto-release, and escalate to admin",
)

# Lifetime Mutual Reviews
router.add_api_route(
    "/reviews/{target_auth_id}",
    MarketplaceController.get_user_reviews,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.user, is_accessible=False))],
    summary="Get marketplace reviews and eligibility for a user",
)
router.add_api_route(
    "/reviews/{target_auth_id}",
    MarketplaceController.upsert_review,
    methods=["PUT"],
    dependencies=[
        Depends(auth(config.auth_level.user)),
        Depends(validate_request(MarketplaceValidation.upsert_review)),
    ],
    summary="Create or edit lifetime marketplace review after a completed deal",
)

# Admin Endpoints
admin_router.add_api_route(
    "/threads",
    MarketplaceController.admin_list_threads,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.admin))],
    summary="List escalated/disputed trade conversations for admin dashboard",
)
admin_router.add_api_route(
    "/threads/{thread_id}/messages",
    MarketplaceController.get_thread_messages,
    methods=["GET"],
    dependencies=[Depends(auth(config.auth_level.admin))],
    summary="Admin reads full escalated trade chat history",
)
admin_router.add_api_route(
    "/threads/{thread_id}/messages",
    MarketplaceController.send_trade_message,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.admin)),
        Depends(validate_request(MarketplaceValidation.send_message)),
    ],
    summary="Admin sends message into escalated trade chat",
)
admin_router.add_api_route(
    "/orders/{order_id}/resolve",
    MarketplaceController.admin_resolve_order,
    methods=["POST"],
    dependencies=[
        Depends(auth(config.auth_level.admin)),
        Depends(validate_request(MarketplaceValidation.admin_resolve_order)),
    ],
    summary="Admin resolves escrow via full payout, ratio split, or compensation",
)
