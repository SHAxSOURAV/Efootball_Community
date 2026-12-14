import { useEffect, useState } from "react";
import {
  KeyboardAvoidingView,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useMutation } from "@tanstack/react-query";
import { useLocalSearchParams, useRouter } from "expo-router";
import { ArrowLeft, Mail } from "lucide-react-native";
import { OtpCodeInput } from "@/components/auth/OtpCodeInput";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { authService } from "@/services/authService";
import { useAuthStore } from "@/store/authStore";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { ApiErrorPayload } from "@/types";
import { hapticError, hapticLight, hapticSuccess, hapticWarning } from "@/utils/haptics";

export default function VerifyOtpScreen() {
  const router = useRouter();
  const params = useLocalSearchParams<{
    email?: string;
    mode?: string;
    name?: string;
    initialCooldown?: string;
  }>();
  const email = (params.email ?? "").trim().toLowerCase();
  const signupName = (params.name ?? "").trim();
  const mode = params.mode === "reset" ? "reset" : "activation";
  const parsedCooldown = Number(params.initialCooldown);
  const startingSeconds =
    Number.isFinite(parsedCooldown) && parsedCooldown >= 0
      ? Math.min(59, Math.floor(parsedCooldown))
      : 59;

  const setSession = useAuthStore((s) => s.setSession);
  const [code, setCode] = useState("");
  const [secondsLeft, setSecondsLeft] = useState(startingSeconds);
  const [verifyCooldown, setVerifyCooldown] = useState(0);
  const [errorText, setErrorText] = useState<string | null>(null);
  const [infoText, setInfoText] = useState<string | null>(null);

  useEffect(() => {
    if (secondsLeft <= 0) return;
    const timer = setInterval(() => {
      setSecondsLeft((prev) => Math.max(0, prev - 1));
    }, 1000);
    return () => clearInterval(timer);
  }, [secondsLeft]);

  useEffect(() => {
    if (verifyCooldown <= 0) return;
    const timer = setInterval(() => {
      setVerifyCooldown((prev) => Math.max(0, prev - 1));
    }, 1000);
    return () => clearInterval(timer);
  }, [verifyCooldown]);

  const verifyMutation = useMutation({
    mutationFn: async (otp: string) => {
      if (mode === "reset") {
        return authService.verifyResetOtp({ email, code: otp });
      }
      return authService.activateAccount({ email, activationCode: otp });
    },
    onSuccess: async (res) => {
      hapticSuccess();
      if (mode === "reset") {
        router.replace({
          pathname: "/(auth)/reset-password",
          params: { email },
        });
        return;
      }
      const data = res.data as {
        accessToken?: string;
        refreshToken?: string;
      } | null;
      if (data?.accessToken) {
        await setSession({
          accessToken: data.accessToken,
          refreshToken: data.refreshToken,
          email,
        });
        router.replace({
          pathname: "/(auth)/complete-profile",
          params: signupName ? { name: signupName } : {},
        });
        return;
      }
      router.replace("/(tabs)");
    },
    onError: (err: ApiErrorPayload) => {
      hapticError();
      setErrorText(err.message || "Invalid or expired verification code.");
    },
  });

  const resendMutation = useMutation({
    mutationFn: async () => {
      if (mode === "reset") {
        return authService.forgotPassword(email);
      }
      return authService.resendOtp(email);
    },
    onSuccess: () => {
      hapticSuccess();
      setSecondsLeft(59);
      setErrorText(null);
      setInfoText(
        "A fresh 6-digit code has been sent (valid for 5 minutes). Check your Inbox or Spam/Junk folder."
      );
    },
    onError: (err: ApiErrorPayload) => {
      hapticError();
      setErrorText(err.message || "Please wait before requesting another code.");
    },
  });

  const handleVerify = () => {
    if (verifyCooldown > 0) return;
    if (code.length !== 6) {
      hapticWarning();
      setErrorText("Enter the full 6-digit verification code.");
      return;
    }
    setErrorText(null);
    setVerifyCooldown(5);
    verifyMutation.mutate(code);
  };

  const formattedTimer = `00:${String(secondsLeft).padStart(2, "0")}`;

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

          <Text style={styles.title}>
            {mode === "reset" ? "Verify reset code" : "Verify your email"}
          </Text>
          <Text style={styles.subtitle}>
            Enter the 6-digit code sent to{" "}
            <Text style={styles.emailHighlight}>{email || "your email"}</Text>
          </Text>

          <OtpCodeInput value={code} onChange={setCode} />

          <View style={styles.spamNoteBox}>
            <Mail size={16} color={COLORS.textSecondary} strokeWidth={2} />
            <Text style={styles.spamNoteText}>
              Can&apos;t find the email? Please check your{" "}
              <Text style={styles.spamNoteBold}>Spam</Text> or{" "}
              <Text style={styles.spamNoteBold}>Junk</Text> folder.
            </Text>
          </View>

          {infoText ? <Text style={styles.infoText}>{infoText}</Text> : null}
          {errorText ? <Text style={styles.errorText}>{errorText}</Text> : null}

          <PrimaryButton
            title={
              verifyCooldown > 0 ? `Verify Code (${verifyCooldown}s)` : "Verify Code"
            }
            onPress={handleVerify}
            disabled={code.length !== 6 || verifyCooldown > 0}
            loading={verifyMutation.isPending}
          />

          <View style={styles.resendWrap}>
            {secondsLeft > 0 ? (
              <Text style={styles.timerText}>Resend code in {formattedTimer}</Text>
            ) : (
              <TouchableOpacity
                onPress={() => {
                  hapticLight();
                  resendMutation.mutate();
                }}
                disabled={resendMutation.isPending}
                hitSlop={10}
              >
                <Text style={styles.resendBtnText}>
                  {resendMutation.isPending ? "Sending..." : "Resend code"}
                </Text>
              </TouchableOpacity>
            )}
          </View>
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
    fontSize: 15,
    lineHeight: 22,
    color: COLORS.textSecondary,
  },
  emailHighlight: {
    color: COLORS.textPrimary,
    fontWeight: "600",
  },
  spamNoteBox: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.sm,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.otp,
    paddingHorizontal: SPACING.md,
    paddingVertical: SPACING.md,
    marginBottom: SPACING.lg,
  },
  spamNoteText: {
    flex: 1,
    fontSize: 13,
    lineHeight: 18,
    color: COLORS.textSecondary,
  },
  spamNoteBold: {
    color: COLORS.textPrimary,
    fontWeight: "600",
  },
  infoText: {
    fontSize: 13,
    color: COLORS.textSecondary,
    fontWeight: "500",
    marginBottom: SPACING.md,
  },
  errorText: {
    fontSize: 13,
    color: COLORS.brandPrimary,
    fontWeight: "500",
    marginBottom: SPACING.md,
  },
  resendWrap: {
    marginTop: SPACING.lg,
    alignItems: "center",
  },
  timerText: {
    fontSize: 14,
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
  },
  resendBtnText: {
    fontSize: 14,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
});
