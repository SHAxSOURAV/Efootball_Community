import { useCallback, useState } from "react";
import {
  Image,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useFocusEffect, useRouter } from "expo-router";
import { SafeAreaView } from "react-native-safe-area-context";
import {
  ChevronRight,
  Download,
  Edit3,
  FileText,
  LogOut,
  MessageSquarePlus,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react-native";
import { AuthInput } from "@/components/auth/AuthInput";
import { LegalViewerModal } from "@/components/auth/LegalViewerModal";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { DismissableModal } from "@/components/common/DismissableModal";
import { FullScreenImageModal } from "@/components/profile/FullScreenImageModal";
import { ProfileActivityCard } from "@/components/profile/ProfileActivityCard";
import { useLegalBundle } from "@/hooks/useLegalBundle";
import { authService } from "@/services/authService";
import { signOutGoogle } from "@/services/googleAuthClient";
import { disconnectChatSocket } from "@/services/socketClient";
import { checkAppVersion, getInstalledAppVersion } from "@/services/updateService";
import { userService } from "@/services/userService";
import { useAuthStore } from "@/store/authStore";
import { useUpdateStore } from "@/store/updateStore";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { ApiErrorPayload, LegalDocType } from "@/types";
import { isoToDisplayDob } from "@/utils/dob";
import { hapticHeavy, hapticLight } from "@/utils/haptics";

function formatPlayStyle(value?: string | null): string {
  if (!value) return "Not set";
  return value
    .toLowerCase()
    .split("_")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

function formatGender(value?: string | null): string {
  if (!value) return "Not set";
  return value
    .toLowerCase()
    .split("_")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

export default function ProfileScreen() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const userEmail = useAuthStore((s) => s.userEmail);
  const refreshToken = useAuthStore((s) => s.refreshToken);
  const clearSession = useAuthStore((s) => s.clearSession);

  const profileQuery = useQuery({
    queryKey: ["user-profile"],
    queryFn: async () => {
      const res = await userService.getProfile();
      return res.data;
    },
  });

  const activitySummaryQuery = useQuery({
    queryKey: ["user-activity-summary"],
    queryFn: async () => {
      const res = await userService.getActivitySummary();
      return res.data;
    },
  });

  const installedApp = getInstalledAppVersion();
  const openUpdateCheck = useUpdateStore((s) => s.openManual);

  const appVersionQuery = useQuery({
    queryKey: [
      "app-version-check",
      installedApp.platform,
      installedApp.versionCode,
    ],
    queryFn: checkAppVersion,
    staleTime: 1000 * 60 * 15,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    retry: false,
  });

  useFocusEffect(
    useCallback(() => {
      void queryClient.invalidateQueries({
        queryKey: ["user-activity-summary"],
      });
    }, [queryClient])
  );

  const [signingOut, setSigningOut] = useState(false);
  const [logoutModalOpen, setLogoutModalOpen] = useState(false);
  const [legalDoc, setLegalDoc] = useState<LegalDocType | null>(null);
  const [fullScreenImage, setFullScreenImage] = useState<string | null>(null);
  const { data: bundle, isLoading, error, refetch } = useLegalBundle();
  const [deleteModalOpen, setDeleteModalOpen] = useState(false);
  const [deletePassword, setDeletePassword] = useState("");
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  const profile = profileQuery.data;
  const displayName = profile?.name || "Efootball Member";
  const displayEmail = profile?.email || userEmail || "Signed in";
  const initial = (displayName[0] ?? displayEmail[0] ?? "E").toUpperCase();

  const handleLogout = async () => {
    setSigningOut(true);
    try {
      await authService.logout(refreshToken);
    } catch {
      // Clear local session even if server revoke fails
    } finally {
      disconnectChatSocket();
      void signOutGoogle();
      await clearSession();
      setSigningOut(false);
      setLogoutModalOpen(false);
      router.replace("/(auth)/login");
    }
  };

  const handleDeleteAccount = async () => {
    setDeleteError(null);
    setDeleting(true);
    try {
      await authService.deleteMe(deletePassword || undefined);
      setDeleteModalOpen(false);
      setDeletePassword("");
      disconnectChatSocket();
      void signOutGoogle();
      await clearSession();
      router.replace("/(auth)/login");
    } catch (err: unknown) {
      const apiErr = err as Partial<ApiErrorPayload> | undefined;
      const apiMsg =
        apiErr?.message ||
        apiErr?.errorMessages?.[0]?.message ||
        "Could not delete account. Please verify your password.";
      setDeleteError(apiMsg);
    } finally {
      setDeleting(false);
    }
  };

  return (
    <SafeAreaView style={styles.safeArea} edges={["bottom"]}>
      <ScrollView
        contentContainerStyle={styles.container}
        showsVerticalScrollIndicator={false}
      >
        {/* Hero Profile Header Card */}
        <View style={styles.profileCard}>
          {profile?.profile_image ? (
            <Image
              source={{ uri: profile.profile_image }}
              style={styles.avatarImage}
            />
          ) : (
            <View style={styles.avatar}>
              <Text style={styles.avatarText}>{initial}</Text>
            </View>
          )}
          <View style={styles.profileInfo}>
            <Text style={styles.name} numberOfLines={1}>
              {displayName}
              {profile?.winnerBadge ? ` ${profile.winnerBadge}` : ""}
            </Text>
            <Text style={styles.email} numberOfLines={1}>
              {displayEmail}
            </Text>
            {profile?.playStyle || profile?.favoriteFormation ? (
              <View style={styles.badgeRow}>
                {profile.playStyle ? (
                  <View style={styles.crimsonPill}>
                    <Text style={styles.crimsonPillText}>
                      {formatPlayStyle(profile.playStyle)}
                    </Text>
                  </View>
                ) : null}
                {profile.favoriteFormation ? (
                  <View style={styles.neutralPill}>
                    <Text style={styles.neutralPillText}>
                      {profile.favoriteFormation}
                    </Text>
                  </View>
                ) : null}
              </View>
            ) : null}
          </View>
          <TouchableOpacity
            onPress={() => {
              hapticLight();
              router.push("/edit-profile");
            }}
            style={styles.editIconBtn}
            hitSlop={10}
            accessibilityLabel="Edit profile"
          >
            <Edit3 size={17} color={COLORS.brandPrimary} strokeWidth={1.75} />
          </TouchableOpacity>
        </View>

        {/* Activity & Network Rows (above Game Plan) */}
        <Text style={styles.sectionLabel}>Activity &amp; Network</Text>
        <ProfileActivityCard
          summary={activitySummaryQuery.data}
          loading={activitySummaryQuery.isLoading}
        />

        {/* Game Plan Card */}
        <Text style={styles.sectionLabel}>Game Plan</Text>
        {profile?.game_plan_image ? (
          <View style={styles.gamePlanCard}>
            <TouchableOpacity
              activeOpacity={0.9}
              onPress={() => {
                hapticLight();
                setFullScreenImage(profile.game_plan_image!);
              }}
              style={styles.gamePlanPreviewTap}
            >
              <Image
                source={{ uri: profile.game_plan_image }}
                style={styles.gamePlanPreview}
                resizeMode="cover"
              />
            </TouchableOpacity>
            <TouchableOpacity
              activeOpacity={0.85}
              onPress={() => router.push("/edit-profile")}
              style={styles.gamePlanEditBtn}
              hitSlop={8}
              accessibilityLabel="Change game plan image"
            >
              <Edit3 size={15} color={COLORS.brandPrimary} strokeWidth={1.75} />
            </TouchableOpacity>
          </View>
        ) : (
          <TouchableOpacity
            activeOpacity={0.85}
            onPress={() => router.push("/edit-profile")}
            style={styles.gamePlanCard}
          >
            <Text style={styles.gamePlanPlaceholder}>
              No game plan image yet — tap to upload
            </Text>
          </TouchableOpacity>
        )}

        {/* Player Details */}
        <Text style={styles.sectionLabel}>Player &amp; Personal Info</Text>
        <View style={styles.surfaceGroup}>
          <InfoRow label="Contact" value={profile?.phoneNumber || "Not set"} />
          <View style={styles.divider} />
          <InfoRow label="Gender" value={formatGender(profile?.gender)} />
          <View style={styles.divider} />
          <InfoRow
            label="Date of Birth"
            value={
              isoToDisplayDob(profile?.dateOfBirth) ||
              profile?.dateOfBirth ||
              "Not set"
            }
          />
          <View style={styles.divider} />
          <InfoRow
            label="Favorite Player"
            value={profile?.favoritePlayer || "Not set"}
          />
          <View style={styles.divider} />
          <InfoRow
            label="Formation"
            value={profile?.favoriteFormation || "Not set"}
          />
        </View>

        <Text style={styles.sectionLabel}>Legal &amp; Compliance</Text>
        <View style={styles.surfaceGroup}>
          <TouchableOpacity
            style={styles.menuRow}
            activeOpacity={0.75}
            onPress={() => {
              hapticLight();
              setLegalDoc("terms_and_conditions");
            }}
          >
            <View style={styles.rowLeft}>
              <FileText size={18} color={COLORS.textPrimary} strokeWidth={1.75} />
              <Text style={styles.menuText}>Terms &amp; Conditions</Text>
            </View>
            <ChevronRight size={18} color={COLORS.textMutedSpec} strokeWidth={1.75} />
          </TouchableOpacity>

          <View style={styles.divider} />

          <TouchableOpacity
            style={styles.menuRow}
            activeOpacity={0.75}
            onPress={() => {
              hapticLight();
              setLegalDoc("privacy_policy");
            }}
          >
            <View style={styles.rowLeft}>
              <ShieldCheck size={18} color={COLORS.textPrimary} strokeWidth={1.75} />
              <Text style={styles.menuText}>Privacy Policy</Text>
            </View>
            <ChevronRight size={18} color={COLORS.textMutedSpec} strokeWidth={1.75} />
          </TouchableOpacity>
        </View>

        <Text style={styles.sectionLabel}>App</Text>
        <View style={styles.surfaceGroup}>
          <TouchableOpacity
            style={styles.menuRow}
            activeOpacity={0.75}
            onPress={() => {
              hapticLight();
              openUpdateCheck();
            }}
          >
            <View style={styles.rowLeft}>
              <Download size={18} color={COLORS.textPrimary} strokeWidth={1.75} />
              <Text style={styles.menuText}>Check for Updates</Text>
            </View>
            <View style={styles.updateRowRight}>
              {appVersionQuery.data?.hasUpdate ? (
                <View style={styles.updateBadge}>
                  <Text style={styles.updateBadgeText}>Update</Text>
                </View>
              ) : (
                <Text style={styles.versionTag}>
                  v{installedApp.versionName} ({installedApp.versionCode})
                </Text>
              )}
              <ChevronRight size={18} color={COLORS.textMutedSpec} strokeWidth={1.75} />
            </View>
          </TouchableOpacity>

          <View style={styles.divider} />

          <TouchableOpacity
            style={styles.menuRow}
            activeOpacity={0.75}
            onPress={() => {
              hapticLight();
              router.push("/feedback");
            }}
          >
            <View style={styles.rowLeft}>
              <MessageSquarePlus size={18} color={COLORS.textPrimary} strokeWidth={1.75} />
              <Text style={styles.menuText}>Feedback</Text>
            </View>
            <View style={styles.updateRowRight}>
              <Text style={styles.versionTag}>Vote &amp; Report</Text>
              <ChevronRight size={18} color={COLORS.textMutedSpec} strokeWidth={1.75} />
            </View>
          </TouchableOpacity>
        </View>

        <Text style={styles.sectionLabel}>Account</Text>
        <View style={styles.surfaceGroup}>
          <TouchableOpacity
            style={styles.menuRow}
            activeOpacity={0.75}
            onPress={() => {
              hapticHeavy();
              setLogoutModalOpen(true);
            }}
            disabled={signingOut}
          >
            <View style={styles.rowLeft}>
              <LogOut size={18} color={COLORS.textPrimary} strokeWidth={1.75} />
              <Text style={styles.menuText}>Sign Out</Text>
            </View>
          </TouchableOpacity>

          <View style={styles.divider} />

          <TouchableOpacity
            style={styles.menuRow}
            activeOpacity={0.75}
            onPress={() => {
              hapticHeavy();
              setDeleteError(null);
              setDeletePassword("");
              setDeleteModalOpen(true);
            }}
          >
            <View style={styles.rowLeft}>
              <Trash2 size={18} color={COLORS.brandPrimary} strokeWidth={1.75} />
              <Text style={[styles.menuText, styles.dangerText]}>
                Delete Account
              </Text>
            </View>
          </TouchableOpacity>
        </View>

        <Text style={styles.appMetaFooter}>
          ECommunity v{installedApp.versionName} · By Sadim Hasan
        </Text>
      </ScrollView>

      <LegalViewerModal
        visible={legalDoc !== null}
        document={legalDoc && bundle ? bundle[legalDoc] : null}
        loading={isLoading}
        error={error ? "Unable to load policy document." : null}
        onRetry={() => refetch()}
        onClose={() => setLegalDoc(null)}
      />

      <FullScreenImageModal
        imageUri={fullScreenImage}
        onClose={() => setFullScreenImage(null)}
      />

      <DismissableModal
        visible={logoutModalOpen}
        position="center"
        dismissDisabled={signingOut}
        overlayStyle={styles.modalBackdrop}
        onClose={() => setLogoutModalOpen(false)}
      >
        <View style={styles.modalCard}>
          <View style={styles.modalHeader}>
            <Text style={styles.modalTitle}>Sign Out?</Text>
            <TouchableOpacity
              onPress={() => setLogoutModalOpen(false)}
              disabled={signingOut}
              hitSlop={10}
            >
              <X size={20} color={COLORS.textSecondary} strokeWidth={1.75} />
            </TouchableOpacity>
          </View>
          <Text style={styles.modalDesc}>
            Are you sure you want to sign out of your account?
          </Text>

          <PrimaryButton
            title="Sign Out"
            onPress={handleLogout}
            loading={signingOut}
            style={styles.modalBtn}
          />
          <PrimaryButton
            title="Cancel"
            variant="secondary"
            onPress={() => setLogoutModalOpen(false)}
            disabled={signingOut}
            style={styles.cancelBtn}
          />
        </View>
      </DismissableModal>

      <DismissableModal
        visible={deleteModalOpen}
        position="center"
        dismissDisabled={deleting}
        overlayStyle={styles.modalBackdrop}
        onClose={() => setDeleteModalOpen(false)}
      >
        <View style={styles.modalCardWrap}>
          <ScrollView
            keyboardShouldPersistTaps="handled"
            showsVerticalScrollIndicator={false}
            bounces={false}
          >
            <View style={styles.modalCard}>
              <View style={styles.modalHeader}>
                <Text style={styles.modalTitle}>Delete Account?</Text>
                <TouchableOpacity
                  onPress={() => setDeleteModalOpen(false)}
                  disabled={deleting}
                  hitSlop={10}
                >
                  <X size={20} color={COLORS.textSecondary} strokeWidth={1.75} />
                </TouchableOpacity>
              </View>
              <Text style={styles.modalDesc}>
                This permanently closes your account and frees your email address.
                Enter your password to confirm.
              </Text>

              <AuthInput
                label="Password"
                placeholder="Enter your password"
                value={deletePassword}
                onChangeText={(val) => {
                  setDeletePassword(val);
                  if (deleteError) setDeleteError(null);
                }}
                isPassword
                autoCapitalize="none"
                error={deleteError}
              />

              <PrimaryButton
                title="Confirm Delete Account"
                onPress={handleDeleteAccount}
                loading={deleting}
                style={styles.modalBtn}
              />
              <PrimaryButton
                title="Cancel"
                variant="secondary"
                onPress={() => setDeleteModalOpen(false)}
                disabled={deleting}
                style={styles.cancelBtn}
              />
            </View>
          </ScrollView>
        </View>
      </DismissableModal>
    </SafeAreaView>
  );
}

function InfoRow({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.infoRow}>
      <Text style={styles.infoLabel}>{label}</Text>
      <Text style={styles.infoValue} numberOfLines={1}>
        {value}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
    backgroundColor: COLORS.bgPrimary,
  },
  container: {
    paddingHorizontal: SPACING.xl,
    paddingTop: SPACING.lg,
    paddingBottom: 110,
  },
  profileCard: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: SPACING.base,
    marginBottom: SPACING.xl,
  },
  avatar: {
    width: 56,
    height: 56,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
    marginRight: SPACING.md,
  },
  avatarImage: {
    width: 56,
    height: 56,
    borderRadius: RADII.pill,
    marginRight: SPACING.md,
  },
  avatarText: {
    fontSize: 22,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  profileInfo: {
    flex: 1,
  },
  name: {
    fontSize: 17,
    fontWeight: "700",
    color: COLORS.textPrimary,
    marginBottom: 2,
  },
  email: {
    fontSize: 13,
    color: COLORS.textSecondary,
  },
  badgeRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
    marginTop: 8,
  },
  crimsonPill: {
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: RADII.pill,
  },
  crimsonPillText: {
    fontSize: 11,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  neutralPill: {
    backgroundColor: COLORS.bgPrimary,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: RADII.pill,
  },
  neutralPillText: {
    fontSize: 11,
    fontWeight: "700",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  editIconBtn: {
    width: 38,
    height: 38,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
    alignItems: "center",
    justifyContent: "center",
    marginLeft: 8,
  },
  sectionLabel: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.textMutedSpec,
    textTransform: "uppercase",
    letterSpacing: 0.6,
    marginBottom: SPACING.sm,
    marginLeft: SPACING.xs,
  },
  surfaceGroup: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    marginBottom: SPACING.xl,
    overflow: "hidden",
  },
  infoRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: SPACING.base,
    paddingVertical: 13,
    gap: SPACING.md,
  },
  infoLabel: {
    fontSize: 14,
    color: COLORS.textSecondary,
  },
  infoValue: {
    fontSize: 14,
    fontWeight: "600",
    color: COLORS.textPrimary,
    flexShrink: 1,
    textAlign: "right",
  },
  gamePlanCard: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    height: 150,
    overflow: "hidden",
    justifyContent: "center",
    alignItems: "center",
    marginBottom: SPACING.xl,
    position: "relative",
  },
  gamePlanPreviewTap: {
    width: "100%",
    height: "100%",
  },
  gamePlanPreview: {
    width: "100%",
    height: "100%",
  },
  gamePlanEditBtn: {
    position: "absolute",
    top: 10,
    right: 10,
    width: 32,
    height: 32,
    borderRadius: RADII.pill,
    backgroundColor: "rgba(255, 255, 255, 0.92)",
    alignItems: "center",
    justifyContent: "center",
    shadowColor: COLORS.textPrimary,
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.14,
    shadowRadius: 4,
    elevation: 4,
  },
  gamePlanPlaceholder: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  menuRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: SPACING.base,
    paddingVertical: 15,
  },
  rowLeft: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.md,
  },
  menuText: {
    fontSize: 15,
    fontWeight: "600",
    color: COLORS.textPrimary,
  },
  dangerText: {
    color: COLORS.brandPrimary,
  },
  updateRowRight: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  versionTag: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
  },
  updateBadge: {
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: RADII.pill,
  },
  updateBadgeText: {
    fontSize: 11,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  divider: {
    height: 1,
    backgroundColor: COLORS.bgPrimary,
    marginHorizontal: SPACING.base,
  },
  appMetaFooter: {
    textAlign: "center",
    fontSize: 11.5,
    fontWeight: "600",
    color: COLORS.textMutedSpec,
    marginTop: SPACING.lg,
    marginBottom: SPACING.sm,
  },
  modalBackdrop: {
    paddingHorizontal: SPACING.xl,
  },
  modalCardWrap: {
    width: "100%",
    maxHeight: "88%",
  },
  modalCard: {
    backgroundColor: COLORS.bgPrimary,
    borderRadius: RADII.sheet,
    padding: SPACING.xl,
  },
  modalHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: SPACING.sm,
  },
  modalTitle: {
    fontSize: 18,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  modalDesc: {
    fontSize: 14,
    lineHeight: 20,
    color: COLORS.textSecondary,
    marginBottom: SPACING.base,
  },
  modalBtn: {
    marginTop: SPACING.xs,
  },
  cancelBtn: {
    marginTop: SPACING.sm,
  },
});
