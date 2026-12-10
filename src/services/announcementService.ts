import { apiClient } from "@/services/api";
import {
  AnnouncementAckResult,
  AnnouncementItem,
  AnnouncementSummary,
  ApiResponse,
} from "@/types";

export const announcementService = {
  getAll: async (params?: {
    page?: number;
    limit?: number;
    type?: string;
    pending?: boolean;
  }) => {
    const res = await apiClient.get<
      ApiResponse<AnnouncementItem[]> & {
        meta?: {
          page?: number;
          limit?: number;
          total?: number;
          totalPage?: number;
          unreadCount?: number;
          pendingAckCount?: number;
          blockingCount?: number;
        };
      }
    >("/announcements/", { params });
    return res.data;
  },

  getSummary: async () => {
    const res = await apiClient.get<ApiResponse<AnnouncementSummary>>(
      "/announcements/summary"
    );
    return res.data;
  },

  getBlockingQueue: async () => {
    const res = await apiClient.get<ApiResponse<AnnouncementItem[]>>(
      "/announcements/blocking"
    );
    return res.data;
  },

  getDetail: async (id: string) => {
    const res = await apiClient.get<ApiResponse<AnnouncementItem>>(
      `/announcements/${id}`
    );
    return res.data;
  },

  markRead: async (id: string) => {
    const res = await apiClient.post<ApiResponse<AnnouncementAckResult>>(
      `/announcements/${id}/read`
    );
    return res.data;
  },

  acknowledge: async (id: string, version: number) => {
    const res = await apiClient.post<ApiResponse<AnnouncementAckResult>>(
      `/announcements/${id}/ack`,
      { version }
    );
    return res.data;
  },
};
