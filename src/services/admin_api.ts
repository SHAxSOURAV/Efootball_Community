import axios, { AxiosError, InternalAxiosRequestConfig } from "axios";
import { useAdminAuthStore } from "@/store/authStore";
import {
  AdminBreakdownsStats,
  AdminChatListItem,
  AdminChatMessageItem,
  AdminChatMessagesData,
  AdminChartsStats,
  AdminMarketplaceMessage,
  AdminMarketplaceOrder,
  AdminMarketplaceThread,
  AdminMarketplaceThreadDetail,
  AdminNotificationListMeta,
  AdminResolveOrderPayload,
  AdminNotificationRecord,
  AdminOverviewStats,
  AdminPostRecord,
  AdminProfile,
  AdminUserDetailRecord,
  AdminUserRecord,
  AnnouncementAckRow,
  AnnouncementAudience,
  AnnouncementRecord,
  AnnouncementTargetUserOption,
  ApiResponse,
  AppReleaseRecord,
  AuditLogEntry,
  AuthSessionData,
  BlockedDomainsSummary,
  CoinBanRecord,
  CreateAnnouncementPayload,
  CreateReleasePayload,
  CreateReleaseUploadUrlData,
  CreateReleaseUploadUrlPayload,
  DailyBonusConfigRecord,
  FeedbackItem,
  GiveawayDetailResponse,
  GiveawayEntryRecord,
  GiveawayFraudFlags,
  GiveawayRecord,
  GiveawayWinnerRecord,
  HealthStatus,
  InfrastructureHealthData,
  LegalBundleData,
  LegalDocType,
  LegalDocumentData,
  ManageStatusPayload,
  PromoSparksAdminData,
  PromoSparksConfigRecord,
  PublishLegalPayload,
  ReconciliationReport,
  ReferralConfigRecord,
  ReferralRecord,
  TopUpListMeta,
  TopUpRequestRecord,
  UpdateAnnouncementPayload,
  UpdateReleasePayload,
  WalletConfigRecord,
  WithdrawListMeta,
  WithdrawMode,
  WithdrawRequestRecord,
} from "@/types";

export const ADMIN_API_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001/api/v1";

export const BACKEND_ROOT_URL =
  process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8001";

export const adminClient = axios.create({
  baseURL: ADMIN_API_URL,
  timeout: 15000,
  headers: {
    "Content-Type": "application/json",
  },
});

interface RetriableConfig extends InternalAxiosRequestConfig {
  _retry?: boolean;
}

let refreshPromise: Promise<string | null> | null = null;

async function refreshAdminAccessToken(): Promise<string | null> {
  const { refreshToken, setSession, clearSession } =
    useAdminAuthStore.getState();
  if (!refreshToken) {
    clearSession();
    return null;
  }

  try {
    const res = await axios.post<ApiResponse<AuthSessionData>>(
      `${ADMIN_API_URL}/auth/refresh-token`,
      { refreshToken },
      { timeout: 10000 }
    );
    const data = res.data?.data;
    if (data?.accessToken) {
      setSession({
        accessToken: data.accessToken,
        refreshToken: data.refreshToken,
      });
      return data.accessToken;
    }
    clearSession();
    return null;
  } catch {
    clearSession();
    return null;
  }
}

adminClient.interceptors.request.use((config) => {
  const token = useAdminAuthStore.getState().accessToken;
  if (token && config.headers) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

adminClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError<{ message?: string }>) => {
    const originalRequest = error.config as RetriableConfig | undefined;

    if (
      error.response?.status === 401 &&
      originalRequest &&
      !originalRequest._retry &&
      !originalRequest.url?.includes("/admin/auth/sign-in") &&
      !originalRequest.url?.includes("/auth/sign-in") &&
      !originalRequest.url?.includes("/auth/refresh-token")
    ) {
      originalRequest._retry = true;
      if (!refreshPromise) {
        refreshPromise = refreshAdminAccessToken().finally(() => {
          refreshPromise = null;
        });
      }
      const nextToken = await refreshPromise;
      if (nextToken && originalRequest.headers) {
        originalRequest.headers.Authorization = `Bearer ${nextToken}`;
        return adminClient(originalRequest);
      }
    }

    const message =
      error.response?.data?.message ||
      error.message ||
      "Request to backend failed.";
    return Promise.reject(new Error(message));
  }
);

