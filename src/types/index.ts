export interface ApiResponse<T = unknown> {
  statusCode: number;
  success: boolean;
  message: string;
  data: T;
  meta?: {
    page?: number;
    limit?: number;
    total?: number;
    totalPage?: number;
  };
}

export type AccountStatus = "ACTIVE" | "BANNED" | "SUSPENDED" | "UNAPPROVED";
export type UserRole = "USER" | "DRIVER" | "ADMIN" | "SUPER_ADMIN";

export interface AuthSessionData {
  accessToken: string;
  refreshToken?: string;
  sessionId?: string;
  requiresReconsent?: boolean;
  latestTermsVersion?: string;
  latestPrivacyVersion?: string;
}

export interface AdminProfile {
  _id?: string;
  name?: string;
  email: string;
  phoneNumber?: string;
  address?: string;
  profile_image?: string;
  authId?: {
    _id?: string;
    name?: string;
    email?: string;
    role?: UserRole;
  };
}

export interface AdminOverviewStats {
  users: {
    total: number;
    active: number;
    verified: number;
    blocked: number;
    newToday: number;
    newThisMonth: number;
  };
  subscriptions: {
    total: number;
    active: number;
    canceled: number;
    expired: number;
    billingIssues: number;
    churnRatePercent: number;
  };
  engagement: {
    totalChats: number;
    totalMessages: number;
    messagesToday: number;
  };
  supportAndQuality: {
    pendingFeedbacks: number;
    resolvedFeedbacks: number;
    totalFeedbacks: number;
    unrepliedInquiries: number;
    totalInquiries: number;
    averageRating: number;
    totalReviews: number;
  };
  unreadAdminNotifications: number;
  posts?: {
    total: number;
    today: number;
    reported: number;
  };
  generatedAt: string;
}

export interface AdminChartsStats {
  year: number;
  monthlyGrowth: Array<{
    month: string;
    monthNumber: number;
    users: number;
    subscriptions: number;
  }>;
  recentMessageTrend: Array<{
    date: string;
    count: number;
  }>;
  generatedAt: string;
}

export interface AdminBreakdownsStats {
  usersByRole: Array<{ role: string; count: number }>;
  usersByAuthProvider: Array<{ provider: string; count: number }>;
  subscriptionsByStore: Array<{ store: string; count: number }>;
  ratingsDistribution: Array<{ stars: number; count: number }>;
  feedbacksByStatus: Array<{ status: string; count: number }>;
  generatedAt: string;
}

export interface HealthStatus {
  status: string;
  uptime: number;
  components: {
    database?: { status: string; latency_ms?: number };
    redis?: { status: string; latency_ms?: number };
  };
}

export interface AdminUserRecord {
  authId: string;
  profileId: string | null;
  name: string | null;
  email: string;
  role: UserRole;
  status: AccountStatus | string;
  isBlocked: boolean;
  isActive: boolean;
  isVerified?: boolean;
  profile_image?: string | null;
  playStyle?: string | null;
  favoriteFormation?: string | null;
  isOnline?: boolean;
  postCount?: number;
  createdAt?: string;
}

export interface AdminUserDetailRecord extends AdminUserRecord {
  game_plan_image?: string | null;
  phoneNumber?: string | null;
  gender?: string | null;
  dateOfBirth?: string | null;
  favoritePlayer?: string | null;
  profileCompleted?: boolean;
  address?: string | null;
  authProvider?: string | null;
  failedLoginAttempts?: number;
  lockUntil?: string | null;
  bannedAt?: string | null;
  banReason?: string | null;
  banExpiresAt?: string | null;
  unapprovedAt?: string | null;
  bannedBy?: {
    authId: string;
    name?: string | null;
    email?: string | null;
  } | null;
  updatedAt?: string;
}

export interface ManageStatusPayload {
  action: "BAN" | "UNBAN" | "SUSPEND" | "UNAPPROVE" | "ACTIVE";
  reason?: string;
  internal_note?: string;
  duration_hours?: number;
  revoke_sessions: boolean;
  notify_user: boolean;
}

export interface AuditLogEntry {
  _id: string;
  action: string;
  performedBy: string;
  targetAuthId: string;
  targetUserId?: string;
  previousStatus?: string;
  newStatus?: string;
  reason?: string;
  internalNote?: string;
  ip?: string;
  createdAt: string;
}

