import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  FlatList,
  RefreshControl,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useFocusEffect, useRouter, useScrollToTop } from "expo-router";
import { SafeAreaView } from "react-native-safe-area-context";
import {
  Bell,
  MessageCircle,
  Plus,
  Search,
  X,
} from "lucide-react-native";
import { CommentsModal } from "@/components/post/CommentsModal";
import { PlayerPreviewModal } from "@/components/post/PlayerPreviewModal";
import { PostCard } from "@/components/post/PostCard";
import { PostComposerModal } from "@/components/post/PostComposerModal";
import { ReportPostModal } from "@/components/post/ReportPostModal";
import { FullScreenImageModal } from "@/components/profile/FullScreenImageModal";
import { LiveRoomBanner } from "@/components/room/LiveRoomBanner";
import { RoomsModal } from "@/components/room/RoomsModal";
import { announcementService } from "@/services/announcementService";
import { chatService } from "@/services/chatService";
import { notificationService } from "@/services/notificationService";
import { postService } from "@/services/postService";
import { roomService } from "@/services/roomService";
import { userService } from "@/services/userService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import {
  CreatePostPayload,
  CreateRoomPayload,
  MatchRoomItem,
  PostAuthor,
  PostItem,
  ReportPostPayload,
} from "@/types";
import { copyTextSafely } from "@/utils/clipboard";
import { parseUtcDate } from "@/utils/dateTime";
import {
  hapticError,
  hapticHeavy,
  hapticLight,
  hapticMedium,
  hapticSelection,
  hapticSuccess,
  hapticWarning,
} from "@/utils/haptics";
import {
  adjustPostCommentCount,
  applyConfirmedPostLike,
  applyOptimisticPostLike,
  rollbackOptimisticPostLike,
} from "@/utils/postLikeOptimistic";

