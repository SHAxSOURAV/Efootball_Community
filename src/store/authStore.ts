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