export const adminAuthService = {
  signIn: async (payload: { email: string; password: string }) => {
    const res = await adminClient.post<ApiResponse<AuthSessionData>>(
      "/admin/auth/sign-in",
      payload
    );
    return res.data;
  },

  getAdminProfile: async () => {
    const res = await adminClient.get<ApiResponse<AdminProfile>>("/admin/profile");
    return res.data;
  },

  updateAdminProfile: async (payload: {
    name?: string;
    phoneNumber?: string;
    address?: string;
    profile_image?: File | null;
  }) => {
    if (payload.profile_image) {
      const formData = new FormData();
      if (payload.name !== undefined) formData.append("name", payload.name);
      if (payload.phoneNumber !== undefined) {
        formData.append("phoneNumber", payload.phoneNumber);
      }
      if (payload.address !== undefined) {
        formData.append("address", payload.address);
      }
      formData.append("profile_image", payload.profile_image);

      const res = await adminClient.patch<ApiResponse<AdminProfile>>(
        "/admin/edit-profile",
        formData,
        {
          headers: {
            "Content-Type": undefined,
          },
        }
      );
      return res.data;
    }

    const body: Record<string, string> = {};
    if (payload.name !== undefined) body.name = payload.name;
    if (payload.phoneNumber !== undefined) body.phoneNumber = payload.phoneNumber;
    if (payload.address !== undefined) body.address = payload.address;

    const res = await adminClient.patch<ApiResponse<AdminProfile>>(
      "/admin/edit-profile",
      body
    );
    return res.data;
  },

  changePassword: async (payload: {
    oldPassword: string;
    newPassword: string;
    confirmPassword: string;
  }) => {
    const res = await adminClient.patch<ApiResponse<null>>(
      "/auth/change-password",
      payload
    );
    return res.data;
  },

  logout: async (refreshToken?: string | null) => {
    const res = await adminClient.post<ApiResponse<null>>("/auth/logout", {
      refreshToken,
    });
    return res.data;
  },

  createAdmin: async (payload: {
    name: string;
    email: string;
    password: string;
  }) => {
    const res = await adminClient.post<ApiResponse<Record<string, unknown>>>(
      "/admin/create-admin",
      payload
    );
    return res.data;
  },
};

export const adminStatsService = {
  getOverview: async (refresh = false) => {
    const res = await adminClient.get<ApiResponse<AdminOverviewStats>>(
      "/admin/statistics/overview",
      { params: { refresh } }
    );
    return res.data;
  },

  getCharts: async (year?: number, refresh = false) => {
    const res = await adminClient.get<ApiResponse<AdminChartsStats>>(
      "/admin/statistics/charts",
      { params: { year, refresh } }
    );
    return res.data;
  },

  getBreakdowns: async (refresh = false) => {
    const res = await adminClient.get<ApiResponse<AdminBreakdownsStats>>(
      "/admin/statistics/breakdowns",
      { params: { refresh } }
    );
    return res.data;
  },

  getHealth: async () => {
    const res = await axios.get<HealthStatus>(`${BACKEND_ROOT_URL}/health`, {
      timeout: 6000,
    });
    return res.data;
  },
};

export const adminUserService = {
  getUsers: async (
    params: {
      page?: number;
      limit?: number;
      searchTerm?: string;
      status?: string;
      role?: string;
      skipCount?: boolean;
    },
    signal?: AbortSignal
  ) => {
    const res = await adminClient.get<ApiResponse<AdminUserRecord[]>>(
      "/admin/users",
      { params, signal }
    );
    return res.data;
  },

  getBannedUsers: async (page = 1, limit = 20) => {
    const res = await adminClient.get<ApiResponse<AdminUserRecord[]>>(
      "/admin/users/banned",
      { params: { page, limit } }
    );
    return res.data;
  },

  getUserById: async (id: string) => {
    const res = await adminClient.get<ApiResponse<AdminUserDetailRecord>>(
      `/admin/users/${id}`
    );
    return res.data;
  },

  manageUserStatus: async (authId: string, payload: ManageStatusPayload) => {
    const res = await adminClient.patch<ApiResponse<Record<string, unknown>>>(
      `/admin/users/${authId}/status`,
      payload
    );
    return res.data;
  },

  getAuditLogs: async (params: {
    page?: number;
    limit?: number;
    action?: string;
  }) => {
    const res = await adminClient.get<ApiResponse<AuditLogEntry[]>>(
      "/admin/audit-logs",
      { params }
    );
    return res.data;
  },
};

