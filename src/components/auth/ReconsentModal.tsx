import { useState } from "react";
import { Modal, StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { ShieldAlert } from "lucide-react-native";
import { LegalViewerModal } from "@/components/auth/LegalViewerModal";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { useLegalBundle } from "@/hooks/useLegalBundle";
import { legalService } from "@/services/legalService";
import { disconnectChatSocket } from "@/services/socketClient";
import { useAuthStore } from "@/store/authStore";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { LegalDocType } from "@/types";
import { hapticError, hapticHeavy, hapticLight, hapticSuccess } from "@/utils/haptics";

export function ReconsentModal() {
  const requiresReconsent = useAuthStore((s) => s.requiresReconsent);
  const clearReconsent = useAuthStore((s) => s.clearReconsent);
  const clearSession = useAuthStore((s) => s.clearSession);

  const { data: bundle, isLoading, error, refetch } = useLegalBundle();
  const [viewerType, setViewerType] = useState<LegalDocType | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  if (!requiresReconsent) {
    return null;
  }

  const handleAcceptAll = async () => {
    if (!bundle) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      await Promise.all([
        legalService.recordConsent(
          "terms_and_conditions",
          bundle.terms_and_conditions.version
        ),
        legalService.recordConsent(
          "privacy_policy",
          bundle.privacy_policy.version
        ),
      ]);
      clearReconsent();
      hapticSuccess();
    } catch {
      hapticError();
      setSubmitError("Could not record consent. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSignOut = async () => {
    hapticHeavy();
    disconnectChatSocket();
    await clearSession();
  };

  return (
    <Modal visible={requiresReconsent} animationType="fade" transparent>
      <View style={styles.overlay}>
        <SafeAreaView style={styles.card}>
          <View style={styles.iconCircle}>
            <ShieldAlert size={24} color={COLORS.brandPrimary} strokeWidth={2} />
          </View>
          <Text style={styles.title}>Updated Legal Policies</Text>
          <Text style={styles.subtitle}>
            We updated our Terms &amp; Conditions and Privacy Policy. Please review and accept the latest versions to continue using Efootball Community.
          </Text>

          <View style={styles.linksRow}>
            <TouchableOpacity
              onPress={() => {
                hapticLight();
                setViewerType("terms_and_conditions");
              }}
              style={styles.docPill}
            >
              <Text style={styles.docPillText}>
                Terms v{bundle?.terms_and_conditions.version ?? "1.0.0"}
              </Text>
            </TouchableOpacity>
            <TouchableOpacity
              onPress={() => {
                hapticLight();
                setViewerType("privacy_policy");
              }}
              style={styles.docPill}
            >
              <Text style={styles.docPillText}>
                Privacy v{bundle?.privacy_policy.version ?? "1.0.0"}
              </Text>
            </TouchableOpacity>
          </View>

          {submitError ? <Text style={styles.err}>{submitError}</Text> : null}
          {error ? (
            <PrimaryButton
              title="Retry Loading Policies"
              variant="secondary"
              onPress={() => refetch()}
              style={styles.btnGap}
            />
          ) : (
            <PrimaryButton
              title="Accept & Continue"
              onPress={handleAcceptAll}
              disabled={isLoading || !bundle}
              loading={submitting}
              style={styles.btnGap}
            />
          )}

          <TouchableOpacity onPress={handleSignOut} style={styles.signOutLink}>
            <Text style={styles.signOutText}>Sign out instead</Text>
          </TouchableOpacity>
        </SafeAreaView>
      </View>

      <LegalViewerModal
        visible={viewerType !== null}
        document={viewerType && bundle ? bundle[viewerType] : null}
        loading={isLoading}
        error={error ? "Unable to load policy document." : null}
        onRetry={() => refetch()}
        onClose={() => setViewerType(null)}
      />
    </Modal>
  );
}

const styles = StyleSheet.create({
  overlay: {
    flex: 1,
    backgroundColor: COLORS.backdrop,
    justifyContent: "center",
    padding: SPACING.lg,
  },
  card: {
    backgroundColor: COLORS.bgPrimary,
    borderRadius: RADII.sheet,
    padding: SPACING.xl,
  },
  iconCircle: {
    width: 48,
    height: 48,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: SPACING.base,
  },
  title: {
    fontSize: 20,
    fontWeight: "700",
    color: COLORS.textPrimary,
    marginBottom: 8,
  },
  subtitle: {
    fontSize: 14,
    lineHeight: 20,
    color: COLORS.textSecondary,
    marginBottom: SPACING.base,
  },
  linksRow: {
    flexDirection: "row",
    gap: 10,
    marginBottom: SPACING.lg,
  },
  docPill: {
    backgroundColor: COLORS.bgSurface,
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderRadius: RADII.pill,
  },
  docPillText: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textPrimary,
  },
  err: {
    fontSize: 13,
    color: COLORS.brandPrimary,
    marginBottom: 10,
  },
  btnGap: {
    marginBottom: SPACING.md,
  },
  signOutLink: {
    alignItems: "center",
    paddingVertical: 8,
  },
  signOutText: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
});
