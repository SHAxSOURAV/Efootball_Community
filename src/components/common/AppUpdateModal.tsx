import { useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  Platform,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Download, ShieldAlert, X } from "lucide-react-native";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { DismissableModal } from "@/components/common/DismissableModal";
import {
  checkAppVersion,
  DownloadInstallHandle,
  getInstalledAppVersion,
  InstallPhase,
  openUnknownAppSourcesSettings,
  startUpdateDownloadAndInstall,
} from "@/services/updateService";
import { useUpdateStore } from "@/store/updateStore";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { hapticError, hapticLight, hapticSuccess } from "@/utils/haptics";

function formatFileSize(bytes: number): string {
  if (!bytes || bytes <= 0) return "";
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function AppUpdateModal({ ready = true }: { ready?: boolean }) {
  const installed = getInstalledAppVersion();
  const manualOpen = useUpdateStore((s) => s.manualOpen);
  const dismissedVersionCode = useUpdateStore((s) => s.dismissedVersionCode);
  const closeManual = useUpdateStore((s) => s.closeManual);
  const dismissVersion = useUpdateStore((s) => s.dismissVersion);

  const [phase, setPhase] = useState<InstallPhase | "idle">("idle");
  const [progress, setProgress] = useState(0);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [needsPermissionHint, setNeedsPermissionHint] = useState(false);
  const taskRef = useRef<DownloadInstallHandle | null>(null);

  const versionQuery = useQuery({
    queryKey: ["app-version-check", installed.platform, installed.versionCode],
    queryFn: checkAppVersion,
    enabled: ready,
    staleTime: 1000 * 60 * 15,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    retry: false,
  });

  useEffect(() => {
    if (manualOpen) {
      setErrorMsg(null);
      setNeedsPermissionHint(false);
      if (!versionQuery.isFetching) {
        void versionQuery.refetch();
      }
    }
  }, [manualOpen]);

  const data = versionQuery.data;
  const latest = data?.latest ?? null;
  const hasUpdate = Boolean(data?.hasUpdate && latest);
  const forceUpdate = Boolean(hasUpdate && data?.forceUpdate);

  const autoVisible = Boolean(
    ready &&
      hasUpdate &&
      latest &&
      (forceUpdate || dismissedVersionCode !== latest.versionCode)
  );
  const visible = ready && (manualOpen || autoVisible);
  const busy = phase !== "idle";

  const handleClose = () => {
    if (forceUpdate || busy) return;
    hapticLight();
    setErrorMsg(null);
    setNeedsPermissionHint(false);
    if (hasUpdate && latest) {
      dismissVersion(latest.versionCode);
    } else {
      closeManual();
    }
  };

  const handleInstall = async () => {
    if (!latest) return;
    setErrorMsg(null);
    setNeedsPermissionHint(false);
    setProgress(0);
    setPhase("downloading");

    const handle = startUpdateDownloadAndInstall({
      downloadUrl: latest.downloadUrl,
      versionCode: latest.versionCode,
      expectedSha256: latest.sha256,
      onProgress: setProgress,
      onPhase: setPhase,
    });
    taskRef.current = handle;

    try {
      await handle.promise;
      hapticSuccess();
    } catch (err: unknown) {
      const msg =
        err instanceof Error ? err.message : "Could not complete app update.";
      if (msg !== "Download cancelled") {
        hapticError();
        setErrorMsg(msg);
        if (Platform.OS === "android") {
          setNeedsPermissionHint(true);
        }
      }
    } finally {
      taskRef.current = null;
      setPhase("idle");
    }
  };

  const handleCancelDownload = () => {
    hapticLight();
    taskRef.current?.cancel();
    taskRef.current = null;
    setPhase("idle");
    setProgress(0);
  };

  if (!visible) return null;

  const actionLabel =
    phase === "downloading"
      ? `Downloading ${progress}%`
      : phase === "verifying"
      ? "Verifying file..."
      : phase === "installing"
      ? "Opening installer..."
      : "Download & Install";

  return (
    <DismissableModal
      visible={visible}
      position="center"
      dismissDisabled={forceUpdate || busy}
      overlayStyle={styles.overlay}
      onClose={handleClose}
    >
      <SafeAreaView style={styles.card}>
          <View style={styles.headerRow}>
            <View style={styles.badgePill}>
              {forceUpdate ? (
                <ShieldAlert size={14} color={COLORS.brandPrimary} strokeWidth={2} />
              ) : hasUpdate ? (
                <Download size={14} color={COLORS.brandPrimary} strokeWidth={2} />
              ) : (
                <CheckCircle2 size={14} color={COLORS.brandPrimary} strokeWidth={2} />
              )}
              <Text style={styles.badgeText}>
                {forceUpdate
                  ? "Required Update"
                  : hasUpdate
                  ? "Update Available"
                  : "App Version"}
              </Text>
            </View>

            {!forceUpdate && !busy ? (
              <TouchableOpacity
                onPress={handleClose}
                style={styles.closeBtn}
                hitSlop={10}
                accessibilityLabel="Close update dialog"
              >
                <X size={18} color={COLORS.textSecondary} strokeWidth={2} />
              </TouchableOpacity>
            ) : null}
          </View>

          {versionQuery.isFetching && !data ? (
            <View style={styles.centerBox}>
              <ActivityIndicator size="small" color={COLORS.brandPrimary} />
              <Text style={styles.subText}>Checking for updates...</Text>
            </View>
          ) : versionQuery.isError && !data ? (
            <View style={styles.centerBox}>
              <Text style={styles.title}>Unable to Check</Text>
              <Text style={styles.subText}>
                Check your internet connection and try again.
              </Text>
              <PrimaryButton
                title="Retry"
                onPress={() => void versionQuery.refetch()}
                style={styles.fullBtn}
              />
            </View>
          ) : hasUpdate && latest ? (
            <>
              <Text style={styles.title}>
                Version {latest.versionName} (Build {latest.versionCode})
              </Text>
              <Text style={styles.metaText}>
                Installed: v{installed.versionName} ({installed.versionCode})
                {latest.fileSize > 0 ? `  •  ${formatFileSize(latest.fileSize)}` : ""}
              </Text>

              <ScrollView
                style={styles.changelogScroll}
                showsVerticalScrollIndicator={false}
              >
                <Text style={styles.changelogText}>{latest.changelog}</Text>
              </ScrollView>

              {phase === "downloading" ? (
                <View style={styles.progressWrap}>
                  <View style={styles.progressTrack}>
                    <View
                      style={[styles.progressFill, { width: `${progress}%` }]}
                    />
                  </View>
                  <Text style={styles.progressLabel}>{progress}%</Text>
                </View>
              ) : null}

              {errorMsg ? <Text style={styles.errorText}>{errorMsg}</Text> : null}

              {needsPermissionHint && Platform.OS === "android" ? (
                <TouchableOpacity
                  onPress={() => void openUnknownAppSourcesSettings()}
                  style={styles.permLink}
                >
                  <Text style={styles.permLinkText}>
                    Allow app installs in Settings
                  </Text>
                </TouchableOpacity>
              ) : null}

              <PrimaryButton
                title={actionLabel}
                onPress={() => void handleInstall()}
                loading={busy}
                disabled={busy}
                style={styles.fullBtn}
              />

              {busy ? (
                <PrimaryButton
                  title="Cancel Download"
                  variant="secondary"
                  onPress={handleCancelDownload}
                  style={styles.secondaryBtn}
                />
              ) : !forceUpdate ? (
                <PrimaryButton
                  title="Later"
                  variant="secondary"
                  onPress={handleClose}
                  style={styles.secondaryBtn}
                />
              ) : null}
            </>
          ) : (
            <View style={styles.centerBox}>
              <Text style={styles.title}>Up to Date</Text>
              <Text style={styles.subText}>
                You are running v{installed.versionName} (Build {installed.versionCode}).
              </Text>
              <PrimaryButton
                title="Done"
                onPress={handleClose}
                style={styles.fullBtn}
              />
            </View>
          )}
        </SafeAreaView>
    </DismissableModal>
  );
}

const styles = StyleSheet.create({
  overlay: {
    paddingHorizontal: SPACING.xl,
  },
  card: {
    backgroundColor: COLORS.bgPrimary,
    borderRadius: RADII.sheet,
    padding: SPACING.xl,
    maxHeight: "82%",
  },
  headerRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: SPACING.md,
  },
  badgePill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: RADII.pill,
  },
  badgeText: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  closeBtn: {
    width: 32,
    height: 32,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  title: {
    fontSize: 18,
    fontWeight: "800",
    color: COLORS.textPrimary,
  },
  metaText: {
    fontSize: 12,
    color: COLORS.textSecondary,
    marginTop: 4,
    fontVariant: ["tabular-nums"],
  },
  changelogScroll: {
    marginTop: SPACING.md,
    maxHeight: 170,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.input,
    padding: SPACING.md,
  },
  changelogText: {
    fontSize: 13,
    lineHeight: 20,
    color: COLORS.textPrimary,
  },
  progressWrap: {
    marginTop: SPACING.md,
    gap: 6,
  },
  progressTrack: {
    height: 7,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    overflow: "hidden",
  },
  progressFill: {
    height: "100%",
    backgroundColor: COLORS.brandPrimary,
  },
  progressLabel: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.textSecondary,
    textAlign: "right",
    fontVariant: ["tabular-nums"],
  },
  errorText: {
    marginTop: SPACING.sm,
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.brandPrimary,
  },
  permLink: {
    marginTop: SPACING.xs,
    alignSelf: "flex-start",
  },
  permLinkText: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  centerBox: {
    alignItems: "center",
    gap: 8,
    paddingVertical: SPACING.md,
  },
  subText: {
    fontSize: 13,
    color: COLORS.textSecondary,
    textAlign: "center",
    fontVariant: ["tabular-nums"],
  },
  fullBtn: {
    marginTop: SPACING.lg,
    width: "100%",
  },
  secondaryBtn: {
    marginTop: SPACING.sm,
    width: "100%",
  },
});
