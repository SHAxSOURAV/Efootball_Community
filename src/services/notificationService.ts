import { apiClient } from "@/services/api";
import { ApiResponse, NotificationItem, NotificationListMeta } from "@/types";

export const notificationService = {
  getAll: async (params?: {
    page?: number;
    limit?: number;
    isRead?: boolean;
    type?: string;
  }) => {
    const res = await apiClient.get<
      ApiResponse<NotificationItem[]> & { meta?: NotificationListMeta }
    >("/notification/get-all-notifications", { params });
    return res.data;
  },

  getUnreadCount: async () => {
    const res = await apiClient.get<
      ApiResponse<{ unreadCount: number; totalCount?: number }>
    >("/notification/unread-count");
    return res.data;
  },

  markAsRead: async (notificationId: string) => {
    const res = await apiClient.patch<
      ApiResponse<{ matchedCount: number; modifiedCount: number }>
    >("/notification/mark-as-read", { notificationId });
    return res.data;
  },

  markAllAsRead: async () => {
    const res = await apiClient.patch<
      ApiResponse<{ matchedCount: number; modifiedCount: number }>
    >("/notification/mark-all-as-read");
    return res.data;
  },

  deleteOne: async (notificationId: string) => {
    const res = await apiClient.delete<ApiResponse<NotificationItem>>(
      "/notification/delete-notification",
      { data: { notificationId } }
    );
    return res.data;
  },

  clearAll: async () => {
    const res = await apiClient.delete<ApiResponse<{ deletedCount: number }>>(
      "/notification/clear-all"
    );
    return res.data;
  },
};