export interface FeedbackItem {
  _id: string;
  user?: string;
  authId?: string;
  name?: string;
  authorName?: string;
  email?: string;
  category?: string;
  subject?: string;
  feedback?: string;
  description?: string;
  message?: string;
  followUpAnswers?: Array<{ question: string; answer: string }>;
  visibility?: "public" | "private";
  imageUrl?: string | null;
  voteCount?: number;
  reply?: string;
  status?: "PENDING" | "PLANNED" | "IN_PROGRESS" | "RESOLVED" | "CLOSED" | string;
  appVersion?: string | null;
  platform?: string | null;
  createdAt?: string;
  updatedAt?: string;
}

export type LegalDocType = "terms_and_conditions" | "privacy_policy";

export interface LegalDocumentData {
  _id?: string;
  doc_type: LegalDocType;
  title: string;
  version: string;
  effective_date: string;
  content: string;
  requires_reconsent: boolean;
  is_active?: boolean;
  updated_at?: string;
  updated_by?: string;
}

export interface LegalBundleData {
  terms_and_conditions: LegalDocumentData;
  privacy_policy: LegalDocumentData;
}

export interface PublishLegalPayload {
  title?: string;
  version: string;
  content: string;
  requires_reconsent: boolean;
}

export interface AdminPostAuthor {
  authId: string;
  userId: string;
  name: string;
  profile_image?: string | null;
  playStyle?: string | null;
  favoriteFormation?: string | null;
}

export interface AdminPostRecord {
  _id: string;
  authorId: string;
  author: AdminPostAuthor;
  headline?: string | null;
  body: string;
  tags: string[];
  photos: string[];
  reportCount?: number;
  reports?: Array<{
    _id: string;
    reason: string;
    details?: string | null;
    reporterName: string;
    createdAt: string;
  }>;
  isDeleted?: boolean;
  deletedAt?: string | null;
  createdAt: string;
  updatedAt?: string;
}

export type TopUpStatus = "PENDING" | "APPROVED" | "REJECTED" | "EXPIRED";
export type WithdrawStatus = "PENDING" | "APPROVED" | "REJECTED" | "CANCELLED";
export type WithdrawMode = "auto" | "enabled" | "paused";
export type WalletCurrency = "COIN" | "SPARKS";
export type GiveawayCurrencyMode = "sparks_and_coin" | "coin_only";

export interface TopUpRequestRecord {
  _id: string;
  userId: string;
  authId: string;
  userName?: string | null;
  userEmail?: string | null;
  senderNumber: string;
  trxId: string;
  currency?: "COIN";
  amountBdt: number;
  bdtPerCoin?: number;
  coinsPerBdt?: number;
  requestedCoins: number;
  approvedCoins?: number | null;
  status: TopUpStatus;
  deviceId: string;
  ipAddress: string;
  adminNote?: string | null;
  reviewedBy?: string | null;
  reviewedAt?: string | null;
  reopenedBy?: string | null;
  reopenedAt?: string | null;
  expiresAt?: string | null;
  isCoinBanned?: boolean;
  createdAt: string;
  updatedAt?: string;
}

export interface WithdrawRequestRecord {
  _id: string;
  userId: string;
  authId: string;
  userName?: string | null;
  userEmail?: string | null;
  method: "bkash";
  currency?: "COIN";
  receiverNumber: string;
  requestedCoins: number;
  bdtPerCoin?: number;
  coinsPerBdt?: number;
  grossBdt: number;
  feePercent: number;
  feeBdt: number;
  netPayoutBdt: number;
  status: WithdrawStatus;
  payoutTrxId?: string | null;
  deviceId: string;
  ipAddress: string;
  adminNote?: string | null;
  reviewedBy?: string | null;
  reviewedAt?: string | null;
  cancelledAt?: string | null;
  isCoinBanned?: boolean;
  walletFrozen?: boolean;
  coinBalance?: number;
  sparksBalance?: number;
  createdAt: string;
  updatedAt?: string;
}

export interface TopUpListMeta {
  page: number;
  limit: number;
  total: number;
  totalPage: number;
  pendingTotal: number;
  coinName: string;
  sparksName?: string;
  bdtPerCoin?: number;
  sparksPerCoin?: number;
  bkashNumber?: string;
}

export interface WithdrawListMeta {
  page: number;
  limit: number;
  total: number;
  totalPage: number;
  pendingTotal: number;
  coinName: string;
  sparksName?: string;
  bdtPerCoin?: number;
  withdrawMode?: WithdrawMode;
  isWithdrawOpen?: boolean;
  withdrawLaunchAt?: string;
}