export const adminPostService = {
  getPosts: async (params: {
    page?: number;
    limit?: number;
    status?: "active" | "reported" | "deleted" | "all";
    search?: string;
    tag?: string;
    authorId?: string;
  }) => {
    const res = await adminClient.get<ApiResponse<AdminPostRecord[]>>(
      "/admin/posts",
      { params }
    );
    return res.data;
  },

  deletePost: async (id: string, permanent = false) => {
    const res = await adminClient.delete<ApiResponse<null>>(
      `/admin/posts/${id}`,
      { params: { permanent } }
    );
    return res.data;
  },

  restorePost: async (id: string) => {
    const res = await adminClient.patch<ApiResponse<AdminPostRecord>>(
      `/admin/posts/${id}/restore`
    );
    return res.data;
  },

  dismissReports: async (id: string) => {
    const res = await adminClient.patch<ApiResponse<Record<string, unknown>>>(
      `/admin/posts/${id}/dismiss-reports`
    );
    return res.data;
  },
};

export const feedbackAdminService = {
  getAll: async (
    page = 1,
    limit = 30,
    filters?: {
      visibility?: string;
      category?: string;
      status?: string;
      sort?: "top" | "newest";
      searchTerm?: string;
    }
  ) => {
    const res = await adminClient.get<
      ApiResponse<{ meta?: Record<string, number>; feedback?: FeedbackItem[] }>
    >("/feedback/get-all-feedbacks", {
      params: {
        page,
        limit,
        ...(filters?.visibility && filters.visibility !== "all"
          ? { visibility: filters.visibility }
          : {}),
        ...(filters?.category && filters.category !== "all"
          ? { category: filters.category }
          : {}),
        ...(filters?.status && filters.status !== "all"
          ? { status: filters.status }
          : {}),
        ...(filters?.sort ? { sort: filters.sort } : {}),
        ...(filters?.searchTerm ? { searchTerm: filters.searchTerm } : {}),
      },
    });
    return res.data;
  },

  reply: async (payload: {
    feedbackId: string;
    reply?: string;
    status?: string;
    visibility?: "public" | "private";
  }) => {
    const res = await adminClient.patch<ApiResponse<FeedbackItem>>(
      "/feedback/update-feedback-with-reply",
      payload
    );
    return res.data;
  },

  deleteOne: async (feedbackId: string) => {
    const res = await adminClient.delete<
      ApiResponse<{ acknowledged: boolean; deletedCount: number }>
    >("/feedback/delete-feedback", { data: { feedbackId } });
    return res.data;
  },
};

export const legalAdminService = {
  getActiveBundle: async () => {
    const res = await adminClient.get<ApiResponse<LegalBundleData>>(
      "/legal/active"
    );
    return res.data;
  },

  getHistory: async (docType: LegalDocType) => {
    const res = await adminClient.get<ApiResponse<LegalDocumentData[]>>(
      `/admin/legal/${docType}/history`
    );
    return res.data;
  },

  publish: async (docType: LegalDocType, payload: PublishLegalPayload) => {
    const res = await adminClient.post<ApiResponse<LegalDocumentData>>(
      `/admin/legal/${docType}`,
      payload
    );
    return res.data;
  },
};

