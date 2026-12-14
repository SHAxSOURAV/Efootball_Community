import axios, { AxiosError, InternalAxiosRequestConfig } from "axios";
import { appQueryClient } from "@/services/queryClient";
import { API_BASE_URL, refreshAccessToken } from "@/services/tokenRefresh";
import { useAuthStore } from "@/store/authStore";
import { ApiErrorPayload } from "@/types";

export { API_BASE_URL, refreshAccessToken };

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
  headers: {
    "Content-Type": "application/json",
  },
});

export function setAuthToken(token: string | null) {
  if (token) {
    useAuthStore.setState({ accessToken: token });
  } else {
    useAuthStore.setState({ accessToken: null });
  }
}

interface RetriableRequestConfig extends InternalAxiosRequestConfig {
  _retry?: boolean;
}

apiClient.interceptors.request.use((config) => {
  const token = useAuthStore.getState().accessToken;
  if (token && config.headers) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError<ApiErrorPayload>) => {
    const originalRequest = error.config as RetriableRequestConfig | undefined;

    if (
      error.response?.status === 401 &&
      originalRequest &&
      !originalRequest._retry &&
      !originalRequest.url?.includes("/auth/sign-in") &&
      !originalRequest.url?.includes("/auth/refresh-token")
    ) {
      originalRequest._retry = true;
      const nextToken = await refreshAccessToken();
      if (nextToken && originalRequest.headers) {
        originalRequest.headers.Authorization = `Bearer ${nextToken}`;
        return apiClient(originalRequest);
      }
    }

    const errorData: ApiErrorPayload = error.response?.data || {
      statusCode: error.response?.status || 500,
      success: false,
      message: error.message || "Network request failed",
    };
    if (error.response?.status === 403 && errorData.code === "ACK_REQUIRED") {
      void appQueryClient.invalidateQueries({
        queryKey: ["announcements-blocking"],
      });
      void appQueryClient.invalidateQueries({
        queryKey: ["announcement-summary"],
      });
    }
    return Promise.reject(errorData);
  }
);
