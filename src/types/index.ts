export * from "./marketplace";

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

export interface ApiErrorPayload {
  statusCode: number;
  success: false;
  message: string;
  code?: string;
  details?: {
    latestTermsVersion?: string;
    latestPrivacyVersion?: string;
    [key: string]: unknown;
  };
  errorMessages?: Array<{ path: string; message: string }>;
}

export type LegalDocType = "privacy_policy" | "terms_and_conditions";

export interface LegalDocumentData {
  doc_type: LegalDocType;
  title: string;
  content: string;
  version: string;
  effective_date: string;
  requires_reconsent?: boolean;
}

export interface LegalBundleData {
  terms_and_conditions: LegalDocumentData;
  privacy_policy: LegalDocumentData;
}

export interface AuthSessionData {
  accessToken: string;
  refreshToken?: string;
  sessionId?: string;
  isSoftDeleted?: boolean;
  requiresReconsent?: boolean;
  latestTermsVersion?: string;
  latestPrivacyVersion?: string;
}

export interface SignUpData {
  isActive: boolean;
  nextStep?: "VERIFY_OTP";
}

export interface User {
  id: string;
  name: string;
  email: string;
  role: "USER" | "DRIVER" | "ADMIN" | "SUPER_ADMIN";
  status: "ACTIVE" | "BLOCKED" | "SUSPENDED" | "INACTIVE";
  avatarUrl?: string;
  phone?: string;
  createdAt: string;
}

export interface ChatMessage {
  id: string;
  chatId: string;
  senderId: string;
  text: string;
  mediaUrl?: string;
  createdAt: string;
}

export type GenderOption = "MALE" | "FEMALE" | "OTHER" | "PREFER_NOT_TO_SAY";

export type PlayStyleOption =
  | "QUICK_COUNTER"
  | "POSSESSION_GAME"
  | "LONG_BALL_COUNTER"
  | "OUT_WIDE"
  | "LONG_BALL"
  | "OVERRIDE";

export interface UserProfileData {
  _id: string;
  name: string;
  email: string;
  profile_image?: string | null;
  game_plan_image?: string | null;
  phoneNumber?: string | null;
  gender?: GenderOption | null;
  dateOfBirth?: string | null;
  playStyle?: PlayStyleOption | null;
  favoritePlayer?: string | null;
  favoriteFormation?: string | null;
  profileCompleted?: boolean;
  winnerBadge?: string | null;
  authId?: {
    _id?: string;
    name?: string;
    email?: string;
    role?: string;
  };
}

export interface UpdateProfilePayload {
  name?: string;
  phoneNumber?: string;
  gender?: GenderOption;
  dateOfBirth?: string;
  playStyle?: PlayStyleOption;
  favoritePlayer?: string;
  favoriteFormation?: string;
  profile_image?: string;
  game_plan_image?: string;
}

export interface CloudinarySignatureData {
  configured: boolean;
  signature: string;
  timestamp: number;
  apiKey: string;
  cloudName: string;
  folder: string;
  uploadUrl: string;
  transformation?: string;
  maxFileSizeBytes: number;
}

export interface PostAuthor {
  authId: string;
  userId: string;
  name: string;
  profile_image?: string | null;
  playStyle?: PlayStyleOption | null;
  favoriteFormation?: string | null;
  winnerBadge?: string | null;
}

export interface PostItem {
  _id: string;
  authorId: string;
  author: PostAuthor;
  headline?: string | null;
  body: string;
  tags: string[];
  photos: string[];
  likeCount?: number;
  commentCount?: number;
  isLiked?: boolean;
  likedAt?: string;
  myLastComment?: MyLastCommentSummary;
  promoSparksEarned?: number;
  createdAt: string;
  updatedAt?: string;
}

export interface PostFeedMeta {
  page: number;
  limit: number;
  total: number;
  totalPage: number;
  nextCursor: string | null;
  hasMore: boolean;
}

export interface CursorMeta {
  limit: number;
  nextCursor: string | null;
  hasMore: boolean;
}

export interface CursorPaginatedResponse<T> {
  statusCode: number;
  success: boolean;
  message: string;
  data: T[];
  meta: CursorMeta;
}

export interface MyLastCommentSummary {
  _id: string;
  text: string;
  createdAt?: string;
  count: number;
}

export interface ActivitySummaryData {
  postsCount: number;
  followingCount: number;
  followersCount: number;
  likedPostsCount: number;
  commentedPostsCount: number;
}