export const adminCoinService = {
  getTopUps: async (params: {
    status?: string;
    search?: string;
    page?: number;
    limit?: number;
  }) => {
    const res = await adminClient.get<
      ApiResponse<TopUpRequestRecord[]> & { meta?: TopUpListMeta }
    >("/admin/coins/topups", { params });
    return res.data;
  },

  approveTopUp: async (
    id: string,
    payload: { approvedCoins?: number | null; adminNote?: string | null }
  ) => {
    const res = await adminClient.post<ApiResponse<TopUpRequestRecord>>(
      `/admin/coins/topups/${id}/approve`,
      payload
    );
    return res.data;
  },

  rejectTopUp: async (id: string, payload: { adminNote?: string | null }) => {
    const res = await adminClient.post<ApiResponse<TopUpRequestRecord>>(
      `/admin/coins/topups/${id}/reject`,
      payload
    );
    return res.data;
  },

  reopenTopUp: async (id: string, payload: { adminNote?: string | null }) => {
    const res = await adminClient.post<ApiResponse<TopUpRequestRecord>>(
      `/admin/coins/topups/${id}/reopen`,
      payload
    );
    return res.data;
  },

  reverseTopUp: async (
    id: string,
    payload: { adminNote: string; freezeWalletOnShortfall?: boolean }
  ) => {
    const res = await adminClient.post<ApiResponse<TopUpRequestRecord>>(
      `/admin/coins/topups/${id}/reverse`,
      payload
    );
    return res.data;
  },

  reassignTopUp: async (
    id: string,
    payload: { targetUserId: string; adminNote: string }
  ) => {
    const res = await adminClient.post<ApiResponse<TopUpRequestRecord>>(
      `/admin/coins/topups/${id}/reassign`,
      payload
    );
    return res.data;
  },

  adjustBalance: async (payload: {
    targetAuthId: string;
    amount: number;
    currency: "COIN" | "SPARKS";
    unfreezeWallet?: boolean;
    note: string;
    idempotencyKey: string;
  }) => {
    const res = await adminClient.post<ApiResponse<Record<string, unknown>>>(
      "/admin/coins/adjust",
      payload
    );
    return res.data;
  },

  getWithdraws: async (params: {
    status?: string;
    search?: string;
    page?: number;
    limit?: number;
  }) => {
    const res = await adminClient.get<
      ApiResponse<WithdrawRequestRecord[]> & { meta?: WithdrawListMeta }
    >("/admin/coins/withdraws", { params });
    return res.data;
  },

  approveWithdraw: async (
    id: string,
    payload: { payoutTrxId: string; adminNote?: string | null }
  ) => {
    const res = await adminClient.post<ApiResponse<WithdrawRequestRecord>>(
      `/admin/coins/withdraws/${id}/approve`,
      payload
    );
    return res.data;
  },

  rejectWithdraw: async (id: string, payload: { adminNote: string }) => {
    const res = await adminClient.post<ApiResponse<WithdrawRequestRecord>>(
      `/admin/coins/withdraws/${id}/reject`,
      payload
    );
    return res.data;
  },

  getBans: async (params: { activeOnly?: boolean; page?: number; limit?: number }) => {
    const res = await adminClient.get<ApiResponse<CoinBanRecord[]>>(
      "/admin/coins/bans",
      { params }
    );
    return res.data;
  },

  createBan: async (payload: {
    targetAuthId: string;
    deviceId?: string | null;
    banDevice: boolean;
    durationHours: number | null;
    reason: string;
    autoRejectPending?: boolean;
  }) => {
    const res = await adminClient.post<ApiResponse<CoinBanRecord>>(
      "/admin/coins/bans",
      payload
    );
    return res.data;
  },

  revokeBan: async (id: string, payload: { revokeNote?: string | null }) => {
    const res = await adminClient.post<ApiResponse<CoinBanRecord>>(
      `/admin/coins/bans/${id}/revoke`,
      payload
    );
    return res.data;
  },

  reconcile: async () => {
    const res = await adminClient.post<ApiResponse<ReconciliationReport>>(
      "/admin/coins/reconcile"
    );
    return res.data;
  },

  getConfig: async () => {
    const res = await adminClient.get<ApiResponse<WalletConfigRecord>>(
      "/admin/coins/config"
    );
    return res.data;
  },

  updateConfig: async (payload: {
    bkashNumber?: string;
    withdrawMode?: WithdrawMode;
    currentPassword: string;
  }) => {
    const res = await adminClient.patch<ApiResponse<WalletConfigRecord>>(
      "/admin/coins/config",
      payload
    );
    return res.data;
  },
};

