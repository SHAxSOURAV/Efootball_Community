import axios from "axios";
import { useAuthStore } from "@/store/authStore";
import { ApiResponse, AuthSessionData } from "@/types";

export const API_BASE_URL =
  process.env.EXPO_PUBLIC_API_URL || "http://localhost:8001/api/v1";

// Keyed registry lets transport clients (e.g. Socket.IO) tear down synchronously
// on refresh failure without creating a circular dependency back to api.ts.
const sessionInvalidatedHandlers = new Map<string, () => void>();

export function registerSessionInvalidatedHandler(
  key: string,
  handler: () => void
): () => void {
  sessionInvalidatedHandlers.set(key, handler);
  return () => {
    if (sessionInvalidatedHandlers.get(key) === handler) {
      sessionInvalidatedHandlers.delete(key);
    }
  };
}

function notifySessionInvalidated(): void {
  for (const handler of sessionInvalidatedHandlers.values()) {
    try {
      handler();
    } catch {
      // Never block session cleanup if a listener throws.
    }
  }
}

// Single-flight promise prevents duplicate /refresh-token calls under parallel 401s or socket reconnects
let refreshPromise: Promise<string | null> | null = null;

async function performRefreshAccessToken(): Promise<string | null> {
  const { refreshToken, setSession, clearSession } = useAuthStore.getState();
  if (!refreshToken) {
    notifySessionInvalidated();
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
    notifySessionInvalidated();
    await clearSession();
    return null;
  } catch {
    notifySessionInvalidated();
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