export interface FollowNetworkUser {
  authId: string;
  name: string;
  profile_image?: string | null;
  playStyle?: PlayStyleOption | null;
  favoriteFormation?: string | null;
  followerCount: number;
  followingCount: number;
  isFollowing: boolean;
  followedAt?: string;
}

export interface CreatePostPayload {
  headline?: string;
  body: string;
  tags?: string[];
  photos?: string[];
}

export interface UpdatePostPayload {
  headline?: string | null;
  body?: string;
  tags?: string[];
  photos?: string[];
}

export type ReportReason =
  | "SPAM"
  | "HARASSMENT"
  | "INAPPROPRIATE"
  | "SCAM"
  | "OTHER";

export interface ReportPostPayload {
  reason: ReportReason;
  details?: string;
}

export type FeedMode = "for_you" | "latest";

export type CommentReactionType = "like" | "dislike";

export interface PostCommentItem {
  _id: string;
  postId: string;
  parentId?: string | null;
  replyToAuthId?: string | null;
  replyToName?: string | null;
  authorId: string;
  authorName: string;
  authorImage?: string | null;
  authorBadge?: string | null;
  text: string;
  replyCount: number;
  likeCount: number;
  dislikeCount: number;
  myReaction: CommentReactionType | null;
  promoSparksEarned?: number;
  createdAt: string;
}

export interface PublicPlayerProfile {
  authId: string;
  userId?: string;
  name: string;
  profile_image?: string | null;
  playStyle?: PlayStyleOption | null;
  favoriteFormation?: string | null;
  followerCount: number;
  followingCount: number;
  isOnline?: boolean;
  lastSeenAt?: string | null;
  winnerBadge?: string | null;
  isFollowing: boolean;
  isBlocked: boolean;
}

export type RoomType = "1v1" | "3v3";

export type PlayType = "golden_goal" | "standard";

export interface MatchRoomItem {
  _id: string;
  authorId: string;
  author: PostAuthor;
  roomId: string;
  roomType: RoomType;
  playType: PlayType;
  copyCount: number;
  isCopiedByMe?: boolean;
  expiresAt: string;
  createdAt: string;
  updatedAt: string;
}

export interface CreateRoomPayload {
  roomId: string;
  roomType: RoomType;
  playType: PlayType;
}

export type TopUpStatus = "PENDING" | "APPROVED" | "REJECTED" | "EXPIRED";
export type WithdrawStatus = "PENDING" | "APPROVED" | "REJECTED" | "CANCELLED";
export type WithdrawMode = "auto" | "enabled" | "paused";
export type WalletCurrency = "COIN" | "SPARKS";
export type GiveawayCurrencyMode = "sparks_and_coin" | "coin_only";

export type LedgerEntryType =
  | "TOPUP"
  | "SPEND"
  | "ADMIN_ADJUSTMENT"
  | "REVERSAL"
  | "GIVEAWAY_ENTRY"
  | "GIVEAWAY_REFUND"
  | "REFERRAL_REWARD"
  | "REFERRAL_CLAWBACK"
  | "DAILY_BONUS"
  | "WITHDRAW_REQUEST"
  | "WITHDRAW_REFUND"
  | "CURRENCY_MIGRATION"
  | "SEASON_RESET";

export interface WalletData {
  _id: string;
  coinBalance: number;
  sparksBalance: number;
  isFrozen: boolean;
  freezeReason?: string | null;
  updatedAt?: string;
}

export interface WalletConfig {
  coinName: string;
  sparksName: string;
  bdtPerCoin: number;
  sparksPerCoin: number;
  bkashNumber: string;
  minTopupBdt: number;
  maxTopupBdt: number;
  pendingExpiryHours: number;
  maxPendingRequests: number;
  withdrawMode?: WithdrawMode;
  isWithdrawOpen?: boolean;
  withdrawLaunchAt?: string;
  minWithdrawBdt?: number;
  maxWithdrawBdt?: number;
  minWithdrawCoins?: number;
  maxWithdrawCoins?: number;
  withdrawFeePercent?: number;
  maxPendingWithdrawRequests?: number;
}

export interface ActiveCoinBan {
  _id: string;
  reason: string;
  bannedUntil?: string | null;
  deviceBanned: boolean;
  createdAt: string;
}

