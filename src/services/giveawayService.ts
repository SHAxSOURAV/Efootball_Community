import { apiClient } from "@/services/api";
import {
  ApiResponse,
  GiveawayDetailItem,
  GiveawayItem,
  GiveawayWinnerPublic,
} from "@/types";

export interface GiveawayListResponse {
  statusCode: number;
  success: boolean;
  message: string;
  data: GiveawayItem[];
  meta: {
    coinName: string;
    sparksName?: string;
    sparksPerCoin?: number;
    coinBalance: number;
    sparksBalance: number;
    officialRulesNotice: string;
  };
}

export const giveawayService = {
  list: async (statusFilter?: string) => {
    const res = await apiClient.get<GiveawayListResponse>("/giveaways", {
      params: statusFilter ? { status: statusFilter } : undefined,
    });
    return res.data;
  },

  getDetail: async (id: string) => {
    const res = await apiClient.get<ApiResponse<GiveawayDetailItem>>(
      `/giveaways/${id}`
    );
    return res.data;
  },

  enter: async (
    id: string,
    payload: {
      entryCount: number;
      payWith?: "SPARKS" | "COIN";
      idempotencyKey: string;
      deviceId?: string | null;
      userEfootballId?: string | null;
    }
  ) => {
    const res = await apiClient.post<
      ApiResponse<{
        entry: Record<string, unknown>;
        myEntries: number;
        coinBalance: number;
        sparksBalance: number;
        officialRulesNotice: string;
        replayed: boolean;
      }>
    >(`/giveaways/${id}/enter`, payload);
    return res.data;
  },

  claimPrize: async (id: string, efootballId: string) => {
    const res = await apiClient.post<ApiResponse<GiveawayWinnerPublic>>(
      `/giveaways/${id}/claim`,
      { efootballId }
    );
    return res.data;
  },
};
