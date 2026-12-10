import axios, { AxiosError, InternalAxiosRequestConfig } from "axios";
import { appQueryClient } from "@/services/queryClient";
import { disconnectChatSocket } from "@/services/socketClient";
import { useAuthStore } from "@/store/authStore";
import { ApiErrorPayload, ApiResponse, AuthSessionData } from "@/types";

export const API_BASE_URL =
  process.env.EXPO_PUBLIC_API_URL || "http://localhost:8001/api/v1";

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

// Single-flight promise prevents duplicate /refresh-token calls under parallel 401s or socket reconnects
let refreshPromise: Promise<string | null> | null = null;

async function performRefreshAccessToken(): Promise<string | null> {
  const { refreshToken, setSession, clearSession } = useAuthStore.getState();
  if (!refreshToken) {
    disconnectChatSocket();
    await clearSession();
    return null;
  }

  try {
    const res = await axios.post<ApiResponse<AuthSessionData>>(
      `${API_BASE_URL}/auth/refresh-token`,
      { refreshToken },
      { timeout: 10000 }
    );
    const data = res.data?.data;
    if (data?.accessToken) {
      await setSession({
        accessToken: data.accessToken,
        refreshToken: data.refreshToken,
      });
      return data.accessToken;
    }
    disconnectChatSocket();
    await clearSession();
    return null;
  } catch {
    disconnectChatSocket();
    await clearSession();
    return null;
  }
}

export function refreshAccessToken(): Promise<string | null> {
  if (!refreshPromise) {
    refreshPromise = performRefreshAccessToken().finally(() => {
      refreshPromise = null;
    });
  }
  return refreshPromise;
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
