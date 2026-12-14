import { useState } from "react";
import {
  Modal,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { announcementService } from "@/services/announcementService";
import { authService } from "@/services/authService";
import { disconnectChatSocket } from "@/services/socketClient";
import { useAuthStore } from "@/store/authStore";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { ApiErrorPayload } from "@/types";
import { formatLocalDateTime } from "@/utils/dateTime";
import { hapticError, hapticHeavy, hapticSuccess } from "@/utils/haptics";

export function BlockingAnnouncementModal() {
  const queryClient = useQueryClient();
  const hydrated = useAuthStore((s) => s.hydrated);
  const hasSession = useAuthStore((s) => Boolean(s.accessToken));
  const requiresReconsent = useAuthStore((s) => s.requiresReconsent);
  const refreshToken = useAuthStore((s) => s.refreshToken);
  const clearSession = useAuthStore((s) => s.clearSession);

  const [ackError, setAckError] = useState<string | null>(null);

  const blockingQuery = useQuery({
    queryKey: ["announcements-blocking"],
    queryFn: async () => (await announcementService.getBlockingQueue()).data,
    enabled: hydrated && hasSession && !requiresReconsent,
    staleTime: 30_000,
    retry: 1,
  });

  const queue = blockingQuery.data ?? [];
  const current = queue[0] ?? null;

  const ackMutation = useMutation({
    mutationFn: async () => {
      if (!current) return null;
      return announcementService.acknowledge(current._id, current.version);
    },
    onSuccess: () => {
      hapticSuccess();
      setAckError(null);
      void queryClient.invalidateQueries({ queryKey: ["announcements-blocking"] });
      void queryClient.invalidateQueries({ queryKey: ["announcement-summary"] });
      void queryClient.invalidateQueries({ queryKey: ["announcements-list"] });
    },
    onError: (err: unknown) => {
      hapticError();
      const apiErr = err as ApiErrorPayload;
      if (apiErr?.statusCode === 409) {
        setAckError("Notice updated. Refreshing...");
        void queryClient.invalidateQueries({
          queryKey: ["announcements-blocking"],
        });
        return;
      }
      setAckError(apiErr?.message || "Failed to acknowledge.");
    },
  });

  const handleSignOut = async () => {
    hapticHeavy();
    try {
      await authService.logout(refreshToken ?? undefined);
    } catch {
      // Clear local session regardless
    } finally {
      disconnectChatSocket();
      await clearSession();
    }
  };

  if (!hasSession || requiresReconsent || !current) {
    return null;
  }

  return (
    <Modal visible animationType="fade" transparent>
      <View style={styles.overlay}>
        <SafeAreaView style={styles.card}>
          <View style={styles.topRow}>
            <View style={styles.queuePill}>
              <Text style={styles.queueText}>
                1 of {queue.length} required
              </Text>
            </View>
            <View style={styles.versionPill}>
              <Text style={styles.versionText}>v{current.version}</Text>
            </View>
          </View>

          <Text style={styles.title}>{current.title}</Text>
          <Text style={styles.meta}>
            {current.type} · {formatLocalDateTime(current.publish_at)}
          </Text>

          <ScrollView
            style={styles.bodyScroll}
            showsVerticalScrollIndicator
          >
            <Text style={styles.bodyText}>{current.content}</Text>
          </ScrollView>

          {ackError ? <Text style={styles.errText}>{ackError}</Text> : null}

          <PrimaryButton
            title="Acknowledge"
            onPress={() => ackMutation.mutate()}
            loading={ackMutation.isPending}
            style={styles.btnGap}
          />

          <TouchableOpacity onPress={handleSignOut} style={styles.signOutLink}>
            <Text style={styles.signOutText}>Sign out</Text>
          </TouchableOpacity>
        </SafeAreaView>
      </View>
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
    padding: SPACING.lg,
    maxHeight: "84%",
  },
  topRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: SPACING.md,
  },
  queuePill: {
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: RADII.pill,
  },
  queueText: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.brandPrimary,
    fontVariant: ["tabular-nums"],
  },
  versionPill: {
    backgroundColor: COLORS.bgSurface,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: RADII.pill,
  },
  versionText: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
  },
  title: {
    fontSize: 18,
    fontWeight: "600",
    color: COLORS.textPrimary,
    marginBottom: 4,
    letterSpacing: -0.3,
  },
  meta: {
    fontSize: 12,
    color: COLORS.textSecondary,
    textTransform: "capitalize",
    marginBottom: SPACING.md,
    fontVariant: ["tabular-nums"],
  },
  bodyScroll: {
    maxHeight: 240,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: SPACING.base,
    marginBottom: SPACING.lg,
  },
  bodyText: {
    fontSize: 14,
    lineHeight: 21,
    color: COLORS.textPrimary,
  },
  errText: {
    fontSize: 13,
    color: COLORS.brandPrimary,
    marginBottom: 10,
  },
  btnGap: {
    marginBottom: SPACING.sm,
  },
  signOutLink: {
    alignItems: "center",
    paddingVertical: 8,
  },
  signOutText: {
    fontSize: 13,
    fontWeight: "500",
    color: COLORS.textSecondary,
  },
});
