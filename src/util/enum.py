class EnumUserRole:
    USER = "USER"
    DRIVER = "DRIVER"
    ADMIN = "ADMIN"
    SUPER_ADMIN = "SUPER_ADMIN"


class EnumPaymentStatus:
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELED = "canceled"
    REFUNDED = "refunded"
    UNPAID = "unpaid"


class EnumSubscriptionStatus:
    ACTIVE = "active"
    TRIAL = "trial"
    CANCELED = "canceled"
    EXPIRED = "expired"
    BILLING_ISSUE = "billing_issue"
    NONE = "none"


class EnumSubscriptionStore:
    APP_STORE = "APP_STORE"
    PLAY_STORE = "PLAY_STORE"
    STRIPE = "STRIPE"
    PROMOTIONAL = "PROMOTIONAL"
    AMAZON = "AMAZON"
    UNKNOWN = "UNKNOWN"


class EnumSocketEvent:
    CONNECTION = "connection"
    DISCONNECT = "disconnect"

    SOCKET_ERROR = "socket_error"
    ONLINE_STATUS = "online_status"
    PRESENCE_UPDATE = "presence-update"
    UPDATE_LOCATION = "update_location"

    START_CHAT = "start_chat"
    SEND_MESSAGE = "send_message"
    MESSAGES_DELIVERED = "messages-delivered"
    MESSAGES_SEEN = "messages-seen"
    NOTIFICATION = "notification"
    FORCE_LOGOUT = "force_logout"

    ROOM_CREATED = "room:created"
    ROOM_COPIED = "room:copied"
    ROOM_DELETED = "room:deleted"
    ANNOUNCEMENT_UPDATED = "announcement:updated"
    GIVEAWAY_UPDATED = "giveaway:updated"


class EnumNotificationType:
    SYSTEM = "system"
    CHAT = "chat"
    ROOM = "room"
    POST = "post"
    SOCIAL = "social"
    AUTH = "auth"
    SECURITY = "security"
    PAYMENT = "payment"
    PROMOTION = "promotion"
    ANNOUNCEMENT = "announcement"
    GIVEAWAY = "giveaway"
    REWARD = "reward"


class EnumLoginProvider:
    LOCAL = "local"
    GOOGLE = "google"
    APPLE = "apple"


class EnumUserAccountStatus:
    VERIFIED = "verified"
    UNVERIFIED = "unverified"


class EnumAccountStatus:
    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    UNAPPROVED = "UNAPPROVED"
    SUSPENDED = "SUSPENDED"
    BANNED = "BANNED"


class EnumAuditAction:
    USER_BAN = "USER_BAN"
    USER_UNBAN = "USER_UNBAN"
    USER_SUSPEND = "USER_SUSPEND"
    USER_UNAPPROVE = "USER_UNAPPROVE"
    USER_ACTIVATE = "USER_ACTIVATE"
    COIN_TOPUP_APPROVED = "COIN_TOPUP_APPROVED"
    COIN_TOPUP_REJECTED = "COIN_TOPUP_REJECTED"
    COIN_TOPUP_REOPENED = "COIN_TOPUP_REOPENED"
    COIN_TOPUP_REVERSED = "COIN_TOPUP_REVERSED"
    COIN_TOPUP_REASSIGNED = "COIN_TOPUP_REASSIGNED"
    COIN_ADJUSTMENT = "COIN_ADJUSTMENT"
    COIN_BAN = "COIN_BAN"
    COIN_UNBAN = "COIN_UNBAN"
    COIN_CONFIG_UPDATE = "COIN_CONFIG_UPDATE"
    COIN_CONFIG_UPDATE_FAILED = "COIN_CONFIG_UPDATE_FAILED"
    ANNOUNCEMENT_CREATE = "ANNOUNCEMENT_CREATE"
    ANNOUNCEMENT_UPDATE = "ANNOUNCEMENT_UPDATE"
    ANNOUNCEMENT_PUBLISH = "ANNOUNCEMENT_PUBLISH"
    ANNOUNCEMENT_ARCHIVE = "ANNOUNCEMENT_ARCHIVE"
    ANNOUNCEMENT_RESTORE = "ANNOUNCEMENT_RESTORE"
    ANNOUNCEMENT_DELETE = "ANNOUNCEMENT_DELETE"
    ANNOUNCEMENT_REMIND = "ANNOUNCEMENT_REMIND"
    ANNOUNCEMENT_KILL_SWITCH = "ANNOUNCEMENT_KILL_SWITCH"
    GIVEAWAY_CREATE = "GIVEAWAY_CREATE"
    GIVEAWAY_UPDATE = "GIVEAWAY_UPDATE"
    GIVEAWAY_PUBLISH = "GIVEAWAY_PUBLISH"
    GIVEAWAY_END = "GIVEAWAY_END"
    GIVEAWAY_CANCEL = "GIVEAWAY_CANCEL"
    GIVEAWAY_DRAW = "GIVEAWAY_DRAW"
    GIVEAWAY_PRIZE_DELIVERED = "GIVEAWAY_PRIZE_DELIVERED"
    GIVEAWAY_WINNER_REVOKED = "GIVEAWAY_WINNER_REVOKED"
    REFERRAL_CONFIG_UPDATE = "REFERRAL_CONFIG_UPDATE"
    REFERRAL_CONFIRMED = "REFERRAL_CONFIRMED"
    REFERRAL_CLAWBACK = "REFERRAL_CLAWBACK"
    REFERRAL_DOMAIN_UPDATE = "REFERRAL_DOMAIN_UPDATE"
    DAILY_BONUS_CONFIG_UPDATE = "DAILY_BONUS_CONFIG_UPDATE"
    DAILY_BONUS_STREAK_RESTORE = "DAILY_BONUS_STREAK_RESTORE"

