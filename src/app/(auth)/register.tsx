import { ComponentRef, useEffect, useMemo, useRef, useState } from "react";
import {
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
import { ArrowLeft, Check } from "lucide-react-native";
import { AuthInput } from "@/components/auth/AuthInput";
import { LegalViewerModal } from "@/components/auth/LegalViewerModal";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { useLegalBundle } from "@/hooks/useLegalBundle";
import { authService } from "@/services/authService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { ApiErrorPayload, LegalDocType } from "@/types";
import { getDeviceFingerprint } from "@/utils/deviceId";
import {
  hapticError,
  hapticLight,
  hapticSelection,
  hapticSuccess,
  hapticWarning,
} from "@/utils/haptics";
import { containsEmoji } from "@/utils/textValidators";

export default function RegisterScreen() {
  const router = useRouter();
  const {
    data: bundle,
    isLoading: legalLoading,
    error: legalError,
    refetch: refetchLegal,
  } = useLegalBundle();

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [referralCode, setReferralCode] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [consentChecked, setConsentChecked] = useState(false);
  const [viewerDoc, setViewerDoc] = useState<LegalDocType | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [keyboardOpen, setKeyboardOpen] = useState(false);

  const scrollRef = useRef<ComponentRef<typeof ScrollView>>(null);
  const emailRef = useRef<ComponentRef<typeof TextInput>>(null);
  const referralRef = useRef<ComponentRef<typeof TextInput>>(null);
  const passwordRef = useRef<ComponentRef<typeof TextInput>>(null);
  const confirmRef = useRef<ComponentRef<typeof TextInput>>(null);
  const focusedBottomFieldRef = useRef<"password" | "confirm" | null>(null);

  const scrollLowerFieldIntoView = (field: "password" | "confirm") => {
    focusedBottomFieldRef.current = field;
    setTimeout(() => {
      if (field === "confirm") {
        scrollRef.current?.scrollToEnd({ animated: true });
      } else {
        scrollRef.current?.scrollTo({ y: 220, animated: true });
      }
    }, 90);
  };

  useEffect(() => {
    const showSub = Keyboard.addListener("keyboardDidShow", () => {
      setKeyboardOpen(true);
      if (focusedBottomFieldRef.current) {
        scrollLowerFieldIntoView(focusedBottomFieldRef.current);
      }
    });
    const hideSub = Keyboard.addListener("keyboardDidHide", () => {
      setKeyboardOpen(false);
    });
    return () => {
      showSub.remove();
      hideSub.remove();
    };
  }, []);

  const checks = useMemo(
    () => ({
      length: password.length >= 8,
      number: /\d/.test(password),
      upper: /[A-Z]/.test(password),
    }),
    [password]
  );

  const passwordsMatch =
    password.length > 0 && confirmPassword === password;

  const signUpMutation = useMutation({
    mutationFn: authService.signUp,
    onSuccess: (res) => {
      hapticSuccess();
      const cleanedEmail = email.trim().toLowerCase();
      const cleanedName = name.trim();
      if (res.data?.nextStep === "VERIFY_OTP" || res.data?.isActive === false) {
        router.push({
          pathname: "/(auth)/verify-otp",
          params: {
            email: cleanedEmail,
            mode: "activation",
            ...(cleanedName ? { name: cleanedName } : {}),
          },
        });
        return;
      }
      router.replace("/(auth)/login");
    },
    onError: async (err: ApiErrorPayload) => {
      hapticError();
      if (err.code === "LEGAL_VERSION_OUTDATED") {
        setConsentChecked(false);
        await refetchLegal();
        setFormError(
          "Our policies were just updated. Please review and accept again."
        );
        return;
      }
      setFormError(err.message || "Unable to create account.");
    },
  });

  const canSubmit =
    Boolean(bundle) &&
    !legalLoading &&
    email.trim().length > 0 &&
    checks.length &&
    passwordsMatch &&
    consentChecked &&
    !signUpMutation.isPending;

  const handleSubmit = async () => {
    if (!bundle) {
      hapticWarning();
      setFormError("Policies are still loading. Please retry.");
      return;
    }
    if (containsEmoji(name)) {
      hapticWarning();
      setFormError("Name cannot contain emojis.");
      return;
    }
    if (name.trim().length > 24) {
      hapticWarning();
      setFormError("Full name must be at most 24 characters.");
      return;
    }
    if (!checks.length || !checks.number || !checks.upper) {
      hapticWarning();
      setFormError("Password must be 8+ chars with 1 number and 1 uppercase.");
      return;
    }
    if (!passwordsMatch) {
      hapticWarning();
      setFormError("Password and confirm password do not match.");
      return;
    }
    if (!consentChecked) {
      hapticWarning();
      setFormError("Please accept Terms & Conditions and Privacy Policy.");
      return;
    }

    setFormError(null);
    const deviceId = await getDeviceFingerprint();
    signUpMutation.mutate({
      name: name.trim() || undefined,
      email: email.trim().toLowerCase(),
      password,
      confirmPassword,
      referralCode: referralCode.trim().toUpperCase() || undefined,
      deviceId,
      acceptedTerms: true,
      acceptedPrivacy: true,
      termsVersion: bundle.terms_and_conditions.version,
      privacyVersion: bundle.privacy_policy.version,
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

          <Text style={styles.title}>Create account</Text>
          <Text style={styles.subtitle}>
            Join ECommunity in seconds
          </Text>

          <View style={styles.form}>
            <AuthInput
              label="Full Name (optional)"
              placeholder="Enter your full name"
              value={name}
              onChangeText={(value) => setName(value.slice(0, 24))}
              maxLength={24}
              textContentType="name"
              returnKeyType="next"
              onFocus={() => {
                focusedBottomFieldRef.current = null;
              }}
              onSubmitEditing={() => emailRef.current?.focus()}
            />
            <AuthInput
              ref={emailRef}
              label="Email"
              placeholder="name@example.com"
              value={email}
              onChangeText={setEmail}
              autoCapitalize="none"
              autoCorrect={false}
              keyboardType="email-address"
              textContentType="emailAddress"
              returnKeyType="next"
              onFocus={() => {
                focusedBottomFieldRef.current = null;
              }}
              onSubmitEditing={() => referralRef.current?.focus()}
            />
            <AuthInput
              ref={referralRef}
              label="Referral Code (optional)"
              placeholder="Enter invite code"
              value={referralCode}
              onChangeText={setReferralCode}
              autoCapitalize="characters"
              autoCorrect={false}
              returnKeyType="next"
              onFocus={() => {
                focusedBottomFieldRef.current = null;
              }}
              onSubmitEditing={() => passwordRef.current?.focus()}
            />
            <AuthInput
              ref={passwordRef}
              label="Password"
              placeholder="Create a strong password"
              value={password}
              onChangeText={setPassword}
              isPassword
              textContentType="newPassword"
              returnKeyType="next"
              onFocus={() => scrollLowerFieldIntoView("password")}
              onSubmitEditing={() => confirmRef.current?.focus()}
            />

            <View style={styles.checklist}>
              <StrengthChip ok={checks.length} label="8+ chars" />
              <StrengthChip ok={checks.number} label="1 number" />
              <StrengthChip ok={checks.upper} label="1 uppercase" />
            </View>

            <AuthInput
              ref={confirmRef}
              label="Confirm Password"
              placeholder="Re-enter password"
              value={confirmPassword}
              onChangeText={setConfirmPassword}
              isPassword
              returnKeyType={canSubmit ? "go" : "done"}
              onFocus={() => scrollLowerFieldIntoView("confirm")}
              onSubmitEditing={() => {
                if (canSubmit) {
                  handleSubmit();
                } else {
                  Keyboard.dismiss();
                }
              }}
              error={
                confirmPassword.length > 0 && !passwordsMatch
                  ? "Passwords do not match"
                  : null
              }
            />

            {legalError ? (
              <View style={styles.legalErrorBox}>
                <Text style={styles.legalErrorText}>
                  Unable to load policy versions.
                </Text>
                <TouchableOpacity
                  onPress={() => {
                    hapticLight();
                    void refetchLegal();
                  }}
                  hitSlop={8}
                >
                  <Text style={styles.retryLink}>Retry</Text>
                </TouchableOpacity>
              </View>
            ) : null}

            <View style={styles.consentRow}>
              <TouchableOpacity
                onPress={() => {
                  hapticSelection();
                  setConsentChecked((prev) => !prev);
                }}
                hitSlop={10}
                accessibilityRole="checkbox"
                accessibilityState={{ checked: consentChecked }}
                style={[
                  styles.checkbox,
                  consentChecked && styles.checkboxChecked,
                ]}
              >
                {consentChecked ? (
                  <Check size={14} color={COLORS.white} strokeWidth={3} />
                ) : null}
              </TouchableOpacity>

              <Text style={styles.consentText}>
                I agree to the{" "}
                <Text
                  style={styles.consentLink}
                  onPress={() => {
                    hapticLight();
                    setViewerDoc("terms_and_conditions");
                  }}
                >
                  Terms &amp; Conditions
                </Text>{" "}
                and{" "}
                <Text
                  style={styles.consentLink}
                  onPress={() => {
                    hapticLight();
                    setViewerDoc("privacy_policy");
                  }}
                >
                  Privacy Policy
                </Text>
              </Text>
            </View>

            {formError ? <Text style={styles.errorText}>{formError}</Text> : null}

            <PrimaryButton
              title="Create Account"
              onPress={handleSubmit}
              disabled={!canSubmit}
              loading={signUpMutation.isPending}
              style={styles.cta}
            />
          </View>

          <TouchableOpacity
            onPress={() => {
              hapticLight();
              router.replace("/(auth)/login");
            }}
            hitSlop={10}
            style={styles.loginLinkRow}
          >
            <Text style={styles.footerMuted}>
              Already have an account?{" "}
              <Text style={styles.footerAccent}>Log in</Text>
            </Text>
          </TouchableOpacity>
        </ScrollView>
      </KeyboardAvoidingView>

      <LegalViewerModal
        visible={viewerDoc !== null}
        document={viewerDoc && bundle ? bundle[viewerDoc] : null}
        loading={legalLoading}
        error={legalError ? "Unable to load policy document." : null}
        onRetry={() => refetchLegal()}
        onClose={() => setViewerDoc(null)}
        onAccept={() => {
          hapticSuccess();
          setConsentChecked(true);
          setViewerDoc(null);
        }}
      />
    </SafeAreaView>
  );
}

function StrengthChip({ ok, label }: { ok: boolean; label: string }) {
  return (
    <View style={[styles.chip, ok ? styles.chipOk : styles.chipIdle]}>
      <Text style={[styles.chipText, ok ? styles.chipTextOk : styles.chipTextIdle]}>
        {ok ? "✓ " : "• "}
        {label}
      </Text>
    </View>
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
    paddingBottom: SPACING.xl,
  },
  scrollKeyboardOpen: {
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
    marginTop: 6,
    marginBottom: SPACING.lg,
    fontSize: 15,
    color: COLORS.textSecondary,
  },
  form: {},
  checklist: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
    marginTop: -6,
    marginBottom: SPACING.base,
  },
  chip: {
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: RADII.pill,
  },
  chipIdle: {
    backgroundColor: COLORS.bgSurface,
  },
  chipOk: {
    backgroundColor: COLORS.textPrimary,
  },
  chipText: {
    fontSize: 12,
    fontWeight: "600",
  },
  chipTextIdle: {
    color: COLORS.textSecondary,
  },
  chipTextOk: {
    color: COLORS.white,
  },
  legalErrorBox: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderRadius: RADII.sm,
    marginBottom: SPACING.base,
  },
  legalErrorText: {
    fontSize: 13,
    color: COLORS.brandPrimary,
    fontWeight: "500",
  },
  retryLink: {
    fontSize: 13,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  consentRow: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 12,
    marginBottom: SPACING.base,
  },
  checkbox: {
    width: 22,
    height: 22,
    borderRadius: 6,
    backgroundColor: COLORS.bgSurface,
    borderWidth: 1.5,
    borderColor: COLORS.textSecondary,
    alignItems: "center",
    justifyContent: "center",
    marginTop: 2,
  },
  checkboxChecked: {
    backgroundColor: COLORS.brandPrimary,
    borderColor: COLORS.brandPrimary,
  },
  consentText: {
    flex: 1,
    fontSize: 13,
    lineHeight: 20,
    color: COLORS.textSecondary,
  },
  consentLink: {
    color: COLORS.textPrimary,
    fontWeight: "700",
    textDecorationLine: "underline",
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
  loginLinkRow: {
    marginTop: SPACING.lg,
    alignItems: "center",
    paddingVertical: 8,
  },
  footerMuted: {
    fontSize: 14,
    color: COLORS.textSecondary,
  },
  footerAccent: {
    color: COLORS.brandPrimary,
    fontWeight: "700",
  },
});
