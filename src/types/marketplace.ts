export type ListingPriceType = "FIXED" | "NEGOTIABLE";

export type ListingStatus =
  | "ACTIVE"
  | "IN_ESCROW"
  | "SOLD"
  | "ARCHIVED"
  | "SUSPENDED_BY_BAN";

export type OrderStatus =
  | "ESCROW_HELD"
  | "DELIVERED_PENDING_CONFIRMATION"
  | "DISPUTED"
  | "COMPLETED"
  | "AUTO_RELEASED"
  | "REFUNDED"
  | "SPLIT_RESOLVED";

export interface MarketplaceListing {
  _id: string;
  sellerAuthId: string;
  sellerUserId: string;
  sellerName: string;
  sellerImage?: string | null;
  sellerIsOnline?: boolean;
  sellerRatingAvg: number;
  sellerRatingCount: number;
  sellerCompletedTrades?: number;
  trustScore?: number;
  title: string;
  tags: string[];
  gamePlanImage: string;
  extraImages?: string[];
  description: string;
  priceType: ListingPriceType;
  priceCoins: number;
  teamStrength?: number | null;
  division?: string | null;
  loginTypes?: string[];
  loginType?: string | null;
  status: ListingStatus;
  isSoldOrReserved?: boolean;
  activeOrderId?: string | null;
  chatCount: number;
  createdAt: string;
  updatedAt: string;
}

export interface MarketplaceParticipant {
  authId: string;
  userId: string;
  name: string;
  email?: string;
  profile_image?: string | null;
  isOnline?: boolean;
}

export interface MarketplaceOrderSummary {
  _id: string;
  status: OrderStatus;
  amountCoins: number;
  autoReleaseAt?: string | null;
}

export interface MarketplaceThread {
  _id: string;
  listingId: string;
  listingTitle: string;
  listingImage: string;
  listingPriceType: ListingPriceType;
  listingPriceCoins: number;
  sellerAuthId: string;
  sellerUserId: string;
  buyerAuthId: string;
  buyerUserId: string;
  adminEscalated: boolean;
  escalatedAt?: string | null;
  escalationReason?: string | null;
  activeOfferId?: string | null;
  activeOrderId?: string | null;
  lastMessageText: string;
  lastMessageAt?: string | null;
  unreadBySeller: number;
  unreadByBuyer: number;
  unreadByAdmin: number;
  status: "OPEN" | "COMPLETED" | "CLOSED";
  seller?: MarketplaceParticipant | null;
  buyer?: MarketplaceParticipant | null;
  activeOrder?: MarketplaceOrderSummary | null;
}

export interface MarketplaceOffer {
  _id: string;
  threadId: string;
  listingId: string;
  sellerAuthId: string;
  buyerAuthId: string;
  amountCoins: number;
  note?: string | null;
  version: number;
  status: "PENDING" | "ACCEPTED" | "CANCELLED" | "SUPERSEDED";
  acceptedAt?: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface MarketplaceOrder {
  _id: string;
  listingId: string;
  threadId: string;
  offerId: string;
  sellerAuthId: string;
  sellerUserId: string;
  buyerAuthId: string;
  buyerUserId: string;
  amountCoins: number;
  status: OrderStatus;
  acceptedAt: string;
  deliveredAt?: string | null;
  deliveryNote?: string | null;
  autoReleaseAt?: string | null;
  autoReleasePaused: boolean;
  disputedAt?: string | null;
  disputeReason?: string | null;
  resolvedAt?: string | null;
  resolutionNote?: string | null;
  buyerPayoutCoins: number;
  sellerPayoutCoins: number;
  buyerCompensationCoins: number;
  sellerCompensationCoins: number;
  compensationCurrency: "COIN" | "SPARKS";
}

export interface MarketplaceMessage {
  _id: string;
  threadId: string;
  listingId: string;
  senderAuthId: string;
  senderRole: "BUYER" | "SELLER" | "ADMIN" | "SYSTEM";
  senderName: string;
  messageType: "TEXT" | "OFFER" | "SYSTEM" | "DELIVERY" | "DISPUTE" | "ADMIN_ACTION";
  body: string;
  photos: string[];
  mentionsAdmin: boolean;
  offerId?: string | null;
  offerSnapshot?: MarketplaceOffer | null;
  createdAt: string;
}

export interface MarketplaceThreadDetail {
  thread: MarketplaceThread;
  listing: MarketplaceListing | null;
  activeOffer: MarketplaceOffer | null;
  activeOrder: MarketplaceOrder | null;
  viewerRole: "BUYER" | "SELLER" | "ADMIN";
  messages: MarketplaceMessage[];
  meta: {
    limit: number;
    hasMore: boolean;
    nextBefore?: string | null;
  };
}

export interface MarketplaceReview {
  _id: string;
  reviewerAuthId: string;
  targetAuthId: string;
  lastOrderId: string;
  roleContext: "BUYER_TO_SELLER" | "SELLER_TO_BUYER";
  rating: number;
  comment: string;
  editCount: number;
  reviewerName?: string;
  reviewerImage?: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface MarketplaceReviewsPayload {
  summary: {
    ratingAvg: number;
    ratingCount: number;
    canReview: boolean;
    myReview: MarketplaceReview | null;
  };
  data: MarketplaceReview[];
  meta: {
    page: number;
    limit: number;
    total: number;
    totalPage: number;
  };
}

export interface ProtectionRulesData {
  title: string;
  autoReleaseHours: number;
  offerMultiplier: number;
  rules: Array<{ heading: string; detail: string }>;
}
