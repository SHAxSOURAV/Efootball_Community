import { useEffect, useMemo, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  FlatList,
  Image,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useRouter } from "expo-router";
import {
  InfiniteData,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  ArrowLeft,
  ChevronUp,
  Globe,
  Lock,
  MessageSquarePlus,
  Plus,
  Trash2,
} from "lucide-react-native";
import {
  FALLBACK_FEEDBACK_CATEGORIES,
  FeedbackWizardModal,
} from "@/components/feedback/FeedbackWizardModal";
import { FullScreenImageModal } from "@/components/profile/FullScreenImageModal";
import { feedbackService } from "@/services/feedbackService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import {
  ApiResponse,
  FeedbackCategoryId,
  FeedbackItem,
  FeedbackPaginationMeta,
} from "@/types";
import { formatRelativeTime } from "@/utils/dateTime";
import { hapticError, hapticLight, hapticSelection, hapticSuccess } from "@/utils/haptics";

type FeedTab = "public" | "mine";
type SortMode = "top" | "newest";

const CATEGORY_LABELS: Record<FeedbackCategoryId, string> = {
  feature_request: "Feature",
  bug_report: "Bug",
  account_issue: "Account",
  payment_wallet: "Wallet",
  marketplace_trade: "Buy & Sell",
  other: "Other",
};

const CATEGORY_FILTER_LABELS: Record<FeedbackCategoryId, string> = {
  feature_request: "Features",
  bug_report: "Bugs",
  account_issue: "Account",
  payment_wallet: "Wallet",
  marketplace_trade: "Trades",
  other: "Other",
};

const CATEGORY_FILTER_ORDER: FeedbackCategoryId[] = [
  "feature_request",
  "bug_report",
  "account_issue",
  "payment_wallet",
  "marketplace_trade",
  "other",
];

function applyVotePatch(
  old: InfiniteData<ApiResponse<FeedbackItem[]> & { meta?: FeedbackPaginationMeta }> | undefined,
  feedbackId: string,
  hasVoted: boolean,
  voteCount: number
) {
  if (!old) return old;
  return {
    ...old,
    pages: old.pages.map((page) => ({
      ...page,
      data: page.data.map((item) =>
        item._id === feedbackId ? { ...item, hasVoted, voteCount } : item
      ),
    })),
  };
}

