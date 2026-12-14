import { apiClient } from "@/services/api";
import {
  PickedImageFile,
  uploadSignedCloudinaryImage,
} from "@/services/userService";
import {
  ApiResponse,
  CloudinarySignatureData,
  CreateFeedbackPayload,
  FeedbackFlowCategory,
  FeedbackItem,
  FeedbackPaginationMeta,
} from "@/types";

export const feedbackService = {
  getFlow: async () => {
    const res = await apiClient.get<
      ApiResponse<{ categories: FeedbackFlowCategory[] }>
    >("/feedback/flow");
    return res.data;
  },

  uploadImage: async (asset: PickedImageFile): Promise<string> => {
    const sigRes = await apiClient.post<ApiResponse<CloudinarySignatureData>>(
      "/feedback/upload-signature",
      {}
    );
    return uploadSignedCloudinaryImage(sigRes.data.data, asset, "feedback.jpg");
  },

  createFeedback: async (payload: CreateFeedbackPayload) => {
    const res = await apiClient.post<ApiResponse<FeedbackItem>>(
      "/feedback/post-feedback",
      payload
    );
    return res.data;
  },

  listPublic: async (params?: {
    page?: number;
    limit?: number;
    sort?: "top" | "newest";
    category?: string;
  }) => {
    const res = await apiClient.get<
      ApiResponse<FeedbackItem[]> & { meta?: FeedbackPaginationMeta }
    >("/feedback/public", { params });
    return res.data;
  },

  getMy: async (params?: { page?: number; limit?: number }) => {
    const res = await apiClient.get<
      ApiResponse<FeedbackItem[]> & { meta?: FeedbackPaginationMeta }
    >("/feedback/my", { params });
    return res.data;
  },

  toggleVote: async (feedbackId: string) => {
    const res = await apiClient.post<
      ApiResponse<{ feedbackId: string; hasVoted: boolean; voteCount: number }>
    >(`/feedback/${feedbackId}/vote`);
    return res.data;
  },

  deleteFeedback: async (feedbackId: string) => {
    const res = await apiClient.delete<
      ApiResponse<{ acknowledged: boolean; deletedCount: number }>
    >("/feedback/delete-feedback", { data: { feedbackId } });
    return res.data;
  },
};
