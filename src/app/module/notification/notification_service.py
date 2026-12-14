import asyncio
from typing import Any

from bson import ObjectId

from src.app.module.notification.admin_notification_model import AdminNotification
from src.app.module.notification.notification_model import Notification
from src.builder.query_builder import QueryBuilder, QueryParams
from src.error.api_error import ApiError
from src.types.auth_types import AuthUserPayload
from src.util.base_document import utcnow
from src.util.enum import EnumUserRole
from src.util.http_status import status
from src.util.validate_fields import validate_fields


def _is_admin(role: str) -> bool:
    return role in (EnumUserRole.ADMIN, EnumUserRole.SUPER_ADMIN)


async def get_notification(
    user_data: AuthUserPayload, query: dict[str, Any]
) -> dict[str, Any]:
    """Retrieve a single notification and mark it as read."""
    role = user_data["role"]
    validate_fields(query, ["notificationId"])
    raw_id = str(query["notificationId"])
    if not ObjectId.is_valid(raw_id):
        raise ApiError(status.BAD_REQUEST, "Invalid notification ID")
    notification_oid = ObjectId(raw_id)

    if _is_admin(role):
        notification = (
            await AdminNotification.get_pymongo_collection().find_one_and_update(
                {"_id": notification_oid},
                {"$set": {"isRead": True, "readAt": utcnow(), "updatedAt": utcnow()}},
                return_document=True,
            )
        )
        if not notification:
            raise ApiError(status.NOT_FOUND, "Notification not found")
        return notification

    notification = await Notification.get_pymongo_collection().find_one_and_update(
        {"_id": notification_oid, "toId": ObjectId(str(user_data["userId"]))},
        {"$set": {"isRead": True, "readAt": utcnow(), "updatedAt": utcnow()}},
        return_document=True,
    )
    if not notification:
        raise ApiError(status.NOT_FOUND, "Notification not found")
    return notification


async def get_all_notifications(
    user_data: AuthUserPayload, query: QueryParams
) -> dict[str, Any]:
    """Admins read AdminNotification feed; regular users read their personal feed."""
    role = user_data["role"]
    user_id = user_data["userId"]

    user_scope_filter: dict[str, Any] = {}
    if not _is_admin(role):
        user_scope_filter["toId"] = ObjectId(str(user_id))

    base_filter: dict[str, Any] = dict(user_scope_filter)

    # Optional filter by type or isRead (strip handled keys so QueryBuilder.filter doesn't overwrite bool with str)
    if query.get("type"):
        base_filter["type"] = query["type"]
    if query.get("isRead") is not None:
        base_filter["isRead"] = str(query["isRead"]).lower() == "true"

    qb_query = {k: v for k, v in query.items() if k not in ("isRead", "type")}
    model = AdminNotification if _is_admin(role) else Notification

    notification_query = (
        QueryBuilder(model, base_filter, qb_query)
        .search(["title", "message"])
        .filter()
        .sort()
        .paginate()
        .fields()
    )

    # Compute unread count & distinct available types using indexes in parallel
    col = model.get_pymongo_collection()
    unread_filter = {**user_scope_filter, "isRead": False}
    notifications, meta, unread_count, raw_types = await asyncio.gather(
        notification_query.execute(),
        notification_query.count_total(),
        col.count_documents(unread_filter),
        col.distinct("type", user_scope_filter),
    )
    available_types = sorted({str(t).strip() for t in (raw_types or []) if t})

    return {
        "meta": {
            **(meta or {}),
            "unreadCount": unread_count,
            "availableTypes": available_types,
        },
        "notifications": notifications or [],
    }


async def get_unread_count(user_data: AuthUserPayload) -> dict[str, int]:
    """Returns unread and total notification counts for the active user."""
    role = user_data["role"]
    if _is_admin(role):
        col = AdminNotification.get_pymongo_collection()
        unread_count, total_count = await asyncio.gather(
            col.count_documents({"isRead": False}),
            col.count_documents({}),
        )
    else:
        col = Notification.get_pymongo_collection()
        user_oid = ObjectId(str(user_data["userId"]))
        unread_count, total_count = await asyncio.gather(
            col.count_documents({"toId": user_oid, "isRead": False}),
            col.count_documents({"toId": user_oid}),
        )
    return {"unreadCount": unread_count, "totalCount": total_count}


