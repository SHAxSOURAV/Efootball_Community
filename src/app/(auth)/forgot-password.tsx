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
import { useRouter } from "expo-router";
import { ArrowLeft } from "lucide-react-native";
import { AuthInput } from "@/components/auth/AuthInput";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { authService } from "@/services/authService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { ApiErrorPayload } from "@/types";
import { hapticError, hapticLight, hapticSuccess, hapticWarning } from "@/utils/haptics";

export default function ForgotPasswordScreen() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [errorText, setErrorText] = useState<string | null>(null);

  const forgotMutation = useMutation({
    mutationFn: authService.forgotPassword,
    onSuccess: () => {
      hapticSuccess();
      router.push({
        pathname: "/(auth)/verify-otp",
        params: { email: email.trim().toLowerCase(), mode: "reset" },
      });
    },
    onError: (err: ApiErrorPayload) => {
      hapticError();
      setErrorText(err.message || "Unable to send reset code.");
    },
  });

  const handleContinue = () => {
    const cleaned = email.trim().toLowerCase();
    if (!cleaned) {
      hapticWarning();
      setErrorText("Please enter your email address.");
      return;
    }
    setErrorText(null);
    forgotMutation.mutate(cleaned);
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

          <Text style={styles.title}>Forgot password</Text>
          <Text style={styles.subtitle}>
            Enter your registered email and we&apos;ll send a 6-digit verification code.
          </Text>

          <AuthInput
            label="Email"
            placeholder="name@example.com"
            value={email}
            onChangeText={setEmail}
            autoCapitalize="none"
            autoCorrect={false}
            keyboardType="email-address"
          />

          {errorText ? <Text style={styles.errorText}>{errorText}</Text> : null}

          <PrimaryButton
            title="Send Verification Code"
            onPress={handleContinue}
            disabled={!email.trim()}
            loading={forgotMutation.isPending}
            style={styles.cta}
          />

          <Text style={styles.spamHint}>
            If you don&apos;t see the code in your inbox, please check your Spam or Junk folder.
          </Text>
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
  spamHint: {
    marginTop: SPACING.base,
    fontSize: 13,
    lineHeight: 18,
    textAlign: "center",
    color: COLORS.textSecondary,
  },
});
