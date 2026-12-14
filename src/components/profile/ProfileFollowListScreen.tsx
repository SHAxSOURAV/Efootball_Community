import { useState } from "react";
import {
  ActivityIndicator,
  Alert,
  FlatList,
  Image,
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
  RefreshCw,
  UserCheck,
  UserPlus,
  Users,
} from "lucide-react-native";
import { PlayerPreviewModal } from "@/components/post/PlayerPreviewModal";
import { chatService } from "@/services/chatService";
import { userService } from "@/services/userService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { CursorMeta, FollowNetworkUser, PostAuthor } from "@/types";
import { hapticError, hapticLight, hapticMedium, hapticSuccess } from "@/utils/haptics";

export type FollowDirection = "following" | "followers";

interface ProfileFollowListScreenProps {
  direction: FollowDirection;
  title: string;
  emptyTitle: string;
  emptySubtitle: string;
}

function formatPlayStyle(value?: string | null): string {
  if (!value) return "";
  return value
    .toLowerCase()
    .split("_")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

function toPostAuthor(user: FollowNetworkUser): PostAuthor {
  return {
    authId: user.authId,
    userId: user.authId,
    name: user.name,
    profile_image: user.profile_image,
    playStyle: user.playStyle,
    favoriteFormation: user.favoriteFormation,
  };
}

export function ProfileFollowListScreen({
  direction,
  title,
  emptyTitle,
  emptySubtitle,
}: ProfileFollowListScreenProps) {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const queryClient = useQueryClient();

  const [previewAuthor, setPreviewAuthor] = useState<PostAuthor | null>(null);
  const [pendingAuthId, setPendingAuthId] = useState<string | null>(null);

  const profileQuery = useQuery({
    queryKey: ["user-profile"],
    queryFn: async () => (await userService.getProfile()).data,
  });

  const listQuery = useInfiniteQuery({
    queryKey: ["profile-follow-list", direction],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      direction === "following"
        ? userService.getMyFollowing({ cursor: pageParam, limit: 20 })
        : userService.getMyFollowers({ cursor: pageParam, limit: 20 }),
    getNextPageParam: (lastPage) =>
      lastPage.meta.hasMore ? (lastPage.meta.nextCursor ?? undefined) : undefined,
  });

  const followMutation = useMutation({
    mutationFn: (targetAuthId: string) => userService.toggleFollow(targetAuthId),
    onMutate: (targetAuthId) => {
      setPendingAuthId(targetAuthId);
    },
    onSuccess: (res, targetAuthId) => {
      hapticSuccess();
      queryClient.setQueriesData<{
        pages: Array<{ data: FollowNetworkUser[]; meta: CursorMeta }>;
        pageParams: unknown[];
      }>({ queryKey: ["profile-follow-list"] }, (old) => {
        if (!old) return old;
        return {
          ...old,
          pages: old.pages.map((page) => ({
            ...page,
            data: page.data.map((u) =>
              u.authId === targetAuthId
                ? {
                    ...u,
                    isFollowing: res.data.following,
                    followerCount: res.data.followerCount,
                  }
                : u
            ),
          })),
        };
      });
      void queryClient.invalidateQueries({
        queryKey: ["public-player-profile", targetAuthId],
      });
      void queryClient.invalidateQueries({
        queryKey: ["user-activity-summary"],
      });
    },
    onError: (err: { message?: string }) => {
      hapticError();
      Alert.alert("Error", err.message || "Could not update follow status.");
    },
    onSettled: () => {
      setPendingAuthId(null);
    },
  });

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

  const myAuthId = profileQuery.data?.authId?._id || "";
  const users = listQuery.data?.pages.flatMap((p) => p.data) ?? [];
  const EmptyIcon = direction === "following" ? UserCheck : Users;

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
          {[0, 1, 2, 3, 4].map((idx) => (
            <View key={idx} style={styles.skeletonRow}>
              <View style={styles.skeletonAvatar} />
              <View style={styles.skeletonLines}>
                <View style={styles.skeletonLineShort} />
                <View style={styles.skeletonLineTiny} />
              </View>
              <View style={styles.skeletonPill} />
            </View>
          ))}
        </View>
      ) : listQuery.isError ? (
        <View style={styles.centerState}>
          <View style={styles.emptyIconCircle}>
            <RefreshCw size={22} color={COLORS.brandPrimary} strokeWidth={1.8} />
          </View>
          <Text style={styles.emptyTitle}>Could not load {title.toLowerCase()}</Text>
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
          data={users}
          keyExtractor={(item) => item.authId}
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
            const initial = (item.name?.[0] || "P").toUpperCase();
            const isToggling = pendingAuthId === item.authId;
            const metaParts = [
              formatPlayStyle(item.playStyle),
              item.favoriteFormation ?? "",
            ].filter(Boolean);

            return (
              <View style={styles.userCard}>
                <TouchableOpacity
                  style={styles.userTapArea}
                  activeOpacity={0.8}
                  onPress={() => {
                    hapticLight();
                    setPreviewAuthor(toPostAuthor(item));
                  }}
                >
                  {item.profile_image ? (
                    <Image
                      source={{ uri: item.profile_image }}
                      style={styles.avatar}
                    />
                  ) : (
                    <View style={styles.avatarFallback}>
                      <Text style={styles.avatarText}>{initial}</Text>
                    </View>
                  )}

                  <View style={styles.userInfo}>
                    <Text style={styles.userName} numberOfLines={1}>
                      {item.name}
                    </Text>
                    <Text style={styles.userMeta} numberOfLines={1}>
                      {metaParts.length > 0
                        ? `${metaParts.join(" • ")} • `
                        : ""}
                      {item.followerCount} followers
                    </Text>
                  </View>
                </TouchableOpacity>

                <TouchableOpacity
                  activeOpacity={0.8}
                  disabled={isToggling}
                  onPress={() => {
                    hapticMedium();
                    followMutation.mutate(item.authId);
                  }}
                  style={[
                    styles.followPill,
                    item.isFollowing && styles.followingPill,
                  ]}
                >
                  {isToggling ? (
                    <ActivityIndicator
                      size="small"
                      color={
                        item.isFollowing ? COLORS.brandPrimary : COLORS.white
                      }
                    />
                  ) : (
                    <>
                      {item.isFollowing ? (
                        <UserCheck
                          size={14}
                          color={COLORS.brandPrimary}
                          strokeWidth={2}
                        />
                      ) : (
                        <UserPlus
                          size={14}
                          color={COLORS.white}
                          strokeWidth={2}
                        />
                      )}
                      <Text
                        style={[
                          styles.followPillText,
                          item.isFollowing && styles.followingPillText,
                        ]}
                      >
                        {item.isFollowing ? "Following" : "Follow"}
                      </Text>
                    </>
                  )}
                </TouchableOpacity>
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

      <PlayerPreviewModal
        author={previewAuthor}
        isMe={Boolean(
          previewAuthor && myAuthId && previewAuthor.authId === myAuthId
        )}
        onClose={() => setPreviewAuthor(null)}
        onMessage={navigateToChat}
        onViewOwnProfile={() => router.replace("/(tabs)/profile")}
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
  userCard: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: SPACING.md,
    marginBottom: SPACING.md,
    gap: SPACING.sm,
  },
  userTapArea: {
    flex: 1,
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.md,
  },
  avatar: {
    width: 46,
    height: 46,
    borderRadius: RADII.pill,
  },
  avatarFallback: {
    width: 46,
    height: 46,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
  },
  avatarText: {
    fontSize: 18,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  userInfo: {
    flex: 1,
  },
  userName: {
    fontSize: 15,
    fontWeight: "600",
    color: COLORS.textPrimary,
    marginBottom: 2,
  },
  userMeta: {
    fontSize: 12,
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
  },
  followPill: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 5,
    backgroundColor: COLORS.brandPrimary,
    paddingHorizontal: 14,
    minHeight: 36,
    minWidth: 96,
    borderRadius: RADII.pill,
  },
  followingPill: {
    backgroundColor: COLORS.bgPrimary,
  },
  followPillText: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.white,
  },
  followingPillText: {
    color: COLORS.brandPrimary,
  },
  skeletonWrap: {
    paddingHorizontal: SPACING.lg,
    paddingTop: SPACING.xs,
    gap: SPACING.md,
  },
  skeletonRow: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: SPACING.md,
    gap: SPACING.md,
  },
  skeletonAvatar: {
    width: 46,
    height: 46,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
  },
  skeletonLines: {
    flex: 1,
    gap: 6,
  },
  skeletonLineShort: {
    width: "55%",
    height: 13,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
  },
  skeletonLineTiny: {
    width: "40%",
    height: 11,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
  },
  skeletonPill: {
    width: 84,
    height: 34,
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
