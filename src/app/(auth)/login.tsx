import { ComponentRef, useEffect, useRef, useState } from "react";
import {
  Image,
  Keyboard,
  KeyboardAvoidingView,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useMutation } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import { AuthInput } from "@/components/auth/AuthInput";
import { LegalViewerModal } from "@/components/auth/LegalViewerModal";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { useLegalBundle } from "@/hooks/useLegalBundle";
import { authService } from "@/services/authService";
import { useAuthStore } from "@/store/authStore";
import { COLORS, SPACING } from "@/theme/tokens";
import { ApiErrorPayload, LegalDocType } from "@/types";
import { hapticError, hapticLight, hapticSuccess } from "@/utils/haptics";

export default function LoginScreen() {
  const router = useRouter();
  const setSession = useAuthStore((s) => s.setSession);
  const { data: bundle, isLoading: legalLoading, error: legalError, refetch } =
    useLegalBundle();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [unactivatedEmail, setUnactivatedEmail] = useState<string | null>(null);
  const [viewerDoc, setViewerDoc] = useState<LegalDocType | null>(null);
  const [keyboardOpen, setKeyboardOpen] = useState(false);

  const scrollRef = useRef<ComponentRef<typeof ScrollView>>(null);
  const passwordRef = useRef<ComponentRef<typeof TextInput>>(null);

  const scrollCtaIntoView = () => {
    setTimeout(() => {
      scrollRef.current?.scrollToEnd({ animated: true });
    }, 90);
  };

  useEffect(() => {
    const showSub = Keyboard.addListener("keyboardDidShow", () => {
      setKeyboardOpen(true);
      scrollCtaIntoView();
    });
    const hideSub = Keyboard.addListener("keyboardDidHide", () => {
      setKeyboardOpen(false);
    });
    return () => {
      showSub.remove();
      hideSub.remove();
    };
  }, []);

  const loginMutation = useMutation({
    mutationFn: authService.signIn,
    onSuccess: async (res) => {
      hapticSuccess();
      setUnactivatedEmail(null);
      await setSession({
        accessToken: res.data.accessToken,
        refreshToken: res.data.refreshToken,
        email: email.trim().toLowerCase(),
        requiresReconsent: res.data.requiresReconsent,
        latestTermsVersion: res.data.latestTermsVersion,
        latestPrivacyVersion: res.data.latestPrivacyVersion,
      });
      router.replace("/(tabs)");
    },
    onError: (err: ApiErrorPayload, variables) => {
      hapticError();
      const needsActivation =
        err.code === "ACCOUNT_NOT_ACTIVATED" ||
        err.message?.toLowerCase().includes("activate your account");
      setUnactivatedEmail(needsActivation ? variables.email : null);
      setFormError(err.message || "Invalid email or password");
    },
  });

  const sendActivationMutation = useMutation({
    mutationFn: authService.resendOtp,
    onSuccess: (_res, targetEmail) => {
      hapticSuccess();
      router.push({
        pathname: "/(auth)/verify-otp",
        params: { email: targetEmail, mode: "activation" },
      });
    },
    onError: (err: ApiErrorPayload) => {
      hapticError();
      setFormError(
        err.message || "Could not send activation code. Please try again."
      );
    },
  });

  const handleLogin = () => {
    const cleanedEmail = email.trim().toLowerCase();
    if (!cleanedEmail || !password) {
      hapticError();
      setFormError("Please enter both email and password.");
      return;
    }
    setFormError(null);
    setUnactivatedEmail(null);
    loginMutation.mutate({ email: cleanedEmail, password });
  };

  const handleOpenVerifyScreen = (initialCooldown?: "0") => {
    if (!unactivatedEmail) return;
    hapticLight();
    router.push({
      pathname: "/(auth)/verify-otp",
      params: {
        email: unactivatedEmail,
        mode: "activation",
        ...(initialCooldown ? { initialCooldown } : {}),
      },
    });
  };

  return (
    <SafeAreaView style={styles.safe}>
      <KeyboardAvoidingView style={styles.flex} behavior="padding">
        <ScrollView
          ref={scrollRef}
          contentContainerStyle={[
            styles.scroll,
            keyboardOpen && styles.scrollKeyboardOpen,
          ]}
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
        >
          <View style={styles.topBlock}>
            <Image
              source={require("../../../assets/logo-landscape.png")}
              style={styles.logoImage}
              resizeMode="contain"
              accessible
              accessibilityLabel="ECommunity"
            />
            <Text style={styles.title}>Welcome back</Text>
            <Text style={styles.subtitle}>
              Sign in to your ECommunity account
            </Text>
          </View>

          <View style={styles.form}>
            <AuthInput
              label="Email"
              placeholder="name@example.com"
              value={email}
              onChangeText={(text) => {
                setEmail(text);
                if (unactivatedEmail) {
                  setUnactivatedEmail(null);
                }
              }}
              autoCapitalize="none"
              autoCorrect={false}
              keyboardType="email-address"
              textContentType="emailAddress"
              returnKeyType="next"
              onSubmitEditing={() => passwordRef.current?.focus()}
            />
            <AuthInput
              ref={passwordRef}
              label="Password"
              placeholder="Enter your password"
              value={password}
              onChangeText={setPassword}
              isPassword
              textContentType="password"
              returnKeyType="go"
              onFocus={scrollCtaIntoView}
              onSubmitEditing={handleLogin}
            />

            <TouchableOpacity
              onPress={() => {
                hapticLight();
                router.push("/(auth)/forgot-password");
              }}
              hitSlop={10}
              style={styles.forgotBtn}
            >
              <Text style={styles.forgotText}>Forgot password?</Text>
            </TouchableOpacity>

            {formError ? <Text style={styles.errorText}>{formError}</Text> : null}

            <PrimaryButton
              title={unactivatedEmail ? "Send Activation Code" : "Log In"}
              onPress={
                unactivatedEmail
                  ? () => sendActivationMutation.mutate(unactivatedEmail)
                  : handleLogin
              }
              loading={
                unactivatedEmail
                  ? sendActivationMutation.isPending
                  : loginMutation.isPending
              }
              disabled={unactivatedEmail ? false : !email.trim() || !password}
              style={styles.cta}
            />

            {unactivatedEmail ? (
              <TouchableOpacity
                onPress={() => handleOpenVerifyScreen("0")}
                hitSlop={8}
                style={styles.alreadyCodeBtn}
              >
                <Text style={styles.alreadyCodeText}>
                  Already have a 6-digit code?{" "}
                  <Text style={styles.alreadyCodeAccent}>Verify now</Text>
                </Text>
              </TouchableOpacity>
            ) : null}
          </View>

          <View style={[styles.footer, keyboardOpen && styles.footerKeyboardOpen]}>
            <TouchableOpacity
              onPress={() => router.push("/(auth)/register")}
              hitSlop={10}
              style={styles.switchRow}
            >
              <Text style={styles.footerMuted}>
                Don&apos;t have an account?{" "}
                <Text style={styles.footerAccent}>Sign up</Text>
              </Text>
            </TouchableOpacity>

            <View style={styles.legalRow}>
              <TouchableOpacity
                onPress={() => setViewerDoc("terms_and_conditions")}
                hitSlop={8}
              >
                <Text style={styles.legalLink}>Terms &amp; Conditions</Text>
              </TouchableOpacity>
              <Text style={styles.legalDot}> &bull; </Text>
              <TouchableOpacity
                onPress={() => setViewerDoc("privacy_policy")}
                hitSlop={8}
              >
                <Text style={styles.legalLink}>Privacy Policy</Text>
              </TouchableOpacity>
            </View>
          </View>
        </ScrollView>
      </KeyboardAvoidingView>

      <LegalViewerModal
        visible={viewerDoc !== null}
        document={viewerDoc && bundle ? bundle[viewerDoc] : null}
        loading={legalLoading}
        error={legalError ? "Unable to load policy document." : null}
        onRetry={() => refetch()}
        onClose={() => setViewerDoc(null)}
      />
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
    paddingTop: SPACING.lg,
    paddingBottom: SPACING.xl,
    justifyContent: "space-between",
  },
  scrollKeyboardOpen: {
    justifyContent: "flex-start",
    paddingTop: SPACING.sm,
    paddingBottom: SPACING.xxl,
  },
  topBlock: {
    marginBottom: SPACING.lg,
  },
  logoImage: {
    width: 124,
    height: 76,
    marginBottom: SPACING.sm,
    alignSelf: "flex-start",
  },
  title: {
    fontSize: 30,
    fontWeight: "800",
    color: COLORS.textPrimary,
    letterSpacing: -0.5,
  },
  subtitle: {
    marginTop: 6,
    fontSize: 15,
    color: COLORS.textSecondary,
  },
  form: {},
  forgotBtn: {
    alignSelf: "flex-end",
    marginTop: -4,
    marginBottom: SPACING.base,
    paddingVertical: 4,
  },
  forgotText: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.brandPrimary,
  },
  errorText: {
    fontSize: 13,
    color: COLORS.brandPrimary,
    fontWeight: "500",
    marginBottom: SPACING.md,
  },
  alreadyCodeBtn: {
    marginTop: SPACING.md,
    paddingVertical: 6,
    alignItems: "center",
  },
  alreadyCodeText: {
    fontSize: 13,
    color: COLORS.textSecondary,
  },
  alreadyCodeAccent: {
    color: COLORS.brandPrimary,
    fontWeight: "700",
  },
  cta: {
    marginTop: SPACING.sm,
  },
  footer: {
    marginTop: SPACING.xl,
    alignItems: "center",
    gap: 14,
  },
  footerKeyboardOpen: {
    marginTop: SPACING.md,
    gap: 10,
  },
  switchRow: {
    paddingVertical: 6,
  },
  footerMuted: {
    fontSize: 14,
    color: COLORS.textSecondary,
  },
  footerAccent: {
    color: COLORS.brandPrimary,
    fontWeight: "700",
  },
  legalRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
  },
  legalLink: {
    fontSize: 12,
    color: COLORS.textSecondary,
    textDecorationLine: "underline",
  },
  legalDot: {
    fontSize: 12,
    color: COLORS.textSecondary,
  },
});
