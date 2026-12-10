import { apiClient } from "@/services/api";
import { ApiResponse, DailyBonusStatus, ReferralSummary } from "@/types";

export const rewardsService = {
  getReferralMe: async () => {
    const res = await apiClient.get<ApiResponse<ReferralSummary>>(
      "/rewards/referral/me"
    );
    return res.data;
  },

  getDailyBonus: async () => {
    const res = await apiClient.get<ApiResponse<DailyBonusStatus>>(
      "/rewards/daily-bonus"
    );
    return res.data;
  },

  claimDailyBonus: async (deviceId?: string | null) => {
    const res = await apiClient.post<
      ApiResponse<{
        rewardSparks: number;
        streakDay: number;
        walletBalance: number;
      }>
    >("/rewards/daily-bonus/claim", deviceId ? { deviceId } : {});
    return res.data;
  },
};
