from __future__ import annotations

from fastapi import APIRouter, Depends

from src.app.middleware.auth import auth
from src.app.middleware.validate_request import validate_request
from src.app.module.announcement.announcement_controller import (
    AnnouncementController,
)
from src.app.module.announcement.announcement_validation import (
    AnnouncementValidation,
)
from src.config import config

user_only = [Depends(auth(config.auth_level.user))]
admin_only = [Depends(auth(config.auth_level.admin))]

# Mounted at /api/v1/announcements
api_router = APIRouter()
api_router.add_api_route(
    "/",
    AnnouncementController.list_my_announcements,
    methods=["GET"],
    dependencies=user_only,
    summary="List active targeted announcements with read and acknowledgement status",
)
api_router.add_api_route(
    "/summary",
    AnnouncementController.get_my_summary,
    methods=["GET"],
    dependencies=user_only,
    summary="Get unread, pending acknowledgement, and critical blocking counts",
)
api_router.add_api_route(
    "/blocking",
    AnnouncementController.get_blocking_queue,
    methods=["GET"],
    dependencies=user_only,
    summary="Get ordered queue of unacknowledged critical announcements",
)
api_router.add_api_route(
    "/{id}",
    AnnouncementController.get_my_announcement_detail,
    methods=["GET"],
    dependencies=user_only,
    summary="Get single targeted announcement detail (IDOR protected)",
)
api_router.add_api_route(
    "/{id}/read",
    AnnouncementController.mark_read,
    methods=["POST"],
    dependencies=user_only,
    summary="Mark announcement as read (idempotent first-write-wins)",
)
api_router.add_api_route(
    "/{id}/ack",
    AnnouncementController.acknowledge,
    methods=["POST"],
    dependencies=[
        *user_only,
        Depends(validate_request(AnnouncementValidation.acknowledge)),
    ],
    summary="Acknowledge announcement version (idempotent, version-verified)",
)

# Mounted at /api/v1/admin/announcements
admin_router = APIRouter()
admin_router.add_api_route(
    "/",
    AnnouncementController.admin_list_announcements,
    methods=["GET"],
    dependencies=admin_only,
    summary="List announcements for admin dashboard with analytics",
)
admin_router.add_api_route(
    "/users/search",
    AnnouncementController.admin_search_users,
    methods=["GET"],
    dependencies=admin_only,
    summary="Search active users for custom announcement targeting",
)
admin_router.add_api_route(
    "/estimate-audience",
    AnnouncementController.admin_estimate_audience,
    methods=["POST"],
    dependencies=[
        *admin_only,
        Depends(validate_request(AnnouncementValidation.estimate_audience)),
    ],
    summary="Estimate active targeted audience count before publish",
)
admin_router.add_api_route(
    "/kill-switch",
    AnnouncementController.admin_get_kill_switch,
    methods=["GET"],
    dependencies=admin_only,
    summary="Get critical blocking enforcement kill-switch status",
)
admin_router.add_api_route(
    "/kill-switch",
    AnnouncementController.admin_set_kill_switch,
    methods=["PATCH"],
    dependencies=[
        *admin_only,
        Depends(validate_request(AnnouncementValidation.toggle_kill_switch)),
    ],
    summary="Toggle critical blocking enforcement kill-switch",
)
admin_router.add_api_route(
    "/",
    AnnouncementController.admin_create_announcement,
    methods=["POST"],
    dependencies=[
        *admin_only,
        Depends(validate_request(AnnouncementValidation.create_announcement)),
    ],
    summary="Create a draft or publish an announcement",
)
admin_router.add_api_route(
    "/{id}",
    AnnouncementController.admin_get_announcement_detail,
    methods=["GET"],
    dependencies=admin_only,
    summary="Get admin announcement detail, version snapshots, and analytics",
)
admin_router.add_api_route(
    "/{id}",
    AnnouncementController.admin_update_announcement,
    methods=["PATCH"],
    dependencies=[
        *admin_only,
        Depends(validate_request(AnnouncementValidation.update_announcement)),
    ],
    summary="Update announcement (with optional version bump / re-acknowledgement)",
)
admin_router.add_api_route(
    "/{id}/publish",
    AnnouncementController.admin_publish_announcement,
    methods=["POST"],
    dependencies=admin_only,
    summary="Publish a draft or archived announcement",
)
admin_router.add_api_route(
    "/{id}/archive",
    AnnouncementController.admin_archive_announcement,
    methods=["POST"],
    dependencies=admin_only,
    summary="Archive or recall a published announcement",
)
admin_router.add_api_route(
    "/{id}/restore",
    AnnouncementController.admin_restore_announcement,
    methods=["POST"],
    dependencies=admin_only,
    summary="Restore a soft-deleted or archived announcement to draft",
)
admin_router.add_api_route(
    "/{id}",
    AnnouncementController.admin_soft_delete_announcement,
    methods=["DELETE"],
    dependencies=admin_only,
    summary="Soft-delete an announcement",
)
admin_router.add_api_route(
    "/{id}/acknowledgements",
    AnnouncementController.admin_get_acknowledgements,
    methods=["GET"],
    dependencies=admin_only,
    summary="Get paginated user read and acknowledgement records",
)
admin_router.add_api_route(
    "/{id}/remind",
    AnnouncementController.admin_send_reminder,
    methods=["POST"],
    dependencies=admin_only,
    summary="Send throttled batch reminders to pending users (cooldown enforced)",
)