export interface WalletConfigRecord {
  coinName: string;
  sparksName?: string;
  bdtPerCoin?: number;
  sparksPerCoin?: number;
  bkashNumber: string;
  minTopupBdt: number;
  maxTopupBdt: number;
  pendingExpiryHours: number;
  withdrawMode?: WithdrawMode;
  isWithdrawOpen?: boolean;
  withdrawLaunchAt?: string;
  minWithdrawBdt?: number;
  maxWithdrawBdt?: number;
  minWithdrawCoins?: number;
  maxWithdrawCoins?: number;
  withdrawFeePercent?: number;
  updatedAt?: string | null;
}

export interface CoinBanRecord {
  _id: string;
  authId: string;
  userId: string;
  userName?: string | null;
  userEmail?: string | null;
  deviceId?: string | null;
  reason: string;
  bannedUntil?: string | null;
  bannedBy: string;
  revokedAt?: string | null;
  revokedBy?: string | null;
  revokeNote?: string | null;
  createdAt: string;
}

export interface ReconciliationReport {
  checkedAt: string;
  walletsChecked: number;
  mismatchCount: number;
  mismatches: Array<{
    walletId: string;
    authId: string;
    coinBalance?: number;
    coinLedgerSum?: number;
    sparksBalance?: number;
    sparksLedgerSum?: number;
    coinDelta?: number;
    sparksDelta?: number;
    unfrozenNegative?: boolean;
  }>;
}

export type AnnouncementType = "announcement" | "notification" | "policy";
export type AnnouncementPriority = "low" | "medium" | "high" | "critical";
export type AnnouncementAudience = "all" | "custom";
export type AnnouncementStatus = "draft" | "published" | "archived";

export interface AnnouncementAnalyticsSummary {
  estimatedAudience: number;
  readCount: number;
  ackCount: number;
  pendingCount: number;
}

export interface AnnouncementVersionRecord {
  _id: string;
  announcement_id: string;
  version: number;
  title: string;
  content: string;
  content_hash: string;
  requires_reack: boolean;
  change_note?: string | null;
  createdAt: string;
}

export interface AnnouncementRecord {
  _id: string;
  title: string;
  content: string;
  content_hash: string;
  type: AnnouncementType;
  priority: AnnouncementPriority;
  requires_ack: boolean;
  audience: AnnouncementAudience;
  status: AnnouncementStatus;
  version: number;
  publish_at: string;
  expires_at?: string | null;
  published_at?: string | null;
  archived_at?: string | null;
  last_reminder_at?: string | null;
  isDeleted?: boolean;
  deletedAt?: string | null;
  createdAt: string;
  updatedAt?: string;
  targetRoles: string[];
  targetAuthIds: string[];
  analytics: AnnouncementAnalyticsSummary;
  versions?: AnnouncementVersionRecord[];
}

export interface AnnouncementAckRow {
  _id: string;
  announcement_id: string;
  auth_id: string;
  version: number;
  content_hash: string;
  read_at?: string | null;
  acknowledged_at?: string | null;
  ip_address?: string | null;
  user?: {
    _id: string;
    name: string;
    email: string;
    role: string;
  } | null;
}

export interface AnnouncementTargetUserOption {
  _id: string;
  name: string;
  email: string;
  role: string;
  profile_image?: string | null;
}

export interface CreateAnnouncementPayload {
  title: string;
  content: string;
  type: AnnouncementType;
  priority: AnnouncementPriority;
  requires_ack: boolean;
  audience: AnnouncementAudience;
  target_roles: string[];
  target_auth_ids: string[];
  publish_at?: string | null;
  expires_at?: string | null;
  publish_now: boolean;
}

export interface UpdateAnnouncementPayload {
  title?: string;
  content?: string;
  type?: AnnouncementType;
  priority?: AnnouncementPriority;
  requires_ack?: boolean;
  audience?: AnnouncementAudience;
  target_roles?: string[];
  target_auth_ids?: string[];
  publish_at?: string | null;
  expires_at?: string | null;
  clear_expires_at?: boolean;
  require_reack?: boolean;
  change_note?: string;
}

export type GiveawayStatus =
  | "draft"
  | "scheduled"
  | "active"
  | "ended"
  | "drawn"
  | "prize_delivered"
  | "cancelled";