export interface TopUpRequestItem {
  _id: string;
  senderNumber: string;
  trxId: string;
  currency?: "COIN";
  amountBdt: number;
  bdtPerCoin?: number;
  requestedCoins: number;
  approvedCoins?: number | null;
  status: TopUpStatus;
  adminNote?: string | null;
  expiresAt?: string | null;
  reviewedAt?: string | null;
  createdAt: string;
}

export interface WithdrawRequestItem {
  _id: string;
  method: "bkash";
  currency?: "COIN";
  receiverNumber: string;
  requestedCoins: number;
  bdtPerCoin?: number;
  grossBdt: number;
  feePercent: number;
  feeBdt: number;
  netPayoutBdt: number;
  status: WithdrawStatus;
  payoutTrxId?: string | null;
  adminNote?: string | null;
  reviewedAt?: string | null;
  cancelledAt?: string | null;
  createdAt: string;
}

export interface CoinLedgerItem {
  _id: string;
  currency?: WalletCurrency | "LEGACY";
  type: LedgerEntryType;
  amount: number;
  balanceAfter: number;
  referenceId: string;
  note?: string | null;
  createdAt: string;
}

export interface SparksEarningMethod {
  id:
    | "daily_bonus"
    | "referral"
    | "promo_post"
    | "promo_comment"
    | "promo_comment_received"
    | "promo_like_received"
    | string;
  title: string;
  badge: string;
  description: string;
  route: string;
  actionLabel: string;
}

export interface SparksEarningGuide {
  dailyPromoCapSparks: number;
  methods: SparksEarningMethod[];
}

export interface MyWalletPayload {
  wallet: WalletData;
  config: WalletConfig;
  activeBan: ActiveCoinBan | null;
  topupRequests: TopUpRequestItem[];
  withdrawRequests?: WithdrawRequestItem[];
  ledger: CoinLedgerItem[];
  sparksEarningGuide?: SparksEarningGuide;
}

export interface SubmitTopUpPayload {
  senderNumber: string;
  trxId: string;
  amountBdt: number;
  deviceId: string;
  idempotencyKey: string;
}

export interface SubmitWithdrawPayload {
  receiverNumber: string;
  amountCoins: number;
  deviceId: string;
  idempotencyKey: string;
}

export type AnnouncementType = "announcement" | "notification" | "policy";
export type AnnouncementPriority = "low" | "medium" | "high" | "critical";

export interface AnnouncementItem {
  _id: string;
  title: string;
  content: string;
  content_hash: string;
  type: AnnouncementType;
  priority: AnnouncementPriority;
  requires_ack: boolean;
  version: number;
  publish_at: string;
  expires_at?: string | null;
  isRead?: boolean;
  readAt?: string | null;
  isAcknowledged?: boolean;
  acknowledgedAt?: string | null;
  isBlocking?: boolean;
}

export interface AnnouncementSummary {
  unreadCount: number;
  pendingAckCount: number;
  blockingCount: number;
  hasBlockingCritical: boolean;
  blockingEnabled: boolean;
}

export interface AnnouncementAckResult {
  announcementId: string;
  version: number;
  readAt?: string | null;
  acknowledgedAt?: string | null;
  alreadyAcknowledged?: boolean;
}

export type GiveawayStatus =
  | "draft"
  | "scheduled"
  | "active"
  | "ended"
  | "drawn"
  | "prize_delivered"
  | "cancelled";

export interface GiveawayWinnerPublic {
  _id: string;
  rank: number;
  winningTicket: number;
  winnerAuthId: string;
  winnerUserId?: string | null;
  winnerName: string;
  winnerImage?: string | null;
  winnerBadge?: string | null;
  winnerPlayStyle?: PlayStyleOption | null;
  winnerFormation?: string | null;
  status: "pending_claim" | "claimed" | "prize_delivered" | "forfeited" | "revoked";
  claimDeadlineAt: string;
  claimedAt?: string | null;
  deliveredAt?: string | null;
  chatId?: string | null;
  submittedEfootballId?: string | null;
}

export interface GiveawayItem {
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
  status: GiveawayStatus;
  startAt: string;
  endAt: string;
  totalEntries: number;
  uniqueParticipants: number;
  myEntries: number;
  winners: GiveawayWinnerPublic[];
  myWin?: GiveawayWinnerPublic | null;
}

