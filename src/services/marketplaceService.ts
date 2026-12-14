import { apiClient } from "@/services/api";
import {
  PickedImageFile,
  uploadSignedCloudinaryImage,
} from "@/services/userService";
import {
  ApiResponse,
  CloudinarySignatureData,
  MarketplaceListing,
  MarketplaceMessage,
  MarketplaceOffer,
  MarketplaceOrder,
  MarketplaceReview,
  MarketplaceReviewsPayload,
  MarketplaceThread,
  MarketplaceThreadDetail,
  ProtectionRulesData,
} from "@/types";

export interface CreateListingPayload {
  title: string;
  tags: string[];
  gamePlanImage: string;
  extraImages?: string[];
  description: string;
  priceType: "FIXED" | "NEGOTIABLE";
  priceCoins: number;
  teamStrength?: number;
  division?: string;
  loginTypes?: string[];
  loginType?: string;
}

export interface MarketplaceSearchParams {
  q?: string;
  priceType?: "FIXED" | "NEGOTIABLE";
  minPrice?: number;
  maxPrice?: number;
  tag?: string;
  sort?: "recommended" | "newest" | "price_asc" | "price_desc";
  status?: "ACTIVE" | "SOLD" | "IN_ESCROW";
  page?: number;
  limit?: number;
}

export const marketplaceService = {
  getProtectionRules: async () => {
    const res =
      await apiClient.get<ApiResponse<ProtectionRulesData>>("/marketplace/rules");
    return res.data;
  },

  uploadImage: async (asset: PickedImageFile): Promise<string> => {
    const sigRes = await apiClient.post<ApiResponse<CloudinarySignatureData>>(
      "/marketplace/upload-signature",
      {}
    );
    return uploadSignedCloudinaryImage(sigRes.data.data, asset, "gameplan.jpg");
  },

  listListings: async (params: MarketplaceSearchParams) => {
    const res = await apiClient.get<ApiResponse<MarketplaceListing[]>>(
      "/marketplace/listings",
      { params }
    );
    return res.data;
  },

  getMyListings: async (params?: { status?: string; page?: number; limit?: number }) => {
    const res = await apiClient.get<ApiResponse<MarketplaceListing[]>>(
      "/marketplace/listings/me",
      { params }
    );
    return res.data;
  },

  getListingDetail: async (listingId: string) => {
    const res = await apiClient.get<ApiResponse<MarketplaceListing>>(
      `/marketplace/listings/${listingId}`
    );
    return res.data;
  },

  createListing: async (payload: CreateListingPayload) => {
    const res = await apiClient.post<ApiResponse<MarketplaceListing>>(
      "/marketplace/listings",
      payload
    );
    return res.data;
  },

  updateListing: async (
    listingId: string,
    payload: Partial<CreateListingPayload> & { status?: "ACTIVE" | "ARCHIVED" }
  ) => {
    const res = await apiClient.patch<ApiResponse<MarketplaceListing>>(
      `/marketplace/listings/${listingId}`,
      payload
    );
    return res.data;
  },

  startOrGetThread: async (listingId: string, initialMessage?: string) => {
    const res = await apiClient.post<ApiResponse<MarketplaceThread>>(
      `/marketplace/listings/${listingId}/thread`,
      initialMessage ? { initialMessage } : {}
    );
    return res.data;
  },

  listThreads: async (params?: { role?: "all" | "buying" | "selling"; cursor?: string; limit?: number }) => {
    const res = await apiClient.get<
      ApiResponse<MarketplaceThread[]> & {
        meta?: { hasMore?: boolean; nextCursor?: string | null };
      }
    >("/marketplace/threads", { params });
    return res.data;
  },

  getThreadMessages: async (threadId: string, before?: string) => {
    const res = await apiClient.get<ApiResponse<MarketplaceThreadDetail>>(
      `/marketplace/threads/${threadId}/messages`,
      { params: before ? { before, limit: 30 } : { limit: 30 } }
    );
    return res.data;
  },

  sendMessage: async (
    threadId: string,
    payload: {
      body?: string;
      photos?: string[];
      escalateAdmin?: boolean;
      clientTempId?: string;
    }
  ) => {
    const res = await apiClient.post<ApiResponse<MarketplaceMessage>>(
      `/marketplace/threads/${threadId}/messages`,
      payload
    );
    return res.data;
  },

  createOffer: async (
    threadId: string,
    payload: { amountCoins: number; note?: string }
  ) => {
    const res = await apiClient.post<ApiResponse<MarketplaceOffer>>(
      `/marketplace/threads/${threadId}/offers`,
      payload
    );
    return res.data;
  },

  editOffer: async (
    offerId: string,
    payload: { amountCoins: number; note?: string }
  ) => {
    const res = await apiClient.patch<ApiResponse<MarketplaceOffer>>(
      `/marketplace/offers/${offerId}`,
      payload
    );
    return res.data;
  },

  acceptOffer: async (
    offerId: string,
    payload: {
      expectedVersion: number;
      expectedAmountCoins: number;
      deviceId?: string;
    }
  ) => {
    const res = await apiClient.post<ApiResponse<MarketplaceOrder>>(
      `/marketplace/offers/${offerId}/accept`,
      payload
    );
    return res.data;
  },

  deliverOrder: async (orderId: string, deliveryNote?: string) => {
    const res = await apiClient.post<ApiResponse<MarketplaceOrder>>(
      `/marketplace/orders/${orderId}/deliver`,
      { deliveryNote }
    );
    return res.data;
  },

  confirmOrder: async (orderId: string) => {
    const res = await apiClient.post<ApiResponse<MarketplaceOrder>>(
      `/marketplace/orders/${orderId}/confirm`,
      {}
    );
    return res.data;
  },

  disputeOrder: async (orderId: string, reason: string) => {
    const res = await apiClient.post<ApiResponse<MarketplaceOrder>>(
      `/marketplace/orders/${orderId}/dispute`,
      { reason }
    );
    return res.data;
  },

  getUserReviews: async (targetAuthId: string, page = 1) => {
    const res = await apiClient.get<ApiResponse<MarketplaceReviewsPayload>>(
      `/marketplace/reviews/${targetAuthId}`,
      { params: { page, limit: 20 } }
    );
    return res.data;
  },

  upsertReview: async (
    targetAuthId: string,
    payload: { rating: number; comment: string }
  ) => {
    const res = await apiClient.put<ApiResponse<MarketplaceReview>>(
      `/marketplace/reviews/${targetAuthId}`,
      payload
    );
    return res.data;
  },
};