export default function HomeScreen() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const flatListRef = useRef<FlatList<PostItem>>(null);
  useScrollToTop(flatListRef);

  const [searchOpen, setSearchOpen] = useState(false);
  const [searchText, setSearchText] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [activeTag, setActiveTag] = useState<string | null>(null);

  const [composerOpen, setComposerOpen] = useState(false);
  const [autoPickPhoto, setAutoPickPhoto] = useState(false);
  const [editingPost, setEditingPost] = useState<PostItem | null>(null);
  const [fullScreenImage, setFullScreenImage] = useState<string | null>(null);
  const [reportingPost, setReportingPost] = useState<PostItem | null>(null);
  const [reportError, setReportError] = useState<string | null>(null);
  const [previewAuthor, setPreviewAuthor] = useState<PostAuthor | null>(null);
  const [commentsPostId, setCommentsPostId] = useState<string | null>(null);
  const [roomsModalMode, setRoomsModalMode] = useState<"list" | "create" | null>(
    null
  );
  const [justCopiedId, setJustCopiedId] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(searchText.trim());
    }, 320);
    return () => clearTimeout(timer);
  }, [searchText]);

  const profileQuery = useQuery({
    queryKey: ["user-profile"],
    queryFn: async () => {
      const res = await userService.getProfile();
      return res.data;
    },
  });

  const unreadChatsQuery = useQuery({
    queryKey: ["chat-unread-count"],
    queryFn: async () => (await chatService.getUnreadCount()).data,
    staleTime: 0,
  });

  const announcementSummaryQuery = useQuery({
    queryKey: ["announcement-summary"],
    queryFn: async () => (await announcementService.getSummary()).data,
    staleTime: 15_000,
  });

  const unreadNotificationsQuery = useQuery({
    queryKey: ["my-notifications-unread"],
    queryFn: async () => (await notificationService.getUnreadCount()).data,
    staleTime: 15_000,
  });

  const activeRoomsQuery = useQuery({
    queryKey: ["active-rooms"],
    queryFn: async () => (await roomService.getActiveRooms()).data,
    staleTime: 15_000,
  });

  useFocusEffect(
    useCallback(() => {
      void queryClient.invalidateQueries({ queryKey: ["chat-unread-count"] });
      void queryClient.invalidateQueries({ queryKey: ["active-rooms"] });
      void queryClient.invalidateQueries({ queryKey: ["announcement-summary"] });
      void queryClient.invalidateQueries({ queryKey: ["my-notifications-unread"] });
    }, [queryClient])
  );

  const feedQuery = useInfiniteQuery({
    queryKey: ["posts-feed", debouncedSearch, activeTag],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      postService.getFeed({
        cursor: pageParam,
        limit: 10,
        search: debouncedSearch || undefined,
        tag: activeTag || undefined,
      }),
    getNextPageParam: (lastPage) =>
      lastPage.meta.hasMore ? lastPage.meta.nextCursor ?? undefined : undefined,
  });

  const createMutation = useMutation({
    mutationFn: postService.createPost,
    onSuccess: (res) => {
      hapticSuccess();
      setComposerOpen(false);
      setAutoPickPhoto(false);
      queryClient.invalidateQueries({ queryKey: ["posts-feed"] });
      void queryClient.invalidateQueries({
        queryKey: ["user-activity-summary"],
      });
      void queryClient.invalidateQueries({
        queryKey: ["profile-post-list"],
      });
      const earned = res?.data?.promoSparksEarned ?? 0;
      if (earned > 0) {
        void queryClient.invalidateQueries({ queryKey: ["my-wallet"] });
        Alert.alert(
          "Sparks Earned",
          `+${earned} Sparks credited to your wallet.`
        );
      }
    },
    onError: () => {
      hapticError();
    },
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: CreatePostPayload }) =>
      postService.updatePost(id, payload),
    onSuccess: () => {
      hapticSuccess();
      setComposerOpen(false);
      setEditingPost(null);
      queryClient.invalidateQueries({ queryKey: ["posts-feed"] });
    },
    onError: () => {
      hapticError();
    },
  });

  const deleteMutation = useMutation({
    mutationFn: postService.deletePost,
    onSuccess: () => {
      hapticHeavy();
      queryClient.invalidateQueries({ queryKey: ["posts-feed"] });
      void queryClient.invalidateQueries({
        queryKey: ["user-activity-summary"],
      });
      void queryClient.invalidateQueries({
        queryKey: ["profile-post-list"],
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

  const profile = profileQuery.data;
  const myAuthId = profile?.authId?._id || "";
  const unreadChatCount = unreadChatsQuery.data?.unreadCount ?? 0;
  const unreadAnnouncementCount =
    (announcementSummaryQuery.data?.unreadCount ?? 0) +
    (announcementSummaryQuery.data?.pendingAckCount ?? 0);
  const unreadNotificationCount =
    unreadNotificationsQuery.data?.unreadCount ?? 0;
  const totalNotificationCount =
    unreadNotificationsQuery.data?.totalCount ?? 0;
  const totalBellUnreadCount = unreadAnnouncementCount + unreadNotificationCount;
  const hasAnyNotification =
    totalNotificationCount > 0 || unreadAnnouncementCount > 0;
  const firstName =
    (profile?.name || "Player").trim().split(/\s+/)[0] || "Player";
  const posts = feedQuery.data?.pages.flatMap((p) => p.data) ?? [];

  const rawActiveRooms = activeRoomsQuery.data ?? [];
  useEffect(() => {
    if (rawActiveRooms.length === 0) return;
    setNowMs(Date.now());
    const interval = setInterval(() => {
      setNowMs(Date.now());
    }, 1000);
    return () => clearInterval(interval);
  }, [rawActiveRooms.length]);

  const activeRooms = useMemo(
    () =>
      rawActiveRooms.filter((r) => {
        const exp = parseUtcDate(r.expiresAt);
        return exp !== null && exp.getTime() > nowMs;
      }),
    [rawActiveRooms, nowMs]
  );

  const createRoomMutation = useMutation({
    mutationFn: (payload: CreateRoomPayload) => roomService.createRoom(payload),
    onSuccess: (res) => {
      hapticSuccess();
      const created = res.data;
      setNowMs(Date.now());
      queryClient.setQueryData<MatchRoomItem[]>(["active-rooms"], (prev) => {
        const list = Array.isArray(prev) ? prev : [];
        const filtered = list.filter(
          (r) => r._id !== created._id && r.authorId !== myAuthId
        );
        return [created, ...filtered];
      });
    },
  });

  const copyRoomMutation = useMutation({
    mutationFn: roomService.copyRoom,
    onSuccess: (res) => {
      const updatedId = res.data?._id;
      const nextCount = res.data?.copyCount;
      if (!updatedId) return;
      queryClient.setQueryData<MatchRoomItem[]>(["active-rooms"], (prev) => {
        if (!Array.isArray(prev)) return prev;
        return prev.map((r) =>
          r._id === updatedId
            ? {
                ...r,
                copyCount:
                  typeof nextCount === "number" ? nextCount : r.copyCount,
                isCopiedByMe: true,
              }
            : { ...r, isCopiedByMe: false }
        );
      });
    },
  });

  const deleteRoomMutation = useMutation({
    mutationFn: roomService.deleteRoom,
    onSuccess: (_res, deletedId) => {
      hapticHeavy();
      queryClient.setQueryData<MatchRoomItem[]>(["active-rooms"], (prev) => {
        if (!Array.isArray(prev)) return prev;
        return prev.filter((r) => r._id !== deletedId);
      });
    },
    onError: () => {
      hapticError();
    },
  });

  const handleCopyRoom = async (room: MatchRoomItem) => {
    try {
      const copiedToClipboard = await copyTextSafely(room.roomId);
      if (copiedToClipboard) {
        hapticSuccess();
      } else {
        hapticWarning();
      }
      setJustCopiedId(room._id);
      setTimeout(() => {
        setJustCopiedId((prev) => (prev === room._id ? null : prev));
      }, 2000);
      await copyRoomMutation.mutateAsync(room._id);
      if (!copiedToClipboard) {
        Alert.alert(
          "Rebuild Required for Auto-Copy",
          `Room ID: ${room.roomId}\n\nYour current dev client build does not include ExpoClipboard yet. Rebuild the dev client, or long-press the Room ID to copy manually.`
        );
      }
    } catch (err: unknown) {
      hapticError();
      Alert.alert(
        "Copy Failed",
        err instanceof Error ? err.message : "Could not copy Room ID."
      );
    }
  };

  const handleDeleteRoom = (room: MatchRoomItem) => {
    hapticWarning();
    Alert.alert(
      "Delete Room",
      `Remove room ${room.roomId} for all players?`,
      [
        { text: "Cancel", style: "cancel" },
        {
          text: "Delete",
          style: "destructive",
          onPress: () => {
            hapticMedium();
            deleteRoomMutation.mutate(room._id);
          },
        },
      ]
    );
  };

  const openCreateComposer = (withPhoto = false) => {
    hapticMedium();
    setEditingPost(null);
    setAutoPickPhoto(withPhoto);
    setComposerOpen(true);
  };

  const handleSubmitPost = async (payload: CreatePostPayload) => {
    if (editingPost) {
      await updateMutation.mutateAsync({ id: editingPost._id, payload });
    } else {
      await createMutation.mutateAsync(payload);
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

  const listHeader = (
    <View>
      <LiveRoomBanner
        latestRoom={activeRooms[0] ?? null}
        totalActiveCount={activeRooms.length}
        myAuthId={myAuthId}
        nowMs={nowMs}
        justCopiedId={justCopiedId}
        onPressCard={() => {
          hapticLight();
          setRoomsModalMode("list");
        }}
        onPressCreate={() => {
          hapticMedium();
          setRoomsModalMode("create");
        }}
        onCopyRoom={(room) => {
          void handleCopyRoom(room);
        }}
        onDeleteRoom={handleDeleteRoom}
      />

      {activeTag ? (
        <View style={styles.activeFilterRow}>
          <TouchableOpacity
            onPress={() => {
              hapticSelection();
              setActiveTag(null);
            }}
            style={styles.activeTagPill}
          >
            <Text style={styles.activeTagText}>#{activeTag}</Text>
            <X size={13} color={COLORS.brandPrimary} strokeWidth={2.2} />
          </TouchableOpacity>
        </View>
      ) : null}
    </View>
  );

  return (
    <SafeAreaView style={styles.safeArea} edges={["top"]}>
      {/* Top Navigation Header (First Name + Create + Search + Chat) */}
      <View style={styles.topBar}>
        <TouchableOpacity
          activeOpacity={0.85}
          onPress={() => {
            hapticLight();
            router.push("/(tabs)/profile");
          }}
          hitSlop={8}
          style={styles.brandUserWrap}
        >
          <Text style={styles.brandText} numberOfLines={1}>
            {firstName}
          </Text>
        </TouchableOpacity>
        <View style={styles.topActions}>
          <TouchableOpacity
            activeOpacity={0.8}
            onPress={() => openCreateComposer(false)}
            style={styles.topCircleBtn}
            accessibilityLabel="Create post"
          >
            <Plus size={20} color={COLORS.textPrimary} strokeWidth={2} />
          </TouchableOpacity>

          <TouchableOpacity
            activeOpacity={0.8}
            onPress={() => {
              hapticLight();
              if (searchOpen) setSearchText("");
              setSearchOpen((v) => !v);
            }}
            style={[
              styles.topCircleBtn,
              searchOpen && styles.topCircleBtnActive,
            ]}
            accessibilityLabel="Search posts"
          >
            <Search
              size={18}
              color={searchOpen ? COLORS.brandPrimary : COLORS.textPrimary}
              strokeWidth={2}
            />
          </TouchableOpacity>

          {hasAnyNotification ? (
            <TouchableOpacity
              activeOpacity={0.8}
              onPress={() => {
                hapticLight();
                router.push("/notifications");
              }}
              style={styles.topCircleBtn}
              accessibilityLabel="Notifications"
            >
              <Bell size={19} color={COLORS.textPrimary} strokeWidth={2} />
              {totalBellUnreadCount > 0 ? (
                <View style={styles.unreadBadge}>
                  <Text style={styles.unreadBadgeText}>
                    {totalBellUnreadCount > 99 ? "99+" : totalBellUnreadCount}
                  </Text>
                </View>
              ) : null}
            </TouchableOpacity>
          ) : null}

          <TouchableOpacity
            activeOpacity={0.8}
            onPress={() => {
              hapticLight();
              router.push("/chat");
            }}
            style={styles.topCircleBtn}
            accessibilityLabel="Open chat"
          >
            <MessageCircle size={19} color={COLORS.textPrimary} strokeWidth={2} />
            {unreadChatCount > 0 ? (
              <View style={styles.unreadBadge}>
                <Text style={styles.unreadBadgeText}>
                  {unreadChatCount > 99 ? "99+" : unreadChatCount}
                </Text>
              </View>
            ) : null}
          </TouchableOpacity>
        </View>
      </View>

      {/* Inline Search Input kept outside FlatList so typing never remounts TextInput */}
      {searchOpen ? (
        <View style={styles.searchBar}>
          <Search size={16} color={COLORS.textSecondary} strokeWidth={1.75} />
          <TextInput
            value={searchText}
            onChangeText={setSearchText}
            placeholder="Search..."
            placeholderTextColor={COLORS.textMutedSpec}
            autoFocus
            returnKeyType="search"
            style={styles.searchInput}
          />
          {searchText ? (
            <TouchableOpacity
              onPress={() => {
                hapticLight();
                setSearchText("");
              }}
              hitSlop={8}
            >
              <X size={16} color={COLORS.textSecondary} strokeWidth={2} />
            </TouchableOpacity>
          ) : null}
        </View>
      ) : null}

      <FlatList
        ref={flatListRef}
        data={posts}
        keyExtractor={(item) => item._id}
        ListHeaderComponent={listHeader}
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="on-drag"
        contentContainerStyle={styles.listContent}
        showsVerticalScrollIndicator={false}
        refreshControl={
          <RefreshControl
            refreshing={feedQuery.isRefetching && !feedQuery.isFetchingNextPage}
            onRefresh={() => {
              hapticLight();
              void feedQuery.refetch();
              void activeRoomsQuery.refetch();
            }}
            tintColor={COLORS.brandPrimary}
          />
        }
        renderItem={({ item }) => (
          <PostCard
            post={item}
            isOwner={Boolean(myAuthId && item.authorId === myAuthId)}
            onPressAuthor={(author) => {
              hapticLight();
              setPreviewAuthor(author);
            }}
            onPressMessage={navigateToChat}
            onToggleLike={(p) => likeMutation.mutate(p._id)}
            onPressComments={(p) => {
              hapticLight();
              setCommentsPostId(p._id);
            }}
            onReport={(p) => {
              hapticLight();
              setReportError(null);
              setReportingPost(p);
            }}
            onPressTag={(tag) => {
              hapticSelection();
              setActiveTag(tag);
            }}
            onPressPhoto={(uri) => {
              hapticLight();
              setFullScreenImage(uri);
            }}
            onEdit={(p) => {
              hapticLight();
              setEditingPost(p);
              setAutoPickPhoto(false);
              setComposerOpen(true);
            }}
            onDelete={handleDeletePost}
          />
        )}
        onEndReachedThreshold={0.4}
        onEndReached={() => {
          if (feedQuery.hasNextPage && !feedQuery.isFetchingNextPage) {
            feedQuery.fetchNextPage();
          }
        }}
        ListFooterComponent={
          feedQuery.isFetchingNextPage ? (
            <View style={styles.footerLoader}>
              <ActivityIndicator size="small" color={COLORS.brandPrimary} />
            </View>
          ) : undefined
        }
        ListEmptyComponent={
          feedQuery.isLoading ? (
            <View style={styles.emptyBox}>
              <ActivityIndicator size="small" color={COLORS.brandPrimary} />
            </View>
          ) : (
            <View style={styles.emptyBox}>
              <Text style={styles.emptyTitle}>No posts yet</Text>
              <Text style={styles.emptySub}>
                Share your formation, tactics, or match highlights.
              </Text>
            </View>
          )
        }
      />

      <PostComposerModal
        visible={composerOpen}
        initialPost={editingPost}
        autoPickPhoto={autoPickPhoto}
        submitting={createMutation.isPending || updateMutation.isPending}
        onClose={() => {
          setComposerOpen(false);
          setAutoPickPhoto(false);
          setEditingPost(null);
        }}
        onSubmit={handleSubmitPost}
      />

      <FullScreenImageModal
        imageUri={fullScreenImage}
        onClose={() => setFullScreenImage(null)}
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
          setReportError(null);
          await reportMutation.mutateAsync({
            id: reportingPost._id,
            payload,
          });
        }}
      />

      <PlayerPreviewModal
        author={previewAuthor}
        isMe={Boolean(myAuthId && previewAuthor?.authId === myAuthId)}
        onClose={() => setPreviewAuthor(null)}
        onMessage={navigateToChat}
        onViewOwnProfile={() => {
          hapticLight();
          router.push("/(tabs)/profile");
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

      <RoomsModal
        visible={roomsModalMode !== null}
        initialMode={roomsModalMode ?? "list"}
        rooms={activeRooms}
        myAuthId={myAuthId}
        nowMs={nowMs}
        justCopiedId={justCopiedId}
        submitting={createRoomMutation.isPending}
        onClose={() => setRoomsModalMode(null)}
        onCreateRoom={async (payload) => {
          await createRoomMutation.mutateAsync(payload);
        }}
        onCopyRoom={(room) => {
          void handleCopyRoom(room);
        }}
        onDeleteRoom={handleDeleteRoom}
      />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
    backgroundColor: COLORS.bgPrimary,
  },
  topBar: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: SPACING.lg,
    paddingVertical: 10,
  },
  brandUserWrap: {
    flex: 1,
    justifyContent: "center",
    minHeight: 38,
    marginRight: 10,
  },
  brandText: {
    fontSize: 22,
    fontWeight: "800",
    color: COLORS.brandPrimary,
    letterSpacing: -0.5,
    flexShrink: 1,
  },
  topActions: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  topCircleBtn: {
    position: "relative",
    width: 38,
    height: 38,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  topCircleBtnActive: {
    backgroundColor: COLORS.brandTint,
  },
  unreadBadge: {
    position: "absolute",
    top: -4,
    right: -4,
    minWidth: 18,
    height: 18,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandPrimary,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 4,
    borderWidth: 1.5,
    borderColor: COLORS.bgPrimary,
  },
  unreadBadgeText: {
    fontSize: 10,
    fontWeight: "800",
    color: COLORS.white,
    includeFontPadding: false,
  },
  listContent: {
    paddingHorizontal: SPACING.lg,
    paddingTop: SPACING.xs,
    paddingBottom: 110,
  },
  searchBar: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.pill,
    paddingHorizontal: 14,
    height: 44,
    marginHorizontal: SPACING.lg,
    marginBottom: SPACING.sm,
  },
  searchInput: {
    flex: 1,
    fontSize: 14,
    color: COLORS.textPrimary,
  },
  activeFilterRow: {
    flexDirection: "row",
    marginBottom: SPACING.sm,
  },
  activeTagPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: RADII.pill,
  },
  activeTagText: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  footerLoader: {
    paddingVertical: SPACING.base,
    alignItems: "center",
  },
  emptyBox: {
    paddingVertical: 48,
    alignItems: "center",
  },
  emptyTitle: {
    fontSize: 16,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  emptySub: {
    fontSize: 13,
    color: COLORS.textSecondary,
    marginTop: 4,
    textAlign: "center",
  },
});