async def mark_as_read(
    user_data: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    """Mark a single, multiple, or all notifications as read."""
    role = user_data["role"]
    user_id = user_data["userId"]
    model = AdminNotification if _is_admin(role) else Notification

    filter_query: dict[str, Any] = {}
    if not _is_admin(role):
        filter_query["toId"] = ObjectId(str(user_id))

    if payload.get("markAll"):
        filter_query["isRead"] = False
    elif payload.get("notificationIds"):
        valid_oids: list[ObjectId] = []
        for nid in payload["notificationIds"]:
            if not ObjectId.is_valid(str(nid)):
                raise ApiError(status.BAD_REQUEST, "Invalid notification ID")
            valid_oids.append(ObjectId(str(nid)))
        filter_query["_id"] = {"$in": valid_oids}
    elif payload.get("notificationId"):
        raw_id = str(payload["notificationId"])
        if not ObjectId.is_valid(raw_id):
            raise ApiError(status.BAD_REQUEST, "Invalid notification ID")
        filter_query["_id"] = ObjectId(raw_id)

    result = await model.get_pymongo_collection().update_many(
        filter_query,
        {
            "$set": {
                "isRead": True,
                "readAt": utcnow(),
                "updatedAt": utcnow(),
            }
        },
    )

    return {
        "matchedCount": result.matched_count,
        "modifiedCount": result.modified_count,
    }


async def update_as_read_unread(
    user_data: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    """Legacy backward-compatible toggle for marking all read/unread."""
    role = user_data["role"]
    is_read = bool(payload.get("isRead", True))
    model = AdminNotification if _is_admin(role) else Notification

    filter_query: dict[str, Any] = {}
    if not _is_admin(role):
        filter_query["toId"] = ObjectId(str(user_data["userId"]))

    update_doc: dict[str, Any] = {
        "isRead": is_read,
        "updatedAt": utcnow(),
    }
    if is_read:
        update_doc["readAt"] = utcnow()

    result = await model.get_pymongo_collection().update_many(
        filter_query, {"$set": update_doc}
    )

    return {
        "acknowledged": result.acknowledged,
        "matchedCount": result.matched_count,
        "modifiedCount": result.modified_count,
    }


async def delete_notification(
    user_data: AuthUserPayload, payload: dict[str, Any]
) -> dict[str, Any]:
    """Delete a specific notification belonging to the active user."""
    role = user_data["role"]
    validate_fields(payload, ["notificationId"])
    raw_id = str(payload["notificationId"])
    if not ObjectId.is_valid(raw_id):
        raise ApiError(status.BAD_REQUEST, "Invalid notification ID")

    model = AdminNotification if _is_admin(role) else Notification
    query: dict[str, Any] = {"_id": ObjectId(raw_id)}
    if not _is_admin(role):
        query["toId"] = ObjectId(str(user_data["userId"]))

    result = await model.get_pymongo_collection().find_one_and_delete(query)
    if not result:
        raise ApiError(status.NOT_FOUND, "Notification not found")
    return result


async def clear_all_notifications(user_data: AuthUserPayload) -> dict[str, int]:
    """Clear all notifications for the active user."""
    role = user_data["role"]
    model = AdminNotification if _is_admin(role) else Notification

    query: dict[str, Any] = {}
    if not _is_admin(role):
        query["toId"] = ObjectId(str(user_data["userId"]))

    result = await model.get_pymongo_collection().delete_many(query)
    return {"deletedCount": result.deleted_count}


class NotificationService:
    get_notification = staticmethod(get_notification)
    get_all_notifications = staticmethod(get_all_notifications)
    get_unread_count = staticmethod(get_unread_count)
    mark_as_read = staticmethod(mark_as_read)
    update_as_read_unread = staticmethod(update_as_read_unread)
    delete_notification = staticmethod(delete_notification)
    clear_all_notifications = staticmethod(clear_all_notifications)