export const adminAnnouncementService = {
  list: async (params: {
    status?: string;
    search?: string;
    page?: number;
    limit?: number;
  }) => {
    const res = await adminClient.get<ApiResponse<AnnouncementRecord[]>>(
      "/admin/announcements/",
      { params }
    );
    return res.data;
  },

  getDetail: async (id: string) => {
    const res = await adminClient.get<ApiResponse<AnnouncementRecord>>(
      `/admin/announcements/${id}`
    );
    return res.data;
  },

  searchUsers: async (q: string, signal?: AbortSignal) => {
    const res = await adminClient.get<
      ApiResponse<AnnouncementTargetUserOption[]>
    >("/admin/announcements/users/search", {
      params: { q, limit: 15 },
      signal,
    });
    return res.data;
  },

  estimateAudience: async (payload: {
    audience: AnnouncementAudience;
    target_roles: string[];
    target_auth_ids: string[];
  }) => {
    const res = await adminClient.post<
      ApiResponse<{ estimatedAudience: number }>
    >("/admin/announcements/estimate-audience", payload);
    return res.data;
  },

  create: async (payload: CreateAnnouncementPayload) => {
    const res = await adminClient.post<ApiResponse<AnnouncementRecord>>(
      "/admin/announcements/",
      payload
    );
    return res.data;
  },

  update: async (id: string, payload: UpdateAnnouncementPayload) => {
    const res = await adminClient.patch<ApiResponse<AnnouncementRecord>>(
      `/admin/announcements/${id}`,
      payload
    );
    return res.data;
  },

  publish: async (id: string) => {
    const res = await adminClient.post<ApiResponse<AnnouncementRecord>>(
      `/admin/announcements/${id}/publish`
    );
    return res.data;
  },

  archive: async (id: string) => {
    const res = await adminClient.post<ApiResponse<AnnouncementRecord>>(
      `/admin/announcements/${id}/archive`
    );
    return res.data;
  },

  restore: async (id: string) => {
    const res = await adminClient.post<ApiResponse<AnnouncementRecord>>(
      `/admin/announcements/${id}/restore`
    );
    return res.data;
  },

  softDelete: async (id: string) => {
    const res = await adminClient.delete<
      ApiResponse<{ id: string; isDeleted: boolean }>
    >(`/admin/announcements/${id}`);
    return res.data;
  },

  getAcknowledgements: async (
    id: string,
    params: { version?: number; state?: string; page?: number; limit?: number }
  ) => {
    const res = await adminClient.get<ApiResponse<AnnouncementAckRow[]>>(
      `/admin/announcements/${id}/acknowledgements`,
      { params }
    );
    return res.data;
  },

  sendReminder: async (id: string) => {
    const res = await adminClient.post<
      ApiResponse<{ queued: boolean; cooldownSeconds: number; lastReminderAt: string }>
    >(`/admin/announcements/${id}/remind`);
    return res.data;
  },

  getKillSwitch: async () => {
    const res = await adminClient.get<
      ApiResponse<{ blockingEnabled: boolean }>
    >("/admin/announcements/kill-switch");
    return res.data;
  },

  setKillSwitch: async (payload: { enabled: boolean; reason?: string }) => {
    const res = await adminClient.patch<
      ApiResponse<{ blockingEnabled: boolean }>
    >("/admin/announcements/kill-switch", payload);
    return res.data;
  },
};

