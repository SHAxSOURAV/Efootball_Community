import { useEffect, useMemo, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  FlatList,
  LayoutAnimation,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { useRouter } from "expo-router";
import { SafeAreaView } from "react-native-safe-area-context";
import {
  InfiniteData,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  ArrowLeft,
  Bell,
  CheckCheck,
  ChevronRight,
  Megaphone,
  Trash2,
} from "lucide-react-native";
import { navigateFromNotificationData } from "@/components/common/InAppNotificationBanner";
import { SwipeableNotificationRow } from "@/components/common/SwipeableNotificationRow";
import { announcementService } from "@/services/announcementService";
import { notificationService } from "@/services/notificationService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { ApiResponse, NotificationItem, NotificationListMeta } from "@/types";
import {
  hapticError,
  hapticLight,
  hapticSelection,
  hapticSuccess,
} from "@/utils/haptics";

type FilterKey = string;

const TYPE_DISPLAY_ORDER = [
  "payment",
  "marketplace",
  "giveaway",
  "reward",
  "announcement",
  "chat",
  "room",
  "post",
  "social",
  "security",
  "promotion",
  "auth",
  "system",
] as const;

const TYPE_LABELS: Record<string, string> = {
  payment: "Wallet",
  marketplace: "Trades",
  giveaway: "Giveaways",
  reward: "Rewards",
  announcement: "Notices",
  chat: "Chat",
  room: "Rooms",
  post: "Posts",
  social: "Social",
  security: "Security",
  promotion: "Promos",
  auth: "Account",
  system: "System",
};

function formatTypeLabel(rawType: string): string {
  const mapped = TYPE_LABELS[rawType];
  if (mapped) return mapped;
  return rawType
    .split(/[_-]+/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

export default function NotificationsScreen() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [filter, setFilter] = useState<FilterKey>("all");

  const announcementSummaryQuery = useQuery({
    queryKey: ["announcement-summary"],
    queryFn: async () => (await announcementService.getSummary()).data,
    staleTime: 15_000,
  });

  const listQuery = useInfiniteQuery({
    queryKey: ["my-notifications", filter],
    initialPageParam: 1,
    queryFn: ({ pageParam }) =>
      notificationService.getAll({
        page: pageParam,
        limit: 20,
        ...(filter === "unread" ? { isRead: false } : {}),
        ...(filter !== "all" && filter !== "unread" ? { type: filter } : {}),
      }),
    getNextPageParam: (lastPage) => {
      const page = lastPage.meta?.page ?? 1;
      const totalPage = lastPage.meta?.totalPage ?? 1;
      return page < totalPage ? page + 1 : undefined;
    },
  });

  const invalidateFeeds = () => {
    void queryClient.invalidateQueries({ queryKey: ["my-notifications"] });
    void queryClient.invalidateQueries({ queryKey: ["my-notifications-unread"] });
  };

  const markReadMutation = useMutation({
    mutationFn: (id: string) => notificationService.markAsRead(id),
    onSuccess: invalidateFeeds,
  });

  const markAllMutation = useMutation({
    mutationFn: () => notificationService.markAllAsRead(),
    onSuccess: () => {
      hapticSuccess();
      invalidateFeeds();
    },
    onError: () => hapticError(),
  });

  const deleteOneMutation = useMutation({
    mutationFn: (id: string) => notificationService.deleteOne(id),
    onMutate: async (id: string) => {
      await queryClient.cancelQueries({ queryKey: ["my-notifications"] });
      let removedWasUnread = false;

      LayoutAnimation.configureNext({
        duration: 210,
        update: { type: LayoutAnimation.Types.easeInEaseOut },
      });

      queryClient.setQueriesData<
        InfiniteData<ApiResponse<NotificationItem[]> & { meta?: NotificationListMeta }>
      >({ queryKey: ["my-notifications"] }, (old) => {
        if (!old) return old;
        const updatedPages = old.pages.map((page) => {
          const target = page.data?.find((item) => item._id === id);
          if (target && !target.isRead) {
            removedWasUnread = true;
          }
          const nextData = page.data?.filter((item) => item._id !== id) ?? [];
          return {
            ...page,
            data: nextData,
            meta: page.meta
              ? {
                  ...page.meta,
                  total: Math.max(0, (page.meta.total ?? 1) - 1),
                  unreadCount:
                    removedWasUnread && typeof page.meta.unreadCount === "number"
                      ? Math.max(0, page.meta.unreadCount - 1)
                      : page.meta.unreadCount,
                }
              : page.meta,
          };
        });
        return {
          ...old,
          pages: updatedPages,
        };
      });

      queryClient.setQueryData<
        ApiResponse<{ unreadCount: number; totalCount?: number }>
      >(["my-notifications-unread"], (prev) =>
        prev?.data
          ? {
              ...prev,
              data: {
                unreadCount: removedWasUnread
                  ? Math.max(0, prev.data.unreadCount - 1)
                  : prev.data.unreadCount,
                totalCount:
                  typeof prev.data.totalCount === "number"
                    ? Math.max(0, prev.data.totalCount - 1)
                    : prev.data.totalCount,
              },
            }
          : prev
      );
    },
    onSuccess: () => {
      invalidateFeeds();
    },
    onError: () => {
      hapticError();
      invalidateFeeds();
    },
  });

  const clearAllMutation = useMutation({
    mutationFn: () => notificationService.clearAll(),
    onSuccess: () => {
      hapticSuccess();
      queryClient.setQueryData<
        ApiResponse<{ unreadCount: number; totalCount?: number }>
      >(["my-notifications-unread"], (prev) =>
        prev
          ? { ...prev, data: { unreadCount: 0, totalCount: 0 } }
          : prev
      );
      invalidateFeeds();
    },
    onError: () => hapticError(),
  });

  const items = listQuery.data?.pages.flatMap((p) => p.data ?? []) ?? [];
  const unreadCount = listQuery.data?.pages[0]?.meta?.unreadCount ?? 0;
  const availableTypes = listQuery.data?.pages[0]?.meta?.availableTypes ?? [];
  const unreadAnnouncementCount =
    (announcementSummaryQuery.data?.unreadCount ?? 0) +
    (announcementSummaryQuery.data?.pendingAckCount ?? 0);

  const filterOptions = useMemo(() => {
    const orderedTypes = [...availableTypes].sort((a, b) => {
      const ia = TYPE_DISPLAY_ORDER.indexOf(a as (typeof TYPE_DISPLAY_ORDER)[number]);
      const ib = TYPE_DISPLAY_ORDER.indexOf(b as (typeof TYPE_DISPLAY_ORDER)[number]);
      if (ia !== -1 && ib !== -1) return ia - ib;
      if (ia !== -1) return -1;
      if (ib !== -1) return 1;
      return a.localeCompare(b);
    });

    if (orderedTypes.length === 0 && unreadCount === 0 && items.length === 0) {
      return [];
    }

    const opts: Array<{ key: FilterKey; label: string }> = [
      { key: "all", label: "All" },
    ];
    if (unreadCount > 0 || filter === "unread") {
      opts.push({ key: "unread", label: "Unread" });
    }
    for (const typeKey of orderedTypes) {
      opts.push({ key: typeKey, label: formatTypeLabel(typeKey) });
    }
    return opts;
  }, [availableTypes, filter, items.length, unreadCount]);

  useEffect(() => {
    if (listQuery.isLoading || listQuery.isFetching) return;
    if (filter === "unread" && unreadCount === 0) {
      setFilter("all");
      return;
    }
    if (
      filter !== "all" &&
      filter !== "unread" &&
      !availableTypes.includes(filter)
    ) {
      setFilter("all");
    }
  }, [availableTypes, filter, listQuery.isFetching, listQuery.isLoading, unreadCount]);

  const handlePressItem = (item: NotificationItem) => {
    hapticLight();
    if (!item.isRead) {
      markReadMutation.mutate(item._id);
    }
    const payloadData = {
      ...(item.data ?? {}),
      type: String(item.data?.type || item.type || "system"),
    };
    navigateFromNotificationData(payloadData, router, {
      fromInbox: true,
      skipHaptic: true,
    });
  };

  const confirmClearAll = () => {
    Alert.alert(
      "Clear Notifications",
      "Delete all notifications from your inbox?",
      [
        { text: "Cancel", style: "cancel" },
        {
          text: "Clear All",
          style: "destructive",
          onPress: () => clearAllMutation.mutate(),
        },
      ]
    );
  };

  return (
    <SafeAreaView style={styles.safeArea} edges={["top"]}>
      <View style={styles.header}>
        <TouchableOpacity
          onPress={() => {
            hapticLight();
            router.back();
          }}
          style={styles.iconBtn}
          accessibilityLabel="Go back"
        >
          <ArrowLeft size={20} color={COLORS.textPrimary} strokeWidth={2} />
        </TouchableOpacity>
        <View style={styles.titleRow}>
          <Text style={styles.headerTitle}>Notifications</Text>
          {unreadCount > 0 ? (
            <View style={styles.countPill}>
              <Text style={styles.countPillText}>{unreadCount}</Text>
            </View>
          ) : null}
        </View>
        <View style={styles.headerActions}>
          <TouchableOpacity
            onPress={() => markAllMutation.mutate()}
            disabled={unreadCount === 0 || markAllMutation.isPending}
            style={[
              styles.iconBtn,
              unreadCount === 0 && styles.iconBtnDisabled,
            ]}
            accessibilityLabel="Mark all read"
          >
            <CheckCheck size={18} color={COLORS.textPrimary} strokeWidth={2} />
          </TouchableOpacity>
          <TouchableOpacity
            onPress={confirmClearAll}
            disabled={items.length === 0 || clearAllMutation.isPending}
            style={[
              styles.iconBtn,
              items.length === 0 && styles.iconBtnDisabled,
            ]}
            accessibilityLabel="Clear all notifications"
          >
            <Trash2 size={17} color={COLORS.textPrimary} strokeWidth={2} />
          </TouchableOpacity>
        </View>
      </View>

      <TouchableOpacity
        activeOpacity={0.85}
        onPress={() => {
          hapticLight();
          router.push("/announcements");
        }}
        style={styles.announcementsLink}
      >
        <View style={styles.announcementsLeft}>
          <View style={styles.announcementIconBox}>
            <Megaphone size={16} color={COLORS.brandPrimary} strokeWidth={2} />
          </View>
          <Text style={styles.announcementsLabel}>Platform Announcements</Text>
        </View>
        <View style={styles.announcementsRight}>
          {unreadAnnouncementCount > 0 ? (
            <View style={styles.unreadPill}>
              <Text style={styles.unreadPillText}>
                {unreadAnnouncementCount} new
              </Text>
            </View>
          ) : null}
          <ChevronRight size={16} color={COLORS.textSecondary} strokeWidth={2} />
        </View>
      </TouchableOpacity>

      {filterOptions.length > 0 ? (
        <View style={styles.filterWrap}>
          <ScrollView
            horizontal
            showsHorizontalScrollIndicator={false}
            contentContainerStyle={styles.filterRow}
          >
            {filterOptions.map((opt) => {
              const active = filter === opt.key;
              return (
                <TouchableOpacity
                  key={opt.key}
                  activeOpacity={0.8}
                  onPress={() => {
                    hapticSelection();
                    setFilter(opt.key);
                  }}
                  style={[styles.filterChip, active && styles.filterChipActive]}
                >
                  <Text
                    style={[
                      styles.filterChipText,
                      active && styles.filterChipTextActive,
                    ]}
                  >
                    {opt.label}
                  </Text>
                </TouchableOpacity>
              );
            })}
          </ScrollView>
        </View>
      ) : null}

      {listQuery.isLoading ? (
        <View style={styles.centerBox}>
          <ActivityIndicator size="small" color={COLORS.brandPrimary} />
        </View>
      ) : (
        <FlatList
          data={items}
          keyExtractor={(item) => item._id}
          contentContainerStyle={styles.listContent}
          refreshControl={
            <RefreshControl
              refreshing={listQuery.isRefetching && !listQuery.isFetchingNextPage}
              onRefresh={() => {
                void listQuery.refetch();
                void announcementSummaryQuery.refetch();
              }}
              tintColor={COLORS.brandPrimary}
            />
          }
          onEndReached={() => {
            if (listQuery.hasNextPage && !listQuery.isFetchingNextPage) {
              void listQuery.fetchNextPage();
            }
          }}
          onEndReachedThreshold={0.4}
          ListEmptyComponent={
            <View style={styles.emptyBox}>
              <Bell size={28} color={COLORS.textSecondary} strokeWidth={1.8} />
              <Text style={styles.emptyTitle}>No notifications</Text>
              <Text style={styles.emptySub}>
                Activity updates for trades, wallet, giveaways, and rooms appear here.
              </Text>
            </View>
          }
          ListFooterComponent={
            listQuery.isFetchingNextPage ? (
              <View style={styles.footerLoader}>
                <ActivityIndicator size="small" color={COLORS.brandPrimary} />
              </View>
            ) : undefined
          }
          renderItem={({ item }) => (
            <SwipeableNotificationRow
              item={item}
              onPress={handlePressItem}
              onDelete={(id) => deleteOneMutation.mutate(id)}
            />
          )}
        />
      )}
    </SafeAreaView>
  );
}

const BORDER_COLOR = "#E5E7EB";

const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
    backgroundColor: COLORS.bgSurface,
  },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: SPACING.md,
    paddingVertical: SPACING.sm,
    borderBottomWidth: 1,
    borderBottomColor: BORDER_COLOR,
    backgroundColor: COLORS.bgPrimary,
  },
  titleRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  headerTitle: {
    fontSize: 17,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  countPill: {
    backgroundColor: COLORS.brandPrimary,
    borderRadius: RADII.pill,
    paddingHorizontal: 7,
    paddingVertical: 1,
  },
  countPillText: {
    fontSize: 11,
    fontWeight: "700",
    color: COLORS.white,
  },
  headerActions: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  iconBtn: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  iconBtnDisabled: {
    opacity: 0.4,
  },
  announcementsLink: {
    marginHorizontal: SPACING.md,
    marginTop: SPACING.sm,
    paddingHorizontal: SPACING.sm + 4,
    paddingVertical: SPACING.sm + 2,
    backgroundColor: COLORS.bgPrimary,
    borderRadius: RADII.sm,
    borderWidth: 1,
    borderColor: BORDER_COLOR,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  announcementsLeft: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  announcementIconBox: {
    width: 30,
    height: 30,
    borderRadius: RADII.sm,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
  },
  announcementsLabel: {
    fontSize: 13.5,
    fontWeight: "600",
    color: COLORS.textPrimary,
  },
  announcementsRight: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  unreadPill: {
    backgroundColor: COLORS.brandPrimary,
    borderRadius: RADII.pill,
    paddingHorizontal: 8,
    paddingVertical: 2,
  },
  unreadPillText: {
    fontSize: 11,
    fontWeight: "700",
    color: COLORS.white,
  },
  filterWrap: {
    flexGrow: 0,
  },
  filterRow: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: SPACING.md,
    paddingVertical: SPACING.sm,
    gap: 8,
  },
  filterChip: {
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
    borderWidth: 1,
    borderColor: BORDER_COLOR,
  },
  filterChipActive: {
    backgroundColor: COLORS.brandPrimary,
    borderColor: COLORS.brandPrimary,
  },
  filterChipText: {
    fontSize: 12.5,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  filterChipTextActive: {
    color: COLORS.white,
  },
  centerBox: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  listContent: {
    padding: SPACING.md,
    paddingTop: 4,
    gap: 8,
    flexGrow: 1,
  },
  emptyBox: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    paddingVertical: 64,
    paddingHorizontal: SPACING.lg,
    gap: 8,
  },
  emptyTitle: {
    fontSize: 15,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  emptySub: {
    fontSize: 12.5,
    color: COLORS.textSecondary,
    textAlign: "center",
    lineHeight: 18,
  },
  footerLoader: {
    paddingVertical: SPACING.md,
    alignItems: "center",
  },
});
