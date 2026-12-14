import { apiClient } from "@/services/api";
import { ApiResponse, AuthSessionData, SignUpData } from "@/types";

export interface SignUpPayload {
  name?: string;
  email: string;
  password: string;
  confirmPassword: string;
  referralCode?: string;
  deviceId?: string;
  acceptedTerms: boolean;
  acceptedPrivacy: boolean;
  termsVersion: string;
  privacyVersion: string;
}

export const authService = {
  signIn: async (payload: { email: string; password: string }) => {
    const res = await apiClient.post<ApiResponse<AuthSessionData>>(
      "/auth/sign-in",
      payload
    );
    return res.data;
  },

  googleSignIn: async (payload: {
    idToken: string;
    referralCode?: string;
    deviceId?: string;
  }) => {
    const res = await apiClient.post<ApiResponse<AuthSessionData>>(
      "/auth/google-sign-in",
      payload
    );
    return res.data;
  },

  signUp: async (payload: SignUpPayload) => {
    const res = await apiClient.post<ApiResponse<SignUpData>>(
      "/auth/sign-up",
      payload
    );
    return res.data;
  },

  activateAccount: async (payload: { email: string; activationCode: string }) => {
    const res = await apiClient.post<ApiResponse<AuthSessionData>>(
      "/auth/activate-account",
      payload
    );
    return res.data;
  },

  resendOtp: async (email: string) => {
    const res = await apiClient.post<ApiResponse<null>>("/auth/resend-otp", {
      email,
    });
    return res.data;
  },

  forgotPassword: async (email: string) => {
    const res = await apiClient.post<ApiResponse<null>>("/auth/forgot-password", {
      email,
    });
    return res.data;
  },

  verifyResetOtp: async (payload: { email: string; code: string }) => {
    const res = await apiClient.post<ApiResponse<null>>("/auth/verify-otp", payload);
    return res.data;
  },

  resetPassword: async (payload: {
    email: string;
    newPassword?: string;
    confirmPassword?: string;
    skip?: boolean;
  }) => {
    const res = await apiClient.post<ApiResponse<AuthSessionData>>(
      "/auth/reset-password",
      payload
    );
    return res.data;
  },

  logout: async (refreshToken?: string | null) => {
    const res = await apiClient.post<ApiResponse<null>>("/auth/logout", {
      refreshToken,
    });
    return res.data;
  },

  deleteMe: async (password?: string) => {
    const res = await apiClient.delete<ApiResponse<null>>("/auth/me", {
      data: password ? { password } : {},
    });
    return res.data;
  },
};