export default function FeedbackScreen() {
  const router = useRouter();
  const queryClient = useQueryClient();

  const [tab, setTab] = useState<FeedTab>("public");
  const [sortMode, setSortMode] = useState<SortMode>("top");
  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [wizardOpen, setWizardOpen] = useState(false);
  const [zoomUri, setZoomUri] = useState<string | null>(null);

  const flowQ = useQuery({
    queryKey: ["feedback-flow"],
    queryFn: async () => (await feedbackService.getFlow()).data,
    staleTime: 60 * 60 * 1000,
  });

  const publicQ = useInfiniteQuery({
    queryKey: ["public-feedbacks", sortMode, categoryFilter],
    initialPageParam: 1,
    queryFn: ({ pageParam }) =>
      feedbackService.listPublic({
        page: pageParam,
        limit: 15,
        sort: sortMode,
        category: categoryFilter === "all" ? undefined : categoryFilter,
      }),
    getNextPageParam: (lastPage) => {
      const p = lastPage.meta?.page ?? 1;
      const totalPage = lastPage.meta?.totalPage ?? 1;
      return p < totalPage ? p + 1 : undefined;
    },
  });

  const publicMeta = publicQ.data?.pages[0]?.meta;
  const publicTotal = publicMeta?.publicTotal ?? publicMeta?.total ?? 0;
  const availableCategories = publicMeta?.availableCategories ?? [];
  const hasPublicFeedback = publicTotal > 0;

  useEffect(() => {
    if (publicQ.isLoading || publicQ.isFetching) return;
    if (!hasPublicFeedback && tab === "public") {
      setTab("mine");
    }
    if (
      categoryFilter !== "all" &&
      !availableCategories.includes(categoryFilter as FeedbackCategoryId)
    ) {
      setCategoryFilter("all");
    }
  }, [
    availableCategories,
    categoryFilter,
    hasPublicFeedback,
    publicQ.isFetching,
    publicQ.isLoading,
    tab,
  ]);

  const categoryFilterOptions = useMemo(() => {
    if (availableCategories.length === 0) return [];
    const ordered = CATEGORY_FILTER_ORDER.filter((cat) =>
      availableCategories.includes(cat)
    );
    return [
      { id: "all", label: "All" },
      ...ordered.map((id) => ({
        id,
        label: CATEGORY_FILTER_LABELS[id] || id,
      })),
    ];
  }, [availableCategories]);

  const myQ = useInfiniteQuery({
    queryKey: ["my-feedbacks"],
    initialPageParam: 1,
    queryFn: ({ pageParam }) =>
      feedbackService.getMy({ page: pageParam, limit: 20 }),
    getNextPageParam: (lastPage) => {
      const p = lastPage.meta?.page ?? 1;
      const totalPage = lastPage.meta?.totalPage ?? 1;
      return p < totalPage ? p + 1 : undefined;
    },
    enabled: tab === "mine" || (!publicQ.isLoading && !hasPublicFeedback),
  });

  const voteMutation = useMutation({
    mutationFn: (feedbackId: string) => feedbackService.toggleVote(feedbackId),
    onMutate: async (feedbackId: string) => {
      await queryClient.cancelQueries({ queryKey: ["public-feedbacks"] });
      const prevSnapshots = queryClient.getQueriesData<
        InfiniteData<ApiResponse<FeedbackItem[]> & { meta?: FeedbackPaginationMeta }>
      >({ queryKey: ["public-feedbacks"] });

      for (const [key, data] of prevSnapshots) {
        const target = data?.pages.flatMap((p) => p.data).find((i) => i._id === feedbackId);
        if (target) {
          const nextVoted = !target.hasVoted;
          const nextCount = Math.max(0, target.voteCount + (nextVoted ? 1 : -1));
          queryClient.setQueryData(key, applyVotePatch(data, feedbackId, nextVoted, nextCount));
        }
      }
      return { prevSnapshots };
    },
    onSuccess: (res) => {
      const d = res.data;
      if (d?.feedbackId) {
        queryClient.setQueriesData<
          InfiniteData<ApiResponse<FeedbackItem[]> & { meta?: FeedbackPaginationMeta }>
        >({ queryKey: ["public-feedbacks"] }, (old) =>
          applyVotePatch(old, d.feedbackId, d.hasVoted, d.voteCount)
        );
      }
      void queryClient.invalidateQueries({ queryKey: ["public-feedbacks"] });
      void queryClient.invalidateQueries({ queryKey: ["my-feedbacks"] });
    },
    onError: (_err, _id, ctx) => {
      hapticError();
      if (ctx?.prevSnapshots) {
        for (const [key, snapshot] of ctx.prevSnapshots) {
          queryClient.setQueryData(key, snapshot);
        }
      }
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => feedbackService.deleteFeedback(id),
    onSuccess: () => {
      hapticSuccess();
      void queryClient.invalidateQueries({ queryKey: ["public-feedbacks"] });
      void queryClient.invalidateQueries({ queryKey: ["my-feedbacks"] });
    },
    onError: () => hapticError(),
  });

  const activeQ = tab === "public" ? publicQ : myQ;
  const items = activeQ.data?.pages.flatMap((p) => p.data ?? []) ?? [];

  const handleDelete = (id: string) => {
    Alert.alert("Delete Feedback", "Remove this feedback permanently?", [
      { text: "Cancel", style: "cancel" },
      {
        text: "Delete",
        style: "destructive",
        onPress: () => deleteMutation.mutate(id),
      },
    ]);
  };

  return (
    <SafeAreaView style={styles.safeArea} edges={["top"]}>
      <View style={styles.header}>
        <TouchableOpacity
          onPress={() => {
            hapticLight();
            router.back();
          }}
          style={styles.backBtn}
          accessibilityLabel="Go back"
        >
          <ArrowLeft size={20} color={COLORS.textPrimary} strokeWidth={2} />
        </TouchableOpacity>
        <Text style={styles.headerTitle}>Feedback</Text>
        <TouchableOpacity
          activeOpacity={0.85}
          onPress={() => {
            hapticLight();
            setWizardOpen(true);
          }}
          style={styles.newBtn}
        >
          <Plus size={15} color={COLORS.white} strokeWidth={2.5} />
          <Text style={styles.newBtnText}>New</Text>
        </TouchableOpacity>
      </View>

      <View style={styles.topControls}>
        {hasPublicFeedback ? (
          <View style={styles.modeSwitchRow}>
            <TouchableOpacity
              onPress={() => {
                hapticSelection();
                setTab("public");
              }}
              style={[styles.modeBtn, tab === "public" && styles.modeBtnActive]}
            >
              <Globe
                size={14}
                color={tab === "public" ? COLORS.brandPrimary : COLORS.textSecondary}
              />
              <Text
                style={[
                  styles.modeBtnText,
                  tab === "public" && styles.modeBtnTextActive,
                ]}
              >
                Public Board
              </Text>
            </TouchableOpacity>

            <TouchableOpacity
              onPress={() => {
                hapticSelection();
                setTab("mine");
              }}
              style={[styles.modeBtn, tab === "mine" && styles.modeBtnActive]}
            >
              <Lock
                size={14}
                color={tab === "mine" ? COLORS.brandPrimary : COLORS.textSecondary}
              />
              <Text
                style={[
                  styles.modeBtnText,
                  tab === "mine" && styles.modeBtnTextActive,
                ]}
              >
                My Feedback
              </Text>
            </TouchableOpacity>
          </View>
        ) : !publicQ.isLoading ? (
          <View style={styles.modeSwitchRow}>
            <View style={[styles.modeBtn, styles.modeBtnActive]}>
              <Lock size={14} color={COLORS.brandPrimary} />
              <Text style={[styles.modeBtnText, styles.modeBtnTextActive]}>
                My Feedback
              </Text>
            </View>
          </View>
        ) : null}

        {hasPublicFeedback && tab === "public" && categoryFilterOptions.length > 0 ? (
          <View style={styles.filterToolbar}>
            <ScrollView
              horizontal
              showsHorizontalScrollIndicator={false}
              contentContainerStyle={styles.filterRow}
            >
              {categoryFilterOptions.map((cat) => {
                const active = categoryFilter === cat.id;
                return (
                  <TouchableOpacity
                    key={cat.id}
                    onPress={() => {
                      hapticSelection();
                      setCategoryFilter(cat.id);
                    }}
                    style={[styles.filterChip, active && styles.filterChipActive]}
                  >
                    <Text
                      style={[
                        styles.filterText,
                        active && styles.filterTextActive,
                      ]}
                    >
                      {cat.label}
                    </Text>
                  </TouchableOpacity>
                );
              })}
            </ScrollView>

            <TouchableOpacity
              onPress={() => {
                hapticSelection();
                setSortMode((prev) => (prev === "top" ? "newest" : "top"));
              }}
              style={styles.sortPill}
            >
              <Text style={styles.sortText}>
                {sortMode === "top" ? "Most Voted" : "Newest"}
              </Text>
            </TouchableOpacity>
          </View>
        ) : null}
      </View>

      {activeQ.isLoading ? (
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
              refreshing={activeQ.isRefetching && !activeQ.isFetchingNextPage}
              onRefresh={() => {
                void publicQ.refetch();
                if (tab === "mine") {
                  void myQ.refetch();
                }
              }}
              tintColor={COLORS.brandPrimary}
            />
          }
          onEndReached={() => {
            if (activeQ.hasNextPage && !activeQ.isFetchingNextPage) {
              void activeQ.fetchNextPage();
            }
          }}
          onEndReachedThreshold={0.4}
          ListEmptyComponent={
            <View style={styles.emptyBox}>
              <MessageSquarePlus
                size={28}
                color={COLORS.textSecondary}
                strokeWidth={1.75}
              />
              <Text style={styles.emptyTitle}>
                {tab === "public" ? "No public feedback yet" : "No feedback submitted"}
              </Text>
              <Text style={styles.emptySub}>
                {tab === "public"
                  ? "Be the first to share an idea or report an issue for the community to vote on."
                  : "Tap + New to send public or private feedback."}
              </Text>
            </View>
          }
          ListFooterComponent={
            activeQ.isFetchingNextPage ? (
              <View style={styles.footerLoader}>
                <ActivityIndicator size="small" color={COLORS.brandPrimary} />
              </View>
            ) : undefined
          }
          renderItem={({ item }) => {
            const catLabel = CATEGORY_LABELS[item.category] || "Feedback";
            const statusLabel = String(item.status || "PENDING").replace(/_/g, " ");
            return (
              <View style={styles.card}>
                <View style={styles.cardTop}>
                  <View style={styles.badgeRow}>
                    <View style={styles.catBadge}>
                      <Text style={styles.catBadgeText}>{catLabel}</Text>
                    </View>
                    <View
                      style={[
                        styles.statusBadge,
                        item.status === "RESOLVED" && styles.statusResolved,
                      ]}
                    >
                      <Text
                        style={[
                          styles.statusText,
                          item.status === "RESOLVED" && styles.statusResolvedText,
                        ]}
                      >
                        {statusLabel}
                      </Text>
                    </View>
                    {item.visibility === "private" ? (
                      <View style={styles.privateBadge}>
                        <Lock size={10} color={COLORS.textSecondary} />
                        <Text style={styles.privateText}>Private</Text>
                      </View>
                    ) : null}
                  </View>

                  {item.isMine ? (
                    <TouchableOpacity
                      onPress={() => handleDelete(item._id)}
                      hitSlop={10}
                      accessibilityLabel="Delete feedback"
                    >
                      <Trash2 size={15} color={COLORS.textSecondary} />
                    </TouchableOpacity>
                  ) : null}
                </View>

                <View style={styles.contentRow}>
                  {item.visibility === "public" ? (
                    <TouchableOpacity
                      activeOpacity={0.8}
                      onPress={() => {
                        hapticSelection();
                        voteMutation.mutate(item._id);
                      }}
                      style={[styles.voteBtn, item.hasVoted && styles.voteBtnActive]}
                      accessibilityLabel="Upvote feedback"
                    >
                      <ChevronUp
                        size={18}
                        color={
                          item.hasVoted ? COLORS.brandPrimary : COLORS.textSecondary
                        }
                        strokeWidth={2.5}
                      />
                      <Text
                        style={[
                          styles.voteCountText,
                          item.hasVoted && styles.voteCountActive,
                        ]}
                      >
                        {item.voteCount}
                      </Text>
                    </TouchableOpacity>
                  ) : null}

                  <View style={styles.mainBody}>
                    <Text style={styles.cardSubject}>
                      {item.subject || item.feedback.slice(0, 80)}
                    </Text>
                    <Text style={styles.cardFeedback}>{item.feedback}</Text>

                    {item.followUpAnswers && item.followUpAnswers.length > 0 ? (
                      <View style={styles.qaTagsRow}>
                        {item.followUpAnswers.map((qa, idx) => (
                          <View key={`${idx}-${qa.answer}`} style={styles.qaChip}>
                            <Text style={styles.qaChipText}>{qa.answer}</Text>
                          </View>
                        ))}
                      </View>
                    ) : null}

                    {item.imageUrl ? (
                      <TouchableOpacity
                        activeOpacity={0.85}
                        onPress={() => {
                          hapticLight();
                          setZoomUri(item.imageUrl ?? null);
                        }}
                        style={styles.thumbWrap}
                      >
                        <Image
                          source={{ uri: item.imageUrl }}
                          style={styles.thumbImg}
                        />
                      </TouchableOpacity>
                    ) : null}

                    {item.reply ? (
                      <View style={styles.replyBox}>
                        <Text style={styles.replyLabel}>Admin Reply</Text>
                        <Text style={styles.replyText}>{item.reply}</Text>
                      </View>
                    ) : null}

                    <Text style={styles.metaText}>
                      {item.authorName || item.name || "Player"} •{" "}
                      {formatRelativeTime(item.createdAt)}
                    </Text>
                  </View>
                </View>
              </View>
            );
          }}
        />
      )}

      <FeedbackWizardModal
        visible={wizardOpen}
        categories={flowQ.data?.categories ?? FALLBACK_FEEDBACK_CATEGORIES}
        onClose={() => setWizardOpen(false)}
        onSubmitted={(vis) => setTab(vis === "private" ? "mine" : "public")}
      />

      <FullScreenImageModal
        imageUri={zoomUri}
        onClose={() => setZoomUri(null)}
      />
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
    backgroundColor: COLORS.bgPrimary,
    borderBottomWidth: 1,
    borderBottomColor: BORDER_COLOR,
  },
  backBtn: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  headerTitle: {
    fontSize: 17,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  newBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: COLORS.brandPrimary,
    paddingHorizontal: 12,
    paddingVertical: 7,
    borderRadius: RADII.pill,
  },
  newBtnText: {
    fontSize: 12.5,
    fontWeight: "700",
    color: COLORS.white,
  },
  topControls: {
    backgroundColor: COLORS.bgPrimary,
    borderBottomWidth: 1,
    borderBottomColor: BORDER_COLOR,
  },
  modeSwitchRow: {
    flexDirection: "row",
    paddingHorizontal: SPACING.md,
    paddingTop: SPACING.sm,
    paddingBottom: 6,
    gap: 8,
  },
  modeBtn: {
    flex: 1,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    paddingVertical: 8,
    borderRadius: RADII.sm,
    backgroundColor: COLORS.bgSurface,
  },
  modeBtnActive: {
    backgroundColor: COLORS.brandTint,
  },
  modeBtnText: {
    fontSize: 13,
    fontWeight: "700",
    color: COLORS.textSecondary,
  },
  modeBtnTextActive: {
    color: COLORS.brandPrimary,
  },
  filterToolbar: {
    flexDirection: "row",
    alignItems: "center",
    paddingRight: SPACING.md,
    paddingBottom: SPACING.sm,
  },
  filterRow: {
    flexDirection: "row",
    alignItems: "center",
    paddingLeft: SPACING.md,
    paddingRight: 8,
    gap: 6,
  },
  filterChip: {
    paddingHorizontal: 11,
    paddingVertical: 5,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
  },
  filterChipActive: {
    backgroundColor: COLORS.brandPrimary,
  },
  filterText: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  filterTextActive: {
    color: COLORS.white,
  },
  sortPill: {
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
  },
  sortText: {
    fontSize: 11.5,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  centerBox: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  listContent: {
    padding: SPACING.md,
    gap: 10,
    flexGrow: 1,
  },
  card: {
    backgroundColor: COLORS.bgPrimary,
    borderRadius: RADII.sm,
    padding: SPACING.md,
    borderWidth: 1,
    borderColor: BORDER_COLOR,
    gap: 10,
  },
  cardTop: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  badgeRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    flexWrap: "wrap",
  },
  catBadge: {
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: RADII.pill,
  },
  catBadgeText: {
    fontSize: 11,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  statusBadge: {
    backgroundColor: COLORS.bgSurface,
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: RADII.pill,
  },
  statusResolved: {
    backgroundColor: "#DCFCE7",
  },
  statusText: {
    fontSize: 10.5,
    fontWeight: "700",
    color: COLORS.textSecondary,
  },
  statusResolvedText: {
    color: "#15803D",
  },
  privateBadge: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: COLORS.bgSurface,
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: RADII.pill,
  },
  privateText: {
    fontSize: 10.5,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  contentRow: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 12,
  },
  voteBtn: {
    width: 46,
    paddingVertical: 8,
    borderRadius: RADII.sm,
    backgroundColor: COLORS.bgSurface,
    borderWidth: 1,
    borderColor: BORDER_COLOR,
    alignItems: "center",
    justifyContent: "center",
    gap: 1,
  },
  voteBtnActive: {
    backgroundColor: COLORS.brandTint,
    borderColor: COLORS.brandPrimary,
  },
  voteCountText: {
    fontSize: 13,
    fontWeight: "700",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  voteCountActive: {
    color: COLORS.brandPrimary,
  },
  mainBody: {
    flex: 1,
    gap: 5,
  },
  cardSubject: {
    fontSize: 14.5,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  cardFeedback: {
    fontSize: 13,
    lineHeight: 18,
    color: COLORS.textSecondary,
  },
  qaTagsRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
    marginTop: 2,
  },
  qaChip: {
    backgroundColor: COLORS.bgSurface,
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: RADII.pill,
  },
  qaChipText: {
    fontSize: 11,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  thumbWrap: {
    marginTop: 4,
    width: "100%",
    height: 140,
    borderRadius: RADII.sm,
    overflow: "hidden",
    backgroundColor: COLORS.bgSurface,
  },
  thumbImg: {
    width: "100%",
    height: "100%",
    resizeMode: "cover",
  },
  replyBox: {
    marginTop: 4,
    padding: 10,
    borderRadius: RADII.sm,
    backgroundColor: COLORS.bgSurface,
    borderLeftWidth: 3,
    borderLeftColor: COLORS.brandPrimary,
    gap: 2,
  },
  replyLabel: {
    fontSize: 11,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  replyText: {
    fontSize: 12.5,
    lineHeight: 17,
    color: COLORS.textPrimary,
  },
  metaText: {
    fontSize: 11,
    color: COLORS.textMutedSpec,
    marginTop: 2,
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