export const adminGiveawayService = {
  getUploadSignature: async () => {
    const res = await adminClient.post<ApiResponse<Record<string, unknown>>>(
      "/admin/giveaways/upload-signature"
    );
    return res.data;
  },

  list: async (params: { status?: string; page?: number; limit?: number }) => {
    const res = await adminClient.get<ApiResponse<GiveawayRecord[]>>(
      "/admin/giveaways",
      { params }
    );
    return res.data;
  },

  getDetail: async (id: string) => {
    const res = await adminClient.get<ApiResponse<GiveawayDetailResponse>>(
      `/admin/giveaways/${id}`
    );
    return res.data;
  },

  create: async (payload: Record<string, unknown>) => {
    const res = await adminClient.post<ApiResponse<GiveawayRecord>>(
      "/admin/giveaways",
      payload
    );
    return res.data;
  },

  update: async (id: string, payload: Record<string, unknown>) => {
    const res = await adminClient.patch<ApiResponse<GiveawayRecord>>(
      `/admin/giveaways/${id}`,
      payload
    );
    return res.data;
  },

  publish: async (id: string) => {
    const res = await adminClient.post<ApiResponse<GiveawayRecord>>(
      `/admin/giveaways/${id}/publish`
    );
    return res.data;
  },

  end: async (id: string) => {
    const res = await adminClient.post<ApiResponse<GiveawayRecord>>(
      `/admin/giveaways/${id}/end`
    );
    return res.data;
  },

  cancel: async (id: string, reason: string) => {
    const res = await adminClient.post<ApiResponse<Record<string, unknown>>>(
      `/admin/giveaways/${id}/cancel`,
      { reason }
    );
    return res.data;
  },

  draw: async (id: string) => {
    const res = await adminClient.post<
      ApiResponse<{ giveaway: GiveawayRecord; winners: GiveawayWinnerRecord[] }>
    >(`/admin/giveaways/${id}/draw`);
    return res.data;
  },

  deliverPrize: async (id: string, winnerId: string, note?: string) => {
    const res = await adminClient.post<ApiResponse<GiveawayWinnerRecord>>(
      `/admin/giveaways/${id}/winners/${winnerId}/deliver`,
      { note: note || null }
    );
    return res.data;
  },

  revokeRedraw: async (
    id: string,
    winnerId: string,
    reason: string,
    redraw = true
  ) => {
    const res = await adminClient.post<ApiResponse<Record<string, unknown>>>(
      `/admin/giveaways/${id}/winners/${winnerId}/revoke-redraw`,
      { reason, redraw }
    );
    return res.data;
  },

  retryNotify: async (id: string, winnerId: string) => {
    const res = await adminClient.post<ApiResponse<GiveawayWinnerRecord>>(
      `/admin/giveaways/${id}/winners/${winnerId}/retry-notify`
    );
    return res.data;
  },

  sendWinnerChat: async (id: string, winnerId: string, message: string) => {
    const res = await adminClient.post<
      ApiResponse<{ chatId: string | null; sent: boolean }>
    >(`/admin/giveaways/${id}/winners/${winnerId}/chat`, { message });
    return res.data;
  },

  getEntries: async (id: string, page = 1, limit = 20) => {
    const res = await adminClient.get<ApiResponse<GiveawayEntryRecord[]>>(
      `/admin/giveaways/${id}/entries`,
      { params: { page, limit } }
    );
    return res.data;
  },

  getFraudFlags: async (id: string) => {
    const res = await adminClient.get<ApiResponse<GiveawayFraudFlags>>(
      `/admin/giveaways/${id}/fraud-flags`
    );
    return res.data;
  },

  exportCsv: async (id: string) => {
    const res = await adminClient.get<string>(
      `/admin/giveaways/${id}/export.csv`,
      { responseType: "text" }
    );
    return res.data;
  },
};

