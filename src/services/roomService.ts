import { apiClient } from "@/services/api";
import { ApiResponse, CreateRoomPayload, MatchRoomItem } from "@/types";

export interface ActiveRoomsResponse {
  statusCode: number;
  success: boolean;
  message: string;
  data: MatchRoomItem[];
  meta: {
    total: number;
    limit: number;
    ttlMinutes: number;
  };
}

export const roomService = {
  getActiveRooms: async (limit = 50) => {
    const res = await apiClient.get<ActiveRoomsResponse>("/room", {
      params: { limit },
    });
    return res.data;
  },

  createRoom: async (payload: CreateRoomPayload) => {
    const res = await apiClient.post<ApiResponse<MatchRoomItem>>(
      "/room",
      payload
    );
    return res.data;
  },

  copyRoom: async (id: string) => {
    const res = await apiClient.post<
      ApiResponse<{ _id: string; copyCount: number; isCopiedByMe: boolean }>
    >(`/room/${id}/copy`);
    return res.data;
  },

  deleteRoom: async (id: string) => {
    const res = await apiClient.delete<ApiResponse<null>>(`/room/${id}`);
    return res.data;
  },
};