export type WinnerStatus =
  | "pending_claim"
  | "claimed"
  | "prize_delivered"
  | "forfeited"
  | "revoked";

export interface GiveawayRecord {
  _id: string;
  title: string;
  description?: string | null;
  rules?: string | null;
  prizeSummary: string;
  efootballId?: string | null;
  gameplanScreenshot?: string | null;
  currencyMode?: GiveawayCurrencyMode;
  entryPriceSparks: number;
  entryPriceCoins?: number;
  maxEntriesPerUser?: number | null;
  maxEntriesPerRequest: number;
  winnerCount: number;
  requireVerifiedEmail: boolean;
  minAccountAgeHours: number;
  allowMultipleWinsPerUser: boolean;
  status: GiveawayStatus;
  startAt: string;
  endAt: string;
  drawnAt?: string | null;
  prizeDeliveredAt?: string | null;
  cancelledAt?: string | null;
  cancelReason?: string | null;
  totalEntries: number;
  uniqueParticipants: number;
  totalSparksSpent: number;
  totalCoinsSpent?: number;
  entriesFreezeHash?: string | null;
  createdAt: string;
  updatedAt?: string;
}

export interface GiveawayWinnerRecord {
  _id: string;
  giveawayId: string;
  rank: number;
  winningTicket: number;
  winnerAuthId: string;
  winnerUserId: string;
  winnerName?: string;
  winnerEmail?: string;
  winnerImage?: string | null;
  status: WinnerStatus;
  claimDeadlineAt: string;
  claimedAt?: string | null;
  submittedEfootballId?: string | null;
  deliveredAt?: string | null;
  revokedAt?: string | null;
  revokeReason?: string | null;
  notifSentAt?: string | null;
  emailStatus: "pending" | "sent" | "failed";
  emailError?: string | null;
  chatId?: string | null;
  chatMessageSentAt?: string | null;
  badgeAwardedAt?: string | null;
}

export interface GiveawayDetailResponse {
  giveaway: GiveawayRecord;
  winners: GiveawayWinnerRecord[];
  drawAudits: Array<{
    _id: string;
    attemptNumber: number;
    drawnAt: string;
    totalEligibleEntries: number;
    totalEligibleUsers: number;
    entriesFreezeHash: string;
    seedHex: string;
    notes?: string | null;
  }>;
  topParticipants: Array<{
    authId: string;
    name: string;
    email: string;
    entries: number;
    sparksSpent: number;
  }>;
}

export interface GiveawayEntryRecord {
  _id: string;
  giveawayId: string;
  authId: string;
  userName?: string;
  userEmail?: string;
  entryCount: number;
  pricePerEntrySnapshot: number;
  totalCostSparks: number;
  ticketStart: number;
  ticketEnd: number;
  userEfootballId?: string | null;
  deviceId?: string | null;
  ipAddress: string;
  isVoided: boolean;
  createdAt: string;
}

export interface GiveawayFraudFlags {
  sharedIps: Array<{ _id: string; userCount: number; totalEntries: number }>;
  sharedDevices: Array<{ _id: string; userCount: number; totalEntries: number }>;
}

export interface DailyBonusConfigRecord {
  _id?: string;
  isEnabled: boolean;
  timezone: string;
  maxStreakDay: number;
  capBehavior: "stay_at_max" | "cycle";
  dayRewards: number[];
  globalFreezeDates: string[];
}

export interface ReferralConfigRecord {
  _id?: string;
  isEnabled: boolean;
  campaignName: string;
  startAt?: string | null;
  endAt?: string | null;
  referrerRewardSparks: number;
  inviteeRewardSparks: number;
  requireFirstAction: "none" | "daily_claim" | "giveaway_entry" | "post_create";
  maxRewardedPerUserDaily: number;
  maxRewardedPerUserTotal: number;
  maxSignupsPerDevice: number;
  maxSignupsPerIpHourly: number;
  clawbackOnBan: boolean;
}

export interface PromoSparksConfigRecord {
  _id?: string;
  isEnabled: boolean;
  timezone: string;
  postCreateRewardSparks: number;
  maxPostRewardsPerDay: number;
  commentAuthorRewardSparks: number;
  commentPostOwnerRewardSparks: number;
  maxCommentRewardsPerDay: number;
  likePostOwnerRewardSparks: number;
  maxLikeRewardsPerDay: number;
  dailyCapSparks: number;
  maxRewardsPerPostLifetime: number;
  minPostChars: number;
  minCommentChars: number;
  commentCooldownSeconds: number;
  maxPairInteractionsDaily: number;
  blockSameDeviceOrIp: boolean;
  clawbackWindowHours: number;
}

