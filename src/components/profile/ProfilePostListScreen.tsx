import { useState } from "react";
import {
  ActivityIndicator,
  Alert,
  FlatList,
  RefreshControl,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useRouter } from "expo-router";
import { SafeAreaView, useSafeAreaInsets } from "react-native-safe-area-context";
import {
  ArrowLeft,
  Heart,
  MessageSquare,
  Newspaper,
  RefreshCw,
} from "lucide-react-native";
import { CommentsModal } from "@/components/post/CommentsModal";
import { PlayerPreviewModal } from "@/components/post/PlayerPreviewModal";
import { PostCard } from "@/components/post/PostCard";
import { PostComposerModal } from "@/components/post/PostComposerModal";
import { ReportPostModal } from "@/components/post/ReportPostModal";
import { FullScreenImageModal } from "@/components/profile/FullScreenImageModal";
import { chatService } from "@/services/chatService";
import { postService } from "@/services/postService";
import { userService } from "@/services/userService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import {
  adjustPostCommentCount,
  applyConfirmedPostLike,
  applyOptimisticPostLike,
  rollbackOptimisticPostLike,
} from "@/utils/postLikeOptimistic";
import {
  CreatePostPayload,
  CursorMeta,
  PostAuthor,
  PostItem,
  ReportPostPayload,
} from "@/types";
import { formatRelativeTime } from "@/utils/dateTime";
import {
  hapticError,
  hapticHeavy,
  hapticLight,
  hapticMedium,
  hapticSuccess,
  hapticWarning,
} from "@/utils/haptics";

export type ProfilePostListMode = "posts" | "liked" | "commented";

interface ProfilePostListScreenProps {
  mode: ProfilePostListMode;
  title: string;
  emptyTitle: string;
  emptySubtitle: string;
}

const MODE_FETCHER = {
  posts: postService.getMyPosts,
  liked: postService.getLikedPosts,
  commented: postService.getCommentedPosts,
} as const;

const MODE_ICON = {
  posts: Newspaper,
  liked: Heart,
  commented: MessageSquare,
} as const;