export interface GiveawayDetailItem extends GiveawayItem {
  myTotalCostSparks: number;
  myTotalCostCoins?: number;
  myTickets: Array<{
    _id: string;
    entryCount: number;
    ticketStart: number;
    ticketEnd: number;
    paidCurrency?: WalletCurrency | null;
    paidAmount?: number;
    totalCostSparks: number;
    totalCostCoins?: number;
    createdAt: string;
  }>;
  officialRulesNotice: string;
}

export interface DailyBonusStatus {
  isEnabled: boolean;
  timezone: string;
  serverDateStr: string;
  claimedToday: boolean;
  canClaimToday: boolean;
  currentStreak: number;
  longestStreak: number;
  nextStreakDay: number;
  nextRewardSparks: number;
  maxStreakDay: number;
  capBehavior: "stay_at_max" | "cycle";
  dayRewards: number[];
  freezeCredits: number;
  totalClaimedDays: number;
  totalSparksEarned: number;
  coinBalance: number;
  sparksBalance: number;
}

export interface ReferralSummary {
  referralCode: string;
  campaign: {
    isEnabled: boolean;
    campaignName: string;
    referrerRewardSparks: number;
    inviteeRewardSparks: number;
    requireFirstAction: "none" | "daily_claim" | "giveaway_entry";
    startAt?: string | null;
    endAt?: string | null;
  };
  stats: {
    confirmedCount: number;
    pendingCount: number;
    totalEarnedSparks: number;
  };
  referrals: Array<{
    _id: string;
    inviteeName: string;
    status: "pending" | "confirmed" | "rejected" | "clawed_back";
    rewardSparks: number;
    createdAt: string;
    confirmedAt?: string | null;
  }>;
}

export interface AppReleaseInfo {
  id: string;
  platform: "android" | "ios";
  versionCode: number;
  versionName: string;
  downloadUrl: string;
  fileSize: number;
  sha256: string;
  changelog: string;
  forceUpdate: boolean;
  releasedAt?: string | null;
}

export interface AppVersionCheckData {
  hasUpdate: boolean;
  forceUpdate: boolean;
  latest: AppReleaseInfo | null;
}

export interface NotificationItem {
  _id: string;
  toId?: string | null;
  senderId?: string | null;
  title: string;
  message: string;
  type: string;
  data?: Record<string, unknown>;
  link?: string | null;
  image?: string | null;
  isRead: boolean;
  readAt?: string | null;
  createdAt: string;
  updatedAt?: string;
}

export interface NotificationListMeta {
  page: number;
  limit: number;
  total: number;
  totalPage: number;
  unreadCount?: number;
  availableTypes?: string[];
}

export type FeedbackCategoryId =
  | "feature_request"
  | "bug_report"
  | "account_issue"
  | "payment_wallet"
  | "marketplace_trade"
  | "other";

export type FeedbackVisibility = "public" | "private";
export type FeedbackStatus =
  | "PENDING"
  | "PLANNED"
  | "IN_PROGRESS"
  | "RESOLVED"
  | "CLOSED";

export interface FeedbackFollowUpQuestion {
  id: string;
  prompt: string;
  options: string[];
}

export interface FeedbackFlowCategory {
  id: FeedbackCategoryId;
  label: string;
  subtitle: string;
  defaultVisibility: FeedbackVisibility;
  questions: FeedbackFollowUpQuestion[];
}

export interface FeedbackFollowUpAnswer {
  question: string;
  answer: string;
}

export interface FeedbackItem {
  _id: string;
  name?: string;
  authorName?: string;
  authorAvatar?: string | null;
  email?: string;
  category: FeedbackCategoryId;
  subject: string;
  feedback: string;
  followUpAnswers?: FeedbackFollowUpAnswer[];
  visibility: FeedbackVisibility;
  imageUrl?: string | null;
  voteCount: number;
  hasVoted?: boolean;
  isMine?: boolean;
  status: FeedbackStatus;
  reply?: string | null;
  repliedAt?: string | null;
  appVersion?: string | null;
  platform?: string | null;
  createdAt: string;
  updatedAt?: string;
}

export interface FeedbackPaginationMeta {
  page: number;
  limit: number;
  total: number;
  totalPage: number;
  publicTotal?: number;
  availableCategories?: FeedbackCategoryId[];
}

export interface CreateFeedbackPayload {
  category: FeedbackCategoryId;
  visibility: FeedbackVisibility;
  subject: string;
  feedback: string;
  followUpAnswers: FeedbackFollowUpAnswer[];
  imageUrl?: string | null;
  appVersion?: string;
  platform?: string;
}
