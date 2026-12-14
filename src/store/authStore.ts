import { create } from "zustand";
import { clearQueryCache } from "@/services/queryClient";
import {
  deleteSecureItem,
  getSecureItem,
  setSecureItem,
} from "@/utils/secureStorage";

const ACCESS_TOKEN_KEY = "efootball_access_token";
const REFRESH_TOKEN_KEY = "efootball_refresh_token";
const EMAIL_KEY = "efootball_user_email";

function extractJwtRole(token: string | null | undefined): string | null {
  if (!token) return null;
  try {
    const parts = token.split(".");
    if (parts.length < 2 || typeof globalThis.atob !== "function") return null;
    const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64 + "=".repeat((4 - (base64.length % 4)) % 4);
    const decoded = JSON.parse(globalThis.atob(padded)) as { role?: unknown };
    return typeof decoded?.role === "string" ? decoded.role : null;
  } catch {
    return null;
  }
}

function isDisallowedAppRole(role: string | null): boolean {
  return role === "ADMIN" || role === "SUPER_ADMIN";
}

interface AuthState {
  hydrated: boolean;
  accessToken: string | null;
  refreshToken: string | null;
  userEmail: string | null;
  requiresReconsent: boolean;
  latestTermsVersion: string | null;
  latestPrivacyVersion: string | null;
  hydrate: () => Promise<void>;
  setSession: (payload: {
    accessToken: string;
    refreshToken?: string;
    email?: string;
    requiresReconsent?: boolean;
    latestTermsVersion?: string;
    latestPrivacyVersion?: string;
  }) => Promise<void>;
  clearReconsent: () => void;
  clearSession: () => Promise<void>;
}

export const useAuthStore = create<AuthState>((set) => ({
  hydrated: false,
  accessToken: null,
  refreshToken: null,
  userEmail: null,
  requiresReconsent: false,
  latestTermsVersion: null,
  latestPrivacyVersion: null,

  hydrate: async () => {
    const [accessToken, refreshToken, userEmail] = await Promise.all([
      getSecureItem(ACCESS_TOKEN_KEY),
      getSecureItem(REFRESH_TOKEN_KEY),
      getSecureItem(EMAIL_KEY),
    ]);
    if (isDisallowedAppRole(extractJwtRole(accessToken))) {
      await Promise.all([
        deleteSecureItem(ACCESS_TOKEN_KEY),
        deleteSecureItem(REFRESH_TOKEN_KEY),
        deleteSecureItem(EMAIL_KEY),
      ]);
      set({
        hydrated: true,
        accessToken: null,
        refreshToken: null,
        userEmail: null,
      });
      return;
    }
    set({
      hydrated: true,
      accessToken,
      refreshToken,
      userEmail,
    });
  },

  setSession: async ({
    accessToken,
    refreshToken,
    email,
    requiresReconsent,
    latestTermsVersion,
    latestPrivacyVersion,
  }) => {
    if (isDisallowedAppRole(extractJwtRole(accessToken))) {
      throw new Error(
        "Admin accounts cannot sign in to the mobile app. Please use the admin dashboard."
      );
    }
    // Fresh login/activation passes email: wipe any stale query cache before switching users
    if (email) {
      await clearQueryCache();
    }

    const writes: Promise<void>[] = [setSecureItem(ACCESS_TOKEN_KEY, accessToken)];
    if (refreshToken) {
      writes.push(setSecureItem(REFRESH_TOKEN_KEY, refreshToken));
    }
    if (email) {
      writes.push(setSecureItem(EMAIL_KEY, email));
    }
    await Promise.all(writes);

    set((state) => ({
      accessToken,
      refreshToken: refreshToken ?? state.refreshToken,
      userEmail: email ?? state.userEmail,
      requiresReconsent: Boolean(requiresReconsent),
      latestTermsVersion: latestTermsVersion ?? state.latestTermsVersion,
      latestPrivacyVersion: latestPrivacyVersion ?? state.latestPrivacyVersion,
    }));
  },

  clearReconsent: () => set({ requiresReconsent: false }),

  clearSession: async () => {
    await clearQueryCache();
    await Promise.all([
      deleteSecureItem(ACCESS_TOKEN_KEY),
      deleteSecureItem(REFRESH_TOKEN_KEY),
      deleteSecureItem(EMAIL_KEY),
    ]);
    set({
      accessToken: null,
      refreshToken: null,
      userEmail: null,
      requiresReconsent: false,
      latestTermsVersion: null,
      latestPrivacyVersion: null,
    });
  },
}));