export const adminRewardsService = {
  getDailyBonusConfig: async () => {
    const res = await adminClient.get<ApiResponse<DailyBonusConfigRecord>>(
      "/admin/rewards/daily-bonus/config"
    );
    return res.data;
  },

  updateDailyBonusConfig: async (payload: Partial<DailyBonusConfigRecord>) => {
    const res = await adminClient.patch<ApiResponse<DailyBonusConfigRecord>>(
      "/admin/rewards/daily-bonus/config",
      payload
    );
    return res.data;
  },

  restoreStreak: async (payload: {
    targetAuthId: string;
    currentStreak?: number | null;
    addFreezeCredits?: number;
    note: string;
  }) => {
    const res = await adminClient.post<ApiResponse<Record<string, unknown>>>(
      "/admin/rewards/daily-bonus/restore",
      payload
    );
    return res.data;
  },

  getReferralConfig: async () => {
    const res = await adminClient.get<ApiResponse<ReferralConfigRecord>>(
      "/admin/rewards/referral/config"
    );
    return res.data;
  },

  updateReferralConfig: async (payload: Record<string, unknown>) => {
    const res = await adminClient.patch<ApiResponse<ReferralConfigRecord>>(
      "/admin/rewards/referral/config",
      payload
    );
    return res.data;
  },

  listReferrals: async (params: {
    status?: string;
    flaggedOnly?: boolean;
    page?: number;
    limit?: number;
  }) => {
    const res = await adminClient.get<ApiResponse<ReferralRecord[]>>(
      "/admin/rewards/referrals",
      { params }
    );
    return res.data;
  },

  approveReferral: async (id: string) => {
    const res = await adminClient.post<ApiResponse<ReferralRecord>>(
      `/admin/rewards/referrals/${id}/approve`
    );
    return res.data;
  },

  clawbackReferral: async (id: string, reason: string) => {
    const res = await adminClient.post<ApiResponse<ReferralRecord>>(
      `/admin/rewards/referrals/${id}/clawback`,
      { reason }
    );
    return res.data;
  },

  listBlockedDomains: async () => {
    const res = await adminClient.get<ApiResponse<BlockedDomainsSummary>>(
      "/admin/rewards/referral/domains"
    );
    return res.data;
  },

  addBlockedDomain: async (domain: string) => {
    const res = await adminClient.post<ApiResponse<Record<string, unknown>>>(
      "/admin/rewards/referral/domains",
      { domain }
    );
    return res.data;
  },

  removeBlockedDomain: async (domain: string) => {
    const res = await adminClient.delete<ApiResponse<Record<string, unknown>>>(
      `/admin/rewards/referral/domains/${encodeURIComponent(domain)}`
    );
    return res.data;
  },
  getPromoConfig: async () => {
    const res = await adminClient.get<ApiResponse<PromoSparksAdminData>>(
      "/admin/rewards/promo/config"
    );
    return res.data;
  },
  updatePromoConfig: async (payload: Partial<PromoSparksConfigRecord>) => {
    const res = await adminClient.patch<ApiResponse<PromoSparksConfigRecord>>(
      "/admin/rewards/promo/config",
      payload
    );
    return res.data;
  },
};

export const adminChatService = {
  getChats: async () => {
    const res = await adminClient.get<ApiResponse<AdminChatListItem[]>>(
      "/chat/get-all-chats"
    );
    return res.data;
  },

  getMessages: async (chatId: string, page = 1, limit = 50) => {
    const res = await adminClient.get<ApiResponse<AdminChatMessagesData>>(
      "/chat/get-chat-messages",
      { params: { chatId, page, limit } }
    );
    return res.data;
  },

  startOrGetChat: async (receiverId: string) => {
    const res = await adminClient.post<ApiResponse<{ _id: string }>>(
      "/chat/post-chat",
      { receiverId }
    );
    return res.data;
  },

  sendMessage: async (payload: {
    chatId: string;
    receiverId: string;
    message?: string;
    photos?: string[];
    clientTempId?: string;
  }) => {
    const res = await adminClient.post<ApiResponse<AdminChatMessageItem>>(
      "/chat/send-message",
      payload
    );
    return res.data;
  },

  markAsSeen: async (chatId: string) => {
    const res = await adminClient.patch<ApiResponse<{ modifiedCount: number }>>(
      "/chat/update-message-as-seen",
      { chatId }
    );
    return res.data;
  },

  getUnreadCount: async () => {
    const res = await adminClient.get<ApiResponse<{ unreadCount: number }>>(
      "/chat/unread-count"
    );
    return res.data;
  },

  getUploadSignature: async () => {
    const res = await adminClient.post<ApiResponse<Record<string, unknown>>>(
      "/chat/upload-signature"
    );
    return res.data;
  },
};

