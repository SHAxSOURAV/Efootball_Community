import { apiClient } from "@/services/api";
import {
  ApiResponse,
  MyWalletPayload,
  SubmitTopUpPayload,
  SubmitWithdrawPayload,
  TopUpRequestItem,
  WithdrawRequestItem,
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

  submitWithdraw: async (payload: SubmitWithdrawPayload) => {
    const res = await apiClient.post<ApiResponse<WithdrawRequestItem>>(
      "/wallet/withdraw",
      payload
    );
    return res.data;
  },

  cancelWithdraw: async (id: string) => {
    const res = await apiClient.post<ApiResponse<WithdrawRequestItem>>(
      `/wallet/withdraw/${id}/cancel`
    );
    return res.data;
  },
};