export function ProfilePostListScreen({
  mode,
  title,
  emptyTitle,
  emptySubtitle,
}: ProfilePostListScreenProps) {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const queryClient = useQueryClient();

  const [editingPost, setEditingPost] = useState<PostItem | null>(null);
  const [composerOpen, setComposerOpen] = useState(false);
  const [fullScreenImage, setFullScreenImage] = useState<string | null>(null);
  const [reportingPost, setReportingPost] = useState<PostItem | null>(null);
  const [reportError, setReportError] = useState<string | null>(null);
  const [previewAuthor, setPreviewAuthor] = useState<PostAuthor | null>(null);
  const [commentsPostId, setCommentsPostId] = useState<string | null>(null);

  const profileQuery = useQuery({
    queryKey: ["user-profile"],
    queryFn: async () => (await userService.getProfile()).data,
  });

  const listQuery = useInfiniteQuery({
    queryKey: ["profile-post-list", mode],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      MODE_FETCHER[mode]({ cursor: pageParam, limit: 10 }),
    getNextPageParam: (lastPage) =>
      lastPage.meta.hasMore ? (lastPage.meta.nextCursor ?? undefined) : undefined,
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: CreatePostPayload }) =>
      postService.updatePost(id, payload),
    onSuccess: () => {
      hapticSuccess();
      setComposerOpen(false);
      setEditingPost(null);
      void queryClient.invalidateQueries({ queryKey: ["profile-post-list"] });
      void queryClient.invalidateQueries({ queryKey: ["posts-feed"] });
    },
    onError: () => {
      hapticError();
    },
  });

  const deleteMutation = useMutation({
    mutationFn: postService.deletePost,
    onSuccess: () => {
      hapticHeavy();
      void queryClient.invalidateQueries({ queryKey: ["profile-post-list"] });
      void queryClient.invalidateQueries({ queryKey: ["posts-feed"] });
      void queryClient.invalidateQueries({
        queryKey: ["user-activity-summary"],
      });
    },
    onError: () => {
      hapticError();
    },
  });

  const reportMutation = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: ReportPostPayload }) =>
      postService.reportPost(id, payload),
    onSuccess: () => {
      hapticSuccess();
      setReportingPost(null);
      setReportError(null);
      Alert.alert("Reported", "Thank you. Moderators will review this post.");
    },
    onError: (err: { message?: string }) => {
      hapticError();
      setReportError(err.message || "Could not submit report.");
    },
  });

  const likeMutation = useMutation({
    mutationFn: postService.toggleLike,
    onMutate: (postId) => applyOptimisticPostLike(queryClient, postId),
    onError: (_err, _postId, context) => {
      hapticError();
      rollbackOptimisticPostLike(queryClient, context);
    },
    onSuccess: (res, postId) => {
      applyConfirmedPostLike(
        queryClient,
        postId,
        res.data.liked,
        res.data.likeCount
      );
      void queryClient.invalidateQueries({
        queryKey: ["user-activity-summary"],
      });
    },
  });

  const handleCommentAdded = (postId: string) => {
    adjustPostCommentCount(queryClient, postId, 1);
    void queryClient.invalidateQueries({
      queryKey: ["user-activity-summary"],
    });
  };

  const handleCommentDeleted = (postId: string, deletedCount: number) => {
    adjustPostCommentCount(queryClient, postId, -deletedCount);
    void queryClient.invalidateQueries({
      queryKey: ["user-activity-summary"],
    });
  };

  const navigateToChat = async (author: PostAuthor) => {
    try {
      hapticMedium();
      const res = await chatService.startOrGetChat(author.authId);
      if (res.data?._id) {
        router.push({
          pathname: "/chat/[id]",
          params: { id: res.data._id },
        });
      }
    } catch (err: unknown) {
      hapticError();
      Alert.alert(
        "Cannot Message",
        err instanceof Error ? err.message : "Could not start conversation."
      );
    }
  };

  const handleDeletePost = (post: PostItem) => {
    hapticWarning();
    Alert.alert("Delete Post", "Are you sure you want to delete this post?", [
      { text: "Cancel", style: "cancel" },
      {
        text: "Delete",
        style: "destructive",
        onPress: () => {
          hapticMedium();
          deleteMutation.mutate(post._id);
        },
      },
    ]);
  };

  const myAuthId = profileQuery.data?.authId?._id || "";
  const posts = listQuery.data?.pages.flatMap((p) => p.data) ?? [];
  const EmptyIcon = MODE_ICON[mode];

  return (
    <SafeAreaView style={styles.safe} edges={["top"]}>
      <View style={styles.header}>
        <TouchableOpacity
          onPress={() => {
            hapticLight();
            router.back();
          }}
          hitSlop={10}
          style={styles.backBtn}
          accessibilityLabel="Go back"
        >
          <ArrowLeft size={18} color={COLORS.textPrimary} strokeWidth={2} />
        </TouchableOpacity>
        <Text style={styles.heading} numberOfLines={1}>
          {title}
        </Text>
      </View>

      {listQuery.isLoading ? (
        <View style={styles.skeletonWrap}>
          {[0, 1, 2].map((idx) => (
            <View key={idx} style={styles.skeletonCard}>
              <View style={styles.skeletonTop}>
                <View style={styles.skeletonAvatar} />
                <View style={styles.skeletonLines}>
                  <View style={styles.skeletonLineShort} />
                  <View style={styles.skeletonLineTiny} />
                </View>
              </View>
              <View style={styles.skeletonLineFull} />
              <View style={styles.skeletonLineMed} />
            </View>
          ))}
        </View>
      ) : listQuery.isError ? (
        <View style={styles.centerState}>
          <View style={styles.emptyIconCircle}>
            <RefreshCw size={22} color={COLORS.brandPrimary} strokeWidth={1.8} />
          </View>
          <Text style={styles.emptyTitle}>Could not load posts</Text>
          <Text style={styles.emptySubtitle}>
            Check your connection and try again.
          </Text>
          <TouchableOpacity
            onPress={() => {
              hapticLight();
              void listQuery.refetch();
            }}
            style={styles.retryBtn}
            activeOpacity={0.85}
          >
            <Text style={styles.retryBtnText}>Retry</Text>
          </TouchableOpacity>
        </View>
      ) : (
        <FlatList
          data={posts}
          keyExtractor={(item) => item._id}
          showsVerticalScrollIndicator={false}
          contentContainerStyle={[
            styles.listContent,
            { paddingBottom: 32 + insets.bottom },
          ]}
          refreshControl={
            <RefreshControl
              refreshing={listQuery.isRefetching && !listQuery.isFetchingNextPage}
              onRefresh={() => {
                hapticLight();
                void listQuery.refetch();
              }}
              tintColor={COLORS.brandPrimary}
            />
          }
          onEndReachedThreshold={0.4}
          onEndReached={() => {
            if (listQuery.hasNextPage && !listQuery.isFetchingNextPage) {
              void listQuery.fetchNextPage();
            }
          }}
          renderItem={({ item }) => {
            const isOwner = Boolean(myAuthId && item.authorId === myAuthId);
            return (
              <View style={styles.itemWrap}>
                <PostCard
                  post={item}
                  isOwner={isOwner}
                  onPressAuthor={(author) => {
                    hapticLight();
                    setPreviewAuthor(author);
                  }}
                  onPressMessage={navigateToChat}
                  onReport={(p) => {
                    hapticLight();
                    setReportError(null);
                    setReportingPost(p);
                  }}
                  onToggleLike={(p) => likeMutation.mutate(p._id)}
                  onPressComments={(p) => {
                    hapticLight();
                    setCommentsPostId(p._id);
                  }}
                  onPressPhoto={(uri) => {
                    hapticLight();
                    setFullScreenImage(uri);
                  }}
                  onEdit={(p) => {
                    hapticLight();
                    setEditingPost(p);
                    setComposerOpen(true);
                  }}
                  onDelete={handleDeletePost}
                />
                {mode === "commented" && item.myLastComment ? (
                  <TouchableOpacity
                    activeOpacity={0.8}
                    onPress={() => {
                      hapticLight();
                      setCommentsPostId(item._id);
                    }}
                    style={styles.myCommentBanner}
                  >
                    <View style={styles.myCommentHeader}>
                      <Text style={styles.myCommentLabel}>
                        Your comment
                        {item.myLastComment.count > 1
                          ? ` (${item.myLastComment.count})`
                          : ""}
                      </Text>
                      {item.myLastComment.createdAt ? (
                        <Text style={styles.myCommentTime}>
                          {formatRelativeTime(item.myLastComment.createdAt)}
                        </Text>
                      ) : null}
                    </View>
                    <Text style={styles.myCommentText} numberOfLines={2}>
                      {item.myLastComment.text}
                    </Text>
                  </TouchableOpacity>
                ) : null}
              </View>
            );
          }}
          ListEmptyComponent={
            <View style={styles.centerState}>
              <View style={styles.emptyIconCircle}>
                <EmptyIcon
                  size={22}
                  color={COLORS.textSecondary}
                  strokeWidth={1.75}
                />
              </View>
              <Text style={styles.emptyTitle}>{emptyTitle}</Text>
              <Text style={styles.emptySubtitle}>{emptySubtitle}</Text>
            </View>
          }
          ListFooterComponent={
            listQuery.isFetchingNextPage ? (
              <View style={styles.footerLoader}>
                <ActivityIndicator size="small" color={COLORS.brandPrimary} />
              </View>
            ) : undefined
          }
        />
      )}

      <PostComposerModal
        visible={composerOpen}
        initialPost={editingPost}
        submitting={updateMutation.isPending}
        onClose={() => {
          setComposerOpen(false);
          setEditingPost(null);
        }}
        onSubmit={async (payload) => {
          if (editingPost) {
            await updateMutation.mutateAsync({ id: editingPost._id, payload });
          }
        }}
      />

      <ReportPostModal
        visible={Boolean(reportingPost)}
        submitting={reportMutation.isPending}
        error={reportError}
        onClose={() => {
          setReportingPost(null);
          setReportError(null);
        }}
        onSubmit={async (payload) => {
          if (!reportingPost) return;
          await reportMutation.mutateAsync({ id: reportingPost._id, payload });
        }}
      />

      <PlayerPreviewModal
        author={previewAuthor}
        isMe={Boolean(
          previewAuthor && myAuthId && previewAuthor.authId === myAuthId
        )}
        onClose={() => setPreviewAuthor(null)}
        onMessage={navigateToChat}
        onViewOwnProfile={() => {
          hapticLight();
          router.replace("/(tabs)/profile");
        }}
      />

      <CommentsModal
        postId={commentsPostId}
        postAuthorId={
          posts.find((p) => p._id === commentsPostId)?.authorId ?? ""
        }
        myAuthId={myAuthId}
        onClose={() => setCommentsPostId(null)}
        onCommentAdded={handleCommentAdded}
        onCommentDeleted={handleCommentDeleted}
      />

      <FullScreenImageModal
        imageUri={fullScreenImage}
        onClose={() => setFullScreenImage(null)}
      />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: {
    flex: 1,
    backgroundColor: COLORS.bgPrimary,
  },
  header: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.md,
    paddingHorizontal: SPACING.lg,
    paddingVertical: SPACING.md,
  },
  backBtn: {
    width: 44,
    height: 44,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  heading: {
    fontSize: 20,
    fontWeight: "600",
    color: COLORS.textPrimary,
    letterSpacing: -0.3,
    flex: 1,
  },
  listContent: {
    paddingHorizontal: SPACING.lg,
    paddingTop: SPACING.xs,
    flexGrow: 1,
  },
  itemWrap: {
    marginBottom: SPACING.xs,
  },
  myCommentBanner: {
    marginTop: -SPACING.sm,
    marginBottom: SPACING.md,
    backgroundColor: COLORS.brandTint,
    borderRadius: RADII.sm,
    paddingHorizontal: SPACING.md,
    paddingVertical: SPACING.sm,
  },
  myCommentHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: 2,
  },
  myCommentLabel: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.brandPrimary,
  },
  myCommentTime: {
    fontSize: 11,
    color: COLORS.textSecondary,
  },
  myCommentText: {
    fontSize: 13,
    lineHeight: 18,
    color: COLORS.textPrimary,
  },
  skeletonWrap: {
    paddingHorizontal: SPACING.lg,
    paddingTop: SPACING.xs,
    gap: SPACING.md,
  },
  skeletonCard: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: SPACING.base,
    gap: SPACING.sm,
  },
  skeletonTop: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.sm,
  },
  skeletonAvatar: {
    width: 40,
    height: 40,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
  },
  skeletonLines: {
    flex: 1,
    gap: 6,
  },
  skeletonLineShort: {
    width: "45%",
    height: 12,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
  },
  skeletonLineTiny: {
    width: "28%",
    height: 10,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
  },
  skeletonLineFull: {
    width: "100%",
    height: 12,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
  },
  skeletonLineMed: {
    width: "72%",
    height: 12,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
  },
  centerState: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: SPACING.xxl,
    paddingVertical: SPACING.xxl * 2,
  },
  emptyIconCircle: {
    width: 56,
    height: 56,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: SPACING.base,
  },
  emptyTitle: {
    fontSize: 16,
    fontWeight: "600",
    color: COLORS.textPrimary,
    marginBottom: SPACING.xs,
    textAlign: "center",
  },
  emptySubtitle: {
    fontSize: 13,
    lineHeight: 19,
    color: COLORS.textSecondary,
    textAlign: "center",
  },
  retryBtn: {
    marginTop: SPACING.base,
    backgroundColor: COLORS.brandPrimary,
    paddingHorizontal: SPACING.xl,
    paddingVertical: 11,
    borderRadius: RADII.pill,
    minHeight: 44,
    justifyContent: "center",
  },
  retryBtnText: {
    fontSize: 14,
    fontWeight: "600",
    color: COLORS.white,
  },
  footerLoader: {
    paddingVertical: SPACING.base,
    alignItems: "center",
  },
});
