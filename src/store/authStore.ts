import { create } from "zustand";
import { AdminProfile, UserRole } from "@/types";

const ACCESS_TOKEN_KEY = "efootball_admin_access_token";
const REFRESH_TOKEN_KEY = "efootball_admin_refresh_token";
const PROFILE_KEY = "efootball_admin_profile";

interface AdminAuthState {
  hydrated: boolean;
  accessToken: string | null;
  refreshToken: string | null;
  profile: AdminProfile | null;
  role: UserRole | null;
  hydrate: () => void;
  setSession: (payload: {
    accessToken: string;
    refreshToken?: string;
    profile?: AdminProfile | null;
    role?: UserRole | null;
  }) => void;
  setProfile: (profile: AdminProfile) => void;
  clearSession: () => void;
}

export const useAdminAuthStore = create<AdminAuthState>((set) => ({
  hydrated: false,
  accessToken: null,
  refreshToken: null,
  profile: null,
  role: null,

  hydrate: () => {
    if (typeof window === "undefined") {
      set({ hydrated: true });
      return;
    }
    const accessToken = localStorage.getItem(ACCESS_TOKEN_KEY);
    const refreshToken = localStorage.getItem(REFRESH_TOKEN_KEY);
    let profile: AdminProfile | null = null;
    let role: UserRole | null = null;
    try {
      const raw = localStorage.getItem(PROFILE_KEY);
      if (raw) {
        profile = JSON.parse(raw) as AdminProfile;
        role = profile.authId?.role ?? null;
      }
    } catch {
      profile = null;
    }

    set({
      hydrated: true,
      accessToken,
      refreshToken,
      profile,
      role,
    });
  },

  setSession: ({ accessToken, refreshToken, profile, role }) => {
    if (typeof window !== "undefined") {
      localStorage.setItem(ACCESS_TOKEN_KEY, accessToken);
      if (refreshToken) {
        localStorage.setItem(REFRESH_TOKEN_KEY, refreshToken);
      }
      if (profile) {
        localStorage.setItem(PROFILE_KEY, JSON.stringify(profile));
      }
    }

    set((state) => {
      const nextProfile = profile !== undefined ? profile : state.profile;
      const nextRole = role ?? nextProfile?.authId?.role ?? state.role;
      return {
        accessToken,
        refreshToken: refreshToken ?? state.refreshToken,
        profile: nextProfile,
        role: nextRole,
      };
    });
  },

  setProfile: (profile) => {
    if (typeof window !== "undefined") {
      localStorage.setItem(PROFILE_KEY, JSON.stringify(profile));
    }
    set({
      profile,
      role: profile.authId?.role ?? null,
    });
  },

  clearSession: () => {
    if (typeof window !== "undefined") {
      localStorage.removeItem(ACCESS_TOKEN_KEY);
      localStorage.removeItem(REFRESH_TOKEN_KEY);
      localStorage.removeItem(PROFILE_KEY);
    }
    set({
      accessToken: null,
      refreshToken: null,
      profile: null,
      role: null,
    });
  },
}));
