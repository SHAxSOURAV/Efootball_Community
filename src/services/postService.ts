import { apiClient } from "@/services/api";
import {
  PickedImageFile,
  uploadSignedCloudinaryImage,
} from "@/services/userService";
import {
  ApiResponse,
  CloudinarySignatureData,
  CommentReactionType,
  CreatePostPayload,
  CursorPaginatedResponse,
  FeedMode,
  PostCommentItem,
  PostFeedMeta,
  PostItem,
  ReportPostPayload,
  UpdatePostPayload,
} from "@/types";

export interface PostFeedResponse {
  statusCode: number;
  success: boolean;
  message: string;
  data: PostItem[];
  meta: PostFeedMeta;
}

export const postService = {
  getFeed: async (params: {
    mode?: FeedMode;
    refresh?: boolean;
    cursor?: string;
    page?: number;
    limit?: number;
    search?: string;
    tag?: string;
    authorId?: string;
  }) => {
    const res = await apiClient.get<PostFeedResponse>("/post", { params });
    return res.data;
  },

  createPost: async (payload: CreatePostPayload) => {
    const res = await apiClient.post<ApiResponse<PostItem>>("/post", payload);
    return res.data;
  },

  updatePost: async (id: string, payload: UpdatePostPayload) => {
    const res = await apiClient.patch<ApiResponse<PostItem>>(
      `/post/${id}`,
      payload
    );
    return res.data;
  },

  deletePost: async (id: string) => {
    const res = await apiClient.delete<ApiResponse<null>>(`/post/${id}`);
    return res.data;
  },

  reportPost: async (id: string, payload: ReportPostPayload) => {
    const res = await apiClient.post<
      ApiResponse<{ _id: string; reason: string }>
    >(`/post/${id}/report`, payload);
    return res.data;
  },

  toggleLike: async (id: string) => {
    const res = await apiClient.post<
      ApiResponse<{ liked: boolean; likeCount: number }>
    >(`/post/${id}/like`);
    return res.data;
  },

  getComments: async (id: string, page = 1, limit = 20) => {
    const res = await apiClient.get<ApiResponse<PostCommentItem[]>>(
      `/post/${id}/comments`,
      { params: { page, limit } }
    );
    return res.data;
  },

  getCommentReplies: async (commentId: string, page = 1, limit = 20) => {
    const res = await apiClient.get<ApiResponse<PostCommentItem[]>>(
      `/post/comments/${commentId}/replies`,
      { params: { page, limit } }
    );
    return res.data;
  },

  addComment: async (id: string, text: string, parentId?: string | null) => {
    const res = await apiClient.post<ApiResponse<PostCommentItem>>(
      `/post/${id}/comments`,
      parentId ? { text, parentId } : { text }
    );
    return res.data;
  },

  reactToComment: async (commentId: string, reaction: CommentReactionType) => {
    const res = await apiClient.post<
      ApiResponse<{
        _id: string;
        myReaction: CommentReactionType | null;
        likeCount: number;
        dislikeCount: number;
      }>
    >(`/post/comments/${commentId}/reaction`, { reaction });
    return res.data;
  },

  deleteComment: async (commentId: string) => {
    const res = await apiClient.delete<
      ApiResponse<{
        _id: string;
        postId: string;
        parentId: string | null;
        deletedCount: number;
      }>
    >(`/post/comments/${commentId}`);
    return res.data;
  },

  getUploadSignature: async () => {
    const res = await apiClient.post<ApiResponse<CloudinarySignatureData>>(
      "/post/upload-signature",
      { assetType: "post_photo" }
    );
    return res.data;
  },

  uploadPostPhoto: async (asset: PickedImageFile): Promise<string> => {
    const sigRes = await postService.getUploadSignature();
    return uploadSignedCloudinaryImage(sigRes.data, asset, "post_photo.jpg");
  },

  getMyPosts: async (params?: { cursor?: string; limit?: number }) => {
    const res = await apiClient.get<CursorPaginatedResponse<PostItem>>(
      "/post/me/posts",
      { params }
    );
    return res.data;
  },

  getLikedPosts: async (params?: { cursor?: string; limit?: number }) => {
    const res = await apiClient.get<CursorPaginatedResponse<PostItem>>(
      "/post/me/liked",
      { params }
    );
    return res.data;
  },

  getCommentedPosts: async (params?: { cursor?: string; limit?: number }) => {
    const res = await apiClient.get<CursorPaginatedResponse<PostItem>>(
      "/post/me/commented",
      { params }
    );
    return res.data;
  },
};
