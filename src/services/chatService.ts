import { apiClient } from "@/services/api";
import {
  PickedImageFile,
  uploadSignedCloudinaryImage,
} from "@/services/userService";
import { ApiResponse, CloudinarySignatureData } from "@/types";

export interface ChatParticipant {
  _id: string;
  authId?: string;
  name?: string;
  profile_image?: string | null;
  isOnline?: boolean;
  lastSeenAt?: string | null;
}

export type MessageStatus = "sending" | "sent" | "delivered" | "read";

export interface ChatMessageItem {
  _id: string;
  chatId: string;
  sender: string;
  receiver: string;
  message: string;
  photos?: string[];
  status?: MessageStatus;
  deliveredAt?: string | null;
  readAt?: string | null;
  isRead: boolean;
  clientTempId?: string | null;
  createdAt: string;
}

export interface MarkSeenResponse {
  chatId?: string;
  seenBy?: string;
  acknowledged: boolean;
  matchedCount: number;
  modifiedCount: number;
  readAt: string;
}

export interface ChatListItem {
  _id: string;
  participants: ChatParticipant[];
  lastMessage?: ChatMessageItem | null;
  unreadCount?: number;
  updatedAt?: string;
}

export interface ChatMessagesResponse {
  statusCode: number;
  success: boolean;
  message: string;
  data: {
    _id: string;
    participants: ChatParticipant[];
    messages: ChatMessageItem[];
  };
  meta?: {
    page: number;
    limit: number;
    total: number;
    totalPage: number;
  };
}

export const chatService = {
  getChats: async () => {
    const res = await apiClient.get<ApiResponse<ChatListItem[]>>(
      "/chat/get-all-chats"
    );
    return res.data;
  },

  getUnreadCount: async () => {
    const res = await apiClient.get<ApiResponse<{ unreadCount: number }>>(
      "/chat/unread-count"
    );
    return res.data;
  },

  startOrGetChat: async (receiverAuthId: string) => {
    const res = await apiClient.post<ApiResponse<{ _id: string }>>(
      "/chat/post-chat",
      { receiverAuthId }
    );
    return res.data;
  },

  getMessages: async (chatId: string, page = 1, limit = 30) => {
    const res = await apiClient.get<ChatMessagesResponse>(
      "/chat/get-chat-messages",
      { params: { chatId, page, limit } }
    );
    return res.data;
  },

  markSeen: async (chatId: string) => {
    const res = await apiClient.patch<ApiResponse<MarkSeenResponse>>(
      "/chat/update-message-as-seen",
      { chatId }
    );
    return res.data;
  },

  uploadChatPhoto: async (asset: PickedImageFile): Promise<string> => {
    const sigRes = await apiClient.post<ApiResponse<CloudinarySignatureData>>(
      "/chat/upload-signature",
      {}
    );
    return uploadSignedCloudinaryImage(
      sigRes.data.data,
      asset,
      "chat_photo.jpg"
    );
  },
};
