import { apiClient } from "@/services/api";
import {
  ApiResponse,
  MyWalletPayload,
  SubmitTopUpPayload,
  TopUpRequestItem,
} from "@/types";

export const walletService = {
  getMyWallet: async () => {
    const res = await apiClient.get<ApiResponse<MyWalletPayload>>("/wallet");
    return res.data;
  },

  submitTopUp: async (payload: SubmitTopUpPayload) => {
    const res = await apiClient.post<ApiResponse<TopUpRequestItem>>(
      "/wallet/topup",
      payload
    );
    return res.data;
  },
};
