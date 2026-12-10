import { fetch as expoFetch } from "expo/fetch";
import { File as ExpoFile } from "expo-file-system";
import { apiClient } from "@/services/api";
import {
  ActivitySummaryData,
  ApiResponse,
  CloudinarySignatureData,
  CursorPaginatedResponse,
  FollowNetworkUser,
  PublicPlayerProfile,
  UpdateProfilePayload,
  UserProfileData,
} from "@/types";

export interface PickedImageFile {
  uri: string;
  fileName?: string | null;
  mimeType?: string | null;
  fileSize?: number | null;
}

export async function uploadSignedCloudinaryImage(
  sig: CloudinarySignatureData,
  asset: PickedImageFile,
  fallbackName: string
): Promise<string> {
  if (!sig.configured) {
    throw new Error("Cloudinary is not configured on the server.");
  }

  if (asset.fileSize && asset.fileSize > sig.maxFileSizeBytes) {
    const limitMb = Math.round(sig.maxFileSizeBytes / (1024 * 1024));
    throw new Error(`Image exceeds the ${limitMb} MB limit.`);
  }

  const formData = new FormData();
  if (asset.uri.startsWith("file://") || asset.uri.startsWith("content://")) {
    formData.append("file", new ExpoFile(asset.uri) as unknown as Blob);
  } else {
    formData.append("file", {
      uri: asset.uri,
      name: asset.fileName || fallbackName,
      type: asset.mimeType || "image/jpeg",
    } as unknown as Blob);
  }
  formData.append("api_key", sig.apiKey);
  formData.append("timestamp", String(sig.timestamp));
  formData.append("signature", sig.signature);
  formData.append("folder", sig.folder);
  if (sig.transformation) {
    formData.append("transformation", sig.transformation);
  }

  const uploadRes = await expoFetch(sig.uploadUrl, {
    method: "POST",
    body: formData,
  });
  const json = (await uploadRes.json()) as {
    secure_url?: string;
    error?: { message?: string };
  };
  if (!uploadRes.ok || !json.secure_url) {
    throw new Error(json.error?.message || "Cloudinary image upload failed.");
  }
  return json.secure_url;
}

export const userService = {
  getProfile: async () => {
    const res = await apiClient.get<ApiResponse<UserProfileData>>("/user/profile");
    return res.data;
  },

  updateProfile: async (payload: UpdateProfilePayload) => {
    const res = await apiClient.patch<ApiResponse<UserProfileData>>(
      "/user/edit-profile",
      payload
    );
    return res.data;
  },

  getUploadSignature: async (assetType: "profile_image" | "game_plan_image") => {
    const res = await apiClient.post<ApiResponse<CloudinarySignatureData>>(
      "/user/upload-signature",
      { assetType }
    );
    return res.data;
  },

  uploadImageToCloudinary: async (
    assetType: "profile_image" | "game_plan_image",
    asset: PickedImageFile
  ): Promise<string> => {
    const sigRes = await userService.getUploadSignature(assetType);
    const fallbackName =
      assetType === "profile_image" ? "profile.jpg" : "game_plan.jpg";
    return uploadSignedCloudinaryImage(sigRes.data, asset, fallbackName);
  },

  getPublicProfile: async (authId: string) => {
    const res = await apiClient.get<ApiResponse<PublicPlayerProfile>>(
      `/user/${authId}/public-profile`
    );
    return res.data;
  },

  toggleFollow: async (authId: string) => {
    const res = await apiClient.post<
      ApiResponse<{ following: boolean; followerCount: number }>
    >(`/user/${authId}/follow`);
    return res.data;
  },

  toggleBlock: async (authId: string) => {
    const res = await apiClient.post<ApiResponse<{ blocked: boolean }>>(
      `/user/${authId}/block`
    );
    return res.data;
  },

  getActivitySummary: async () => {
    const res = await apiClient.get<ApiResponse<ActivitySummaryData>>(
      "/user/me/activity-summary"
    );
    return res.data;
  },

  getMyFollowing: async (params?: { cursor?: string; limit?: number }) => {
    const res = await apiClient.get<CursorPaginatedResponse<FollowNetworkUser>>(
      "/user/me/following",
      { params }
    );
    return res.data;
  },

  getMyFollowers: async (params?: { cursor?: string; limit?: number }) => {
    const res = await apiClient.get<CursorPaginatedResponse<FollowNetworkUser>>(
      "/user/me/followers",
      { params }
    );
    return res.data;
  },
};
