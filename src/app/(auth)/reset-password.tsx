import { useState } from "react";
import {
  KeyboardAvoidingView,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useMutation } from "@tanstack/react-query";
import { useLocalSearchParams, useRouter } from "expo-router";
import { ArrowLeft } from "lucide-react-native";
import { AuthInput } from "@/components/auth/AuthInput";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { authService } from "@/services/authService";
import { useAuthStore } from "@/store/authStore";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { ApiErrorPayload } from "@/types";
import { hapticError, hapticLight, hapticSuccess, hapticWarning } from "@/utils/haptics";

export default function ResetPasswordScreen() {
  const router = useRouter();
  const setSession = useAuthStore((s) => s.setSession);
  const params = useLocalSearchParams<{ email?: string }>();
  const email = (params.email ?? "").trim().toLowerCase();

  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [errorText, setErrorText] = useState<string | null>(null);

  const resetMutation = useMutation({
    mutationFn: authService.resetPassword,
    onSuccess: async (res) => {
      hapticSuccess();
      if (res.data?.accessToken) {
        await setSession({
          accessToken: res.data.accessToken,
          refreshToken: res.data.refreshToken,
          email,
          requiresReconsent: res.data.requiresReconsent,
          latestTermsVersion: res.data.latestTermsVersion,
          latestPrivacyVersion: res.data.latestPrivacyVersion,
        });
        router.replace("/(tabs)");
        return;
      }
      router.replace("/(auth)/login");
    },
    onError: (err: ApiErrorPayload) => {
      hapticError();
      setErrorText(err.message || "Could not reset password.");
    },
  });

  const isSkipMode =
    newPassword.trim().length === 0 && confirmPassword.trim().length === 0;

  const handleSubmit = () => {
    if (isSkipMode) {
      setErrorText(null);
      resetMutation.mutate({ email, skip: true });
      return;
    }
    if (newPassword.length < 8) {
      hapticWarning();
      setErrorText("Password must be at least 8 characters.");
      return;
    }
    if (newPassword !== confirmPassword) {
      hapticWarning();
      setErrorText("Passwords do not match.");
      return;
    }
    setErrorText(null);
    resetMutation.mutate({ email, newPassword, confirmPassword });
  };

  return (
    <SafeAreaView style={styles.safe}>
      <KeyboardAvoidingView style={styles.flex} behavior="padding">
        <ScrollView
          contentContainerStyle={styles.scroll}
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
        >
          <TouchableOpacity
            onPress={() => {
              hapticLight();
              router.back();
            }}
            hitSlop={10}
            style={styles.backBtn}
            accessibilityLabel="Back"
          >
            <ArrowLeft size={20} color={COLORS.textPrimary} strokeWidth={2} />
          </TouchableOpacity>

          <Text style={styles.title}>Set new password</Text>
          <Text style={styles.subtitle}>
            Create a strong password for {email || "your account"}.
          </Text>

          <AuthInput
            label="New Password"
            placeholder="Minimum 8 characters"
            value={newPassword}
            onChangeText={setNewPassword}
            isPassword
            textContentType="newPassword"
          />
          <AuthInput
            label="Confirm Password"
            placeholder="Re-enter new password"
            value={confirmPassword}
            onChangeText={setConfirmPassword}
            isPassword
          />

          {errorText ? <Text style={styles.errorText}>{errorText}</Text> : null}

          <PrimaryButton
            title={isSkipMode ? "Skip & Continue" : "Update Password"}
            variant={isSkipMode ? "secondary" : "primary"}
            onPress={handleSubmit}
            disabled={
              !isSkipMode &&
              (newPassword.length < 8 || confirmPassword.length < 8)
            }
            loading={resetMutation.isPending}
            style={styles.cta}
          />
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: {
    flex: 1,
    backgroundColor: COLORS.bgPrimary,
  },
  flex: {
    flex: 1,
  },
  scroll: {
    flexGrow: 1,
    paddingHorizontal: SPACING.xl,
    paddingTop: SPACING.base,
    paddingBottom: SPACING.xxl,
  },
  backBtn: {
    width: 40,
    height: 40,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: SPACING.lg,
  },
  title: {
    fontSize: 28,
    fontWeight: "800",
    color: COLORS.textPrimary,
    letterSpacing: -0.4,
  },
  subtitle: {
    marginTop: 8,
    marginBottom: SPACING.xl,
    fontSize: 15,
    lineHeight: 22,
    color: COLORS.textSecondary,
  },
  errorText: {
    fontSize: 13,
    color: COLORS.brandPrimary,
    fontWeight: "500",
    marginBottom: SPACING.md,
  },
  cta: {
    marginTop: SPACING.xs,
  },
});
