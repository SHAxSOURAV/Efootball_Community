import { useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import { authService } from "@/services/authService";
import { promptGoogleSignIn } from "@/services/googleAuthClient";
import { useAuthStore } from "@/store/authStore";
import { ApiErrorPayload } from "@/types";
import { getDeviceFingerprint } from "@/utils/deviceId";
import { hapticError, hapticSuccess } from "@/utils/haptics";

interface UseGoogleSignInOptions {
  onError: (message: string) => void;
  onStart?: () => void;
}

export function useGoogleSignIn({ onError, onStart }: UseGoogleSignInOptions) {
  const router = useRouter();
  const setSession = useAuthStore((s) => s.setSession);
  const [prompting, setPrompting] = useState(false);
  const emailHintRef = useRef<string | undefined>(undefined);

  const mutation = useMutation({
    mutationFn: authService.googleSignIn,
    onSuccess: async (res) => {
      hapticSuccess();
      await setSession({
        accessToken: res.data.accessToken,
        refreshToken: res.data.refreshToken,
        email: emailHintRef.current,
        requiresReconsent: res.data.requiresReconsent,
        latestTermsVersion: res.data.latestTermsVersion,
        latestPrivacyVersion: res.data.latestPrivacyVersion,
      });
      router.replace("/(tabs)");
    },
    onError: (err: ApiErrorPayload) => {
      hapticError();
      onError(err.message || "Google Sign-In failed. Please try again.");
    },
  });

  const signInWithGoogle = async (options?: { referralCode?: string }) => {
    if (prompting || mutation.isPending) return;
    onStart?.();
    setPrompting(true);
    try {
      const result = await promptGoogleSignIn();
      if (result.status === "cancelled") {
        return;
      }
      if (result.status === "error") {
        hapticError();
        onError(result.message);
        return;
      }

      emailHintRef.current = result.email;
      const deviceId = await getDeviceFingerprint();
      const cleanedReferral = options?.referralCode?.trim().toUpperCase() || undefined;
      mutation.mutate({
        idToken: result.idToken,
        deviceId,
        ...(cleanedReferral ? { referralCode: cleanedReferral } : {}),
      });
    } finally {
      setPrompting(false);
    }
  };

  return {
    signInWithGoogle,
    isPending: prompting || mutation.isPending,
  };
}