export interface PromoSparksStatsRecord {
  dateStr: string;
  creditedEventsToday: number;
  creditedSparksToday: number;
  clawedBackToday: number;
}

export interface PromoSparksAdminData {
  config: PromoSparksConfigRecord;
  stats: PromoSparksStatsRecord;
}

export interface ReferralRecord {
  _id: string;
  referrerAuthId: string;
  inviteeAuthId: string;
  referrerName?: string;
  referrerEmail?: string;
  inviteeName?: string;
  inviteeEmail?: string;
  referralCodeUsed: string;
  status: "pending" | "confirmed" | "rejected" | "clawed_back";
  referrerRewardSnapshot: number;
  inviteeRewardSnapshot: number;
  canonicalEmail: string;
  deviceId?: string | null;
  ipAddress: string;
  fraudFlags: string[];
  createdAt: string;
  confirmedAt?: string | null;
}

export interface BlockedDomainsSummary {
  builtinCount: number;
  builtinSample: string[];
  customDomains: Array<{
    _id: string;
    domain: string;
    source: string;
    createdAt?: string;
  }>;
}

export type AdminChatMessageStatus = "sending" | "sent" | "delivered" | "read";

export interface AdminChatParticipant {
  _id: string;
  authId?: string;
  name?: string;
  email?: string;
  profile_image?: string | null;
  isOnline?: boolean;
  lastSeenAt?: string | null;
}

export interface AdminChatMessageItem {
  _id: string;
  chatId: string;
  sender: string;
  receiver: string;
  message: string;
  photos?: string[];
  status?: AdminChatMessageStatus;
  deliveredAt?: string | null;
  readAt?: string | null;
  isRead: boolean;
  clientTempId?: string | null;
  createdAt: string;
}

export interface AdminChatListItem {
  _id: string;
  participants: AdminChatParticipant[];
  lastMessage?: AdminChatMessageItem | null;
  unreadCount?: number;
  updatedAt: string;
}

export interface AdminChatMessagesData {
  _id: string;
  participants: AdminChatParticipant[];
  messages: AdminChatMessageItem[];
  meta: {
    page: number;
    limit: number;
    total: number;
    totalPage: number;
  };
}

export interface AdminNotificationRecord {
  _id?: string;
  id?: string;
  title: string;
  message: string;
  type: string;
  data?: {
    type?: string;
    requestId?: string;
    trxId?: string;
    existingRequestId?: string;
    existingStatus?: string;
    [key: string]: unknown;
  };
  link?: string | null;
  image?: string | null;
  isRead: boolean;
  readAt?: string | null;
  createdAt: string;
}

export interface AdminNotificationListMeta {
  page: number;
  limit: number;
  total: number;
  totalPage: number;
  unreadCount: number;
}

export type ReleasePlatform = "android" | "ios";

export interface AppReleaseRecord {
  _id: string;
  platform: ReleasePlatform;
  versionCode: number;
  versionName: string;
  objectKey: string;
  downloadUrl: string;
  fileSize: number;
  sha256: string;
  changelog: string;
  forceUpdate: boolean;
  isActive: boolean;
  createdAt: string;
  updatedAt: string;
}

export interface CreateReleaseUploadUrlPayload {
  platform: ReleasePlatform;
  versionCode: number;
  versionName: string;
  fileName: string;
  fileSize: number;
  contentType: string;
}

export interface CreateReleaseUploadUrlData {
  uploadUrl: string;
  objectKey: string;
  publicUrl: string;
  expiresIn: number;
  requiredHeaders: Record<string, string>;
}

export interface CreateReleasePayload {
  platform: ReleasePlatform;
  versionCode: number;
  versionName: string;
  objectKey: string;
  sha256: string;
  fileSize: number;
  changelog: string;
  forceUpdate: boolean;
  isActive: boolean;
}

export interface UpdateReleasePayload {
  versionName?: string;
  changelog?: string;
  forceUpdate?: boolean;
  isActive?: boolean;
}

export interface AdminMarketplaceParticipant {
  authId: string;
  userId: string;
  name: string;
  email?: string;
  profile_image?: string | null;
}

