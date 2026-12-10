import { useState } from "react";
import {
  ActivityIndicator,
  FlatList,
  Modal,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { useRouter } from "expo-router";
import { SafeAreaView } from "react-native-safe-area-context";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Bell, CheckCircle2, X } from "lucide-react-native";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { announcementService } from "@/services/announcementService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { AnnouncementItem, ApiErrorPayload } from "@/types";
import { formatLocalDateTime, formatRelativeTime } from "@/utils/dateTime";
import { hapticError, hapticLight, hapticSuccess } from "@/utils/haptics";

export default function AnnouncementsScreen() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState<AnnouncementItem | null>(null);
  const [ackErr, setAckErr] = useState<string | null>(null);

  const listQuery = useQuery({
    queryKey: ["announcements-list"],
    queryFn: async () => await announcementService.getAll({ page: 1, limit: 50 }),
    staleTime: 15_000,
  });

  const markReadMutation = useMutation({
    mutationFn: (id: string) => announcementService.markRead(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["announcements-list"] });
      void queryClient.invalidateQueries({ queryKey: ["announcement-summary"] });
    },
  });

  const ackMutation = useMutation({
    mutationFn: ({ id, version }: { id: string; version: number }) =>
      announcementService.acknowledge(id, version),
    onSuccess: (res) => {
      setAckErr(null);
      setSelected((prev) =>
        prev
          ? {
              ...prev,
              isRead: true,
              isAcknowledged: true,
              acknowledgedAt:
                res.data?.acknowledgedAt ?? new Date().toISOString(),
            }
          : null
      );
      void queryClient.invalidateQueries({ queryKey: ["announcements-list"] });
      void queryClient.invalidateQueries({ queryKey: ["announcement-summary"] });
      void queryClient.invalidateQueries({
        queryKey: ["announcements-blocking"],
      });
    },
    onError: (err: unknown) => {
      hapticError();
      const apiErr = err as ApiErrorPayload;
      setAckErr(apiErr?.message || "Failed to acknowledge.");
      if (apiErr?.statusCode === 409) {
        void listQuery.refetch();
      }
    },
  });

  const openItem = (item: AnnouncementItem) => {
    hapticLight();
    setAckErr(null);
    setSelected(item);
    if (!item.isRead) {
      markReadMutation.mutate(item._id);
    }
  };

  const items = listQuery.data?.data ?? [];

  return (
    <SafeAreaView style={styles.safeArea} edges={["top"]}>
      <View style={styles.header}>
        <TouchableOpacity
          onPress={() => {
            hapticLight();
            router.back();
          }}
          style={styles.backBtn}
          hitSlop={10}
          accessibilityLabel="Back"
        >
          <ArrowLeft size={20} color={COLORS.textPrimary} strokeWidth={1.75} />
        </TouchableOpacity>
        <Text style={styles.headerTitle}>Notices</Text>
        <View style={styles.backBtnPlaceholder} />
      </View>

      {listQuery.isLoading ? (
        <View style={styles.center}>
          <ActivityIndicator color={COLORS.brandPrimary} />
        </View>
      ) : (
        <FlatList
          data={items}
          keyExtractor={(item) => item._id}
          contentContainerStyle={styles.listContent}
          refreshControl={
            <RefreshControl
              refreshing={listQuery.isRefetching}
              onRefresh={() => {
                void listQuery.refetch();
              }}
              tintColor={COLORS.brandPrimary}
            />
          }
          ListEmptyComponent={
            <View style={styles.emptyWrap}>
              <View style={styles.emptyIcon}>
                <Bell
                  size={22}
                  color={COLORS.textSecondary}
                  strokeWidth={1.75}
                />
              </View>
              <Text style={styles.emptyTitle}>No notices</Text>
              <Text style={styles.emptySub}>
                Updates and policy notices appear here.
              </Text>
            </View>
          }
          renderItem={({ item }) => {
            const pendingAck = item.requires_ack && !item.isAcknowledged;
            return (
              <TouchableOpacity
                activeOpacity={0.85}
                onPress={() => openItem(item)}
                style={styles.card}
              >
                <View style={styles.cardTop}>
                  <View style={styles.metaRow}>
                    {!item.isRead ? <View style={styles.unreadDot} /> : null}
                    <Text style={styles.metaText}>
                      {item.type} · v{item.version}
                    </Text>
                    {pendingAck ? (
                      <View style={styles.pendingPill}>
                        <Text style={styles.pendingText}>Ack needed</Text>
                      </View>
                    ) : item.isAcknowledged ? (
                      <View style={styles.ackedPill}>
                        <Text style={styles.ackedText}>Acked</Text>
                      </View>
                    ) : item.priority === "critical" ? (
                      <View style={styles.pendingPill}>
                        <Text style={styles.pendingText}>Critical</Text>
                      </View>
                    ) : null}
                  </View>
                  <Text style={styles.timeText}>
                    {formatRelativeTime(item.publish_at)}
                  </Text>
                </View>

                <Text style={styles.cardTitle} numberOfLines={1}>
                  {item.title}
                </Text>
                <Text style={styles.cardBody} numberOfLines={2}>
                  {item.content}
                </Text>
              </TouchableOpacity>
            );
          }}
        />
      )}

      <Modal
        visible={selected !== null}
        animationType="slide"
        transparent
        onRequestClose={() => setSelected(null)}
      >
        <View style={styles.modalOverlay}>
          <SafeAreaView style={styles.modalCard}>
            <View style={styles.modalHeader}>
              <Text style={styles.modalEyebrow}>
                {selected ? `${selected.type} · v${selected.version}` : ""}
              </Text>
              <TouchableOpacity
                onPress={() => setSelected(null)}
                style={styles.closeBtn}
                hitSlop={10}
              >
                <X size={18} color={COLORS.textSecondary} strokeWidth={1.75} />
              </TouchableOpacity>
            </View>

            {selected ? (
              <>
                <Text style={styles.modalTitle}>{selected.title}</Text>
                <Text style={styles.modalMeta}>
                  {formatLocalDateTime(selected.publish_at)}
                </Text>

                <ScrollView style={styles.modalScroll}>
                  <Text style={styles.modalBody}>{selected.content}</Text>
                </ScrollView>

                {ackErr ? <Text style={styles.errText}>{ackErr}</Text> : null}

                {selected.requires_ack && !selected.isAcknowledged ? (
                  <PrimaryButton
                    title="Acknowledge"
                    onPress={() =>
                      ackMutation.mutate({
                        id: selected._id,
                        version: selected.version,
                      })
                    }
                    loading={ackMutation.isPending}
                  />
                ) : selected.isAcknowledged ? (
                  <View style={styles.ackedBanner}>
                    <CheckCircle2
                      size={16}
                      color="#0F766E"
                      strokeWidth={1.75}
                    />
                    <Text style={styles.ackedBannerText}>
                      Acked{" "}
                      {selected.acknowledgedAt
                        ? formatLocalDateTime(selected.acknowledgedAt)
                        : ""}
                    </Text>
                  </View>
                ) : null}
              </>
            ) : null}
          </SafeAreaView>
        </View>
      </Modal>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safeArea: { flex: 1, backgroundColor: COLORS.bgPrimary },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: SPACING.lg,
    paddingVertical: SPACING.md,
  },
  backBtn: {
    width: 40,
    height: 40,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  backBtnPlaceholder: { width: 40 },
  headerTitle: {
    fontSize: 18,
    fontWeight: "600",
    color: COLORS.textPrimary,
    letterSpacing: -0.3,
  },
  center: { flex: 1, alignItems: "center", justifyContent: "center" },
  listContent: { paddingHorizontal: SPACING.lg, paddingBottom: 32, gap: 10 },
  emptyWrap: {
    alignItems: "center",
    justifyContent: "center",
    paddingVertical: 64,
    gap: 8,
  },
  emptyIcon: {
    width: 48,
    height: 48,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: 4,
  },
  emptyTitle: { fontSize: 16, fontWeight: "600", color: COLORS.textPrimary },
  emptySub: {
    fontSize: 13,
    color: COLORS.textSecondary,
    textAlign: "center",
    paddingHorizontal: 24,
  },
  card: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: 14,
    gap: 5,
  },
  cardTop: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  metaRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    flex: 1,
  },
  unreadDot: {
    width: 8,
    height: 8,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandPrimary,
  },
  metaText: {
    fontSize: 12,
    fontWeight: "500",
    color: COLORS.textSecondary,
    textTransform: "capitalize",
    fontVariant: ["tabular-nums"],
  },
  pendingPill: {
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderRadius: RADII.pill,
  },
  pendingText: { fontSize: 11, fontWeight: "600", color: COLORS.brandPrimary },
  ackedPill: {
    backgroundColor: "#E6F4F1",
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderRadius: RADII.pill,
  },
  ackedText: { fontSize: 11, fontWeight: "600", color: "#0F766E" },
  timeText: {
    fontSize: 12,
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
  },
  cardTitle: { fontSize: 15, fontWeight: "600", color: COLORS.textPrimary },
  cardBody: { fontSize: 13, lineHeight: 18, color: COLORS.textSecondary },
  modalOverlay: {
    flex: 1,
    backgroundColor: COLORS.backdrop,
    justifyContent: "flex-end",
  },
  modalCard: {
    backgroundColor: COLORS.bgPrimary,
    borderTopLeftRadius: RADII.sheet,
    borderTopRightRadius: RADII.sheet,
    padding: SPACING.lg,
    maxHeight: "88%",
  },
  modalHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: SPACING.sm,
  },
  modalEyebrow: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.textSecondary,
    textTransform: "capitalize",
    fontVariant: ["tabular-nums"],
  },
  closeBtn: {
    width: 36,
    height: 36,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  modalTitle: {
    fontSize: 18,
    fontWeight: "600",
    color: COLORS.textPrimary,
    marginBottom: 4,
    letterSpacing: -0.3,
  },
  modalMeta: {
    fontSize: 12,
    color: COLORS.textSecondary,
    marginBottom: 14,
    fontVariant: ["tabular-nums"],
  },
  modalScroll: {
    maxHeight: 280,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: SPACING.base,
    marginBottom: SPACING.lg,
  },
  modalBody: { fontSize: 14, lineHeight: 21, color: COLORS.textPrimary },
  errText: { fontSize: 13, color: COLORS.brandPrimary, marginBottom: 10 },
  ackedBanner: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    backgroundColor: "#E6F4F1",
    borderRadius: RADII.pill,
    paddingVertical: 12,
  },
  ackedBannerText: {
    fontSize: 13,
    fontWeight: "600",
    color: "#0F766E",
    fontVariant: ["tabular-nums"],
  },
});