export const adminNotificationService = {
  list: async (page = 1, limit = 20) => {
    const res = await adminClient.get<{
      statusCode: number;
      success: boolean;
      message?: string;
      meta: AdminNotificationListMeta;
      data: AdminNotificationRecord[];
    }>("/notification/get-all-notifications", {
      params: { page, limit, sort: "-createdAt" },
    });
    return res.data;
  },

  unreadCount: async () => {
    const res = await adminClient.get<ApiResponse<{ unreadCount: number }>>(
      "/notification/unread-count"
    );
    return res.data;
  },

  markAsRead: async (notificationId: string) => {
    const res = await adminClient.patch<
      ApiResponse<{ matchedCount: number; modifiedCount: number }>
    >("/notification/mark-as-read", { notificationId });
    return res.data;
  },

  markAllAsRead: async () => {
    const res = await adminClient.patch<
      ApiResponse<{ matchedCount: number; modifiedCount: number }>
    >("/notification/mark-all-as-read");
    return res.data;
  },

  clearAll: async () => {
    const res = await adminClient.delete<ApiResponse<{ deletedCount: number }>>(
      "/notification/clear-all"
    );
    return res.data;
  },
};

export const adminReleaseService = {
  list: async (params?: { platform?: string; page?: number; limit?: number }) => {
    const res = await adminClient.get<ApiResponse<AppReleaseRecord[]>>(
      "/admin/releases/",
      { params }
    );
    return res.data;
  },

  createUploadUrl: async (payload: CreateReleaseUploadUrlPayload) => {
    const res = await adminClient.post<ApiResponse<CreateReleaseUploadUrlData>>(
      "/admin/releases/upload-url",
      payload
    );
    return res.data;
  },

  uploadToPresignedUrl: (
    uploadUrl: string,
    file: File,
    requiredHeaders: Record<string, string>,
    onProgress?: (percent: number) => void
  ) =>
    new Promise<void>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("PUT", uploadUrl);
      Object.entries(requiredHeaders).forEach(([k, v]) => {
        xhr.setRequestHeader(k, v);
      });
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && onProgress) {
          onProgress(Math.round((event.loaded / event.total) * 100));
        }
      };
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          onProgress?.(100);
          resolve();
          return;
        }
        reject(new Error(`Storage upload failed (${xhr.status})`));
      };
      xhr.onerror = () => {
        reject(new Error("Storage upload failed. Check bucket CORS or network."));
      };
      xhr.send(file);
    }),

  create: async (payload: CreateReleasePayload) => {
    const res = await adminClient.post<ApiResponse<AppReleaseRecord>>(
      "/admin/releases/",
      payload
    );
    return res.data;
  },

  update: async (id: string, payload: UpdateReleasePayload) => {
    const res = await adminClient.patch<ApiResponse<AppReleaseRecord>>(
      `/admin/releases/${id}`,
      payload
    );
    return res.data;
  },

  remove: async (id: string) => {
    const res = await adminClient.delete<ApiResponse<null>>(
      `/admin/releases/${id}`
    );
    return res.data;
  },
};

export const adminMarketplaceService = {
  listThreads: async (params?: { tab?: string; search?: string; page?: number; limit?: number }) => {
    const res = await adminClient.get<
      ApiResponse<AdminMarketplaceThread[]> & {
        meta?: { page: number; limit: number; total: number; totalPage: number };
      }
    >("/admin/marketplace/threads", { params });
    return res.data;
  },

  getThreadMessages: async (threadId: string, before?: string) => {
    const res = await adminClient.get<ApiResponse<AdminMarketplaceThreadDetail>>(
      `/admin/marketplace/threads/${threadId}/messages`,
      { params: before ? { before, limit: 50 } : { limit: 50 } }
    );
    return res.data;
  },

  sendMessage: async (threadId: string, body: string) => {
    const res = await adminClient.post<ApiResponse<AdminMarketplaceMessage>>(
      `/admin/marketplace/threads/${threadId}/messages`,
      { body }
    );
    return res.data;
  },

  resolveOrder: async (orderId: string, payload: AdminResolveOrderPayload) => {
    const res = await adminClient.post<ApiResponse<AdminMarketplaceOrder>>(
      `/admin/marketplace/orders/${orderId}/resolve`,
      payload
    );
    return res.data;
  },
};

export const adminInfraService = {
  getHealth: async (refresh = false) => {
    const res = await adminClient.get<ApiResponse<InfrastructureHealthData>>(
      "/admin/infrastructure/health",
      {
        params: refresh ? { refresh: true } : undefined,
        timeout: 12000,
      }
    );
    return res.data;
  },
};