export interface AdminMarketplaceOrder {
  _id: string;
  listingId: string;
  threadId: string;
  amountCoins: number;
  status:
    | "ESCROW_HELD"
    | "DELIVERED_PENDING_CONFIRMATION"
    | "DISPUTED"
    | "COMPLETED"
    | "AUTO_RELEASED"
    | "REFUNDED"
    | "SPLIT_RESOLVED";
  acceptedAt: string;
  deliveredAt?: string | null;
  autoReleaseAt?: string | null;
  autoReleasePaused: boolean;
  disputeReason?: string | null;
  resolutionNote?: string | null;
  buyerPayoutCoins: number;
  sellerPayoutCoins: number;
  buyerCompensationCoins: number;
  sellerCompensationCoins: number;
  compensationCurrency: "COIN" | "SPARKS";
}

export interface AdminMarketplaceThread {
  _id: string;
  listingId: string;
  listingTitle: string;
  listingImage: string;
  listingPriceType: "FIXED" | "NEGOTIABLE";
  listingPriceCoins: number;
  sellerAuthId: string;
  buyerAuthId: string;
  adminEscalated: boolean;
  escalatedAt?: string | null;
  escalationReason?: string | null;
  lastMessageText: string;
  lastMessageAt?: string | null;
  unreadByAdmin: number;
  status: "OPEN" | "COMPLETED" | "CLOSED";
  seller?: AdminMarketplaceParticipant | null;
  buyer?: AdminMarketplaceParticipant | null;
  activeOrder?: AdminMarketplaceOrder | null;
}

export interface AdminMarketplaceMessage {
  _id: string;
  threadId: string;
  senderAuthId: string;
  senderRole: "BUYER" | "SELLER" | "ADMIN" | "SYSTEM";
  senderName: string;
  messageType: "TEXT" | "OFFER" | "SYSTEM" | "DELIVERY" | "DISPUTE" | "ADMIN_ACTION";
  body: string;
  photos: string[];
  mentionsAdmin: boolean;
  createdAt: string;
}

export interface AdminMarketplaceThreadDetail {
  thread: AdminMarketplaceThread;
  activeOrder: AdminMarketplaceOrder | null;
  messages: AdminMarketplaceMessage[];
  meta: { limit: number; hasMore: boolean; nextBefore?: string | null };
}

export interface AdminResolveOrderPayload {
  mode: "FULL_SELLER" | "FULL_BUYER" | "RATIO_SPLIT";
  buyerPercent?: number;
  buyerCompensation?: number;
  sellerCompensation?: number;
  compensationCurrency?: "COIN" | "SPARKS";
  resolutionNote: string;
  relistListing?: boolean;
}

export type InfraHealthLevel = "healthy" | "warning" | "critical" | "error" | "disabled";

export interface Ec2HealthMetrics {
  status: InfraHealthLevel;
  hostname: string;
  os: string;
  arch: string;
  environment: string;
  uptimeSeconds: number | null;
  cpu: {
    cores: number;
    load1m: number;
    load5m: number;
    load15m: number;
    usedPercent: number;
    freePercent: number;
  };
  memory: {
    totalBytes: number;
    usedBytes: number;
    availableBytes: number;
    usedPercent: number;
    freePercent: number;
  };
  swap: {
    totalBytes: number;
    usedBytes: number;
    freeBytes: number;
    usedPercent: number;
  };
  disk: {
    mount: string;
    totalBytes: number;
    usedBytes: number;
    freeBytes: number;
    usedPercent: number;
    freePercent: number;
  };
  process: {
    pid: number;
    rssBytes: number;
  };
  checkedAt: string;
}

export interface ThirdPartyQuotaProvider {
  key: string;
  name: string;
  category: string;
  plan: string;
  endpoint?: string;
  status: InfraHealthLevel;
  latencyMs?: number;
  usedBytes?: number;
  limitBytes?: number;
  freeBytes?: number;
  usedValue?: number;
  limitValue?: number;
  freeValue?: number;
  unit?: string;
  usedPercent?: number;
  freePercent?: number;
  error?: string;
  details?: Record<string, string | number | boolean | null | undefined>;
}

export interface InactiveIntegrationItem {
  key: string;
  name: string;
  category: string;
  reason: string;
}

export interface InfrastructureHealthData {
  ec2: Ec2HealthMetrics;
  providers: ThirdPartyQuotaProvider[];
  inactiveServices: InactiveIntegrationItem[];
  cacheTtlSeconds: number;
  cachedAt: string | null;
}
