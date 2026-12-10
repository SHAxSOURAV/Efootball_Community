import {
  ActivityIndicator,
  Alert,
  Image,
  Modal,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { SafeAreaView } from "react-native-safe-area-context";
import { Ban, MessageCircle, UserCheck, UserPlus, X } from "lucide-react-native";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { userService } from "@/services/userService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { PostAuthor, PublicPlayerProfile } from "@/types";
import { formatLastSeen } from "@/utils/dateTime";
import {
  hapticError,
  hapticHeavy,
  hapticLight,
  hapticSuccess,
  hapticWarning,
} from "@/utils/haptics";

interface PlayerPreviewModalProps {
  author: PostAuthor | null;
  isMe: boolean;
  onClose: () => void;
  onMessage: (author: PostAuthor) => void;
  onViewOwnProfile: () => void;
}

function formatPlayStyle(value?: string | null): string {
  if (!value) return "";
  return value
    .toLowerCase()
    .split("_")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

export function PlayerPreviewModal({
  author,
  isMe,
  onClose,
  onMessage,
  onViewOwnProfile,
}: PlayerPreviewModalProps) {
  const queryClient = useQueryClient();
  const targetId = author?.authId ?? "";

  const profileQuery = useQuery({
    queryKey: ["public-player-profile", targetId],
    queryFn: async () => {
      const res = await userService.getPublicProfile(targetId);
      return res.data;
    },
    enabled: Boolean(targetId),
  });

  const followMutation = useMutation({
    mutationFn: () => userService.toggleFollow(targetId),
    onSuccess: (res) => {
      hapticSuccess();
      queryClient.setQueryData<PublicPlayerProfile>(
        ["public-player-profile", targetId],
        (prev) =>
          prev
            ? {
                ...prev,
                isFollowing: res.data.following,
                followerCount: res.data.followerCount,
              }
            : prev
      );
      void queryClient.invalidateQueries({
        queryKey: ["user-activity-summary"],
      });
      void queryClient.invalidateQueries({
        queryKey: ["profile-follow-list"],
      });
    },
    onError: (err: { message?: string }) => {
      hapticError();
      Alert.alert("Error", err.message || "Could not update follow status.");
    },
  });

  const blockMutation = useMutation({
    mutationFn: () => userService.toggleBlock(targetId),
    onSuccess: (res) => {
      hapticHeavy();
      queryClient.setQueryData<PublicPlayerProfile>(
        ["public-player-profile", targetId],
        (prev) =>
          prev
            ? {
                ...prev,
                isBlocked: res.data.blocked,
                isFollowing: res.data.blocked ? false : prev.isFollowing,
              }
            : prev
      );
      queryClient.invalidateQueries({ queryKey: ["posts-feed"] });
      void queryClient.invalidateQueries({
        queryKey: ["user-activity-summary"],
      });
      void queryClient.invalidateQueries({
        queryKey: ["profile-follow-list"],
      });
      void queryClient.invalidateQueries({
        queryKey: ["profile-post-list"],
      });
      if (res.data.blocked) {
        onClose();
      }
    },
    onError: (err: { message?: string }) => {
      hapticError();
      Alert.alert("Error", err.message || "Could not update block status.");
    },
  });

  const pub = profileQuery.data;
  const displayName = pub?.name ?? author?.name ?? "Player";
  const avatarUri = pub?.profile_image ?? author?.profile_image;
  const playStyle = pub?.playStyle ?? author?.playStyle;
  const formation = pub?.favoriteFormation ?? author?.favoriteFormation;
  const initial = (displayName[0] || "P").toUpperCase();

  const confirmFollow = () => {
    hapticLight();
    const isFollowing = Boolean(pub?.isFollowing);
    Alert.alert(
      isFollowing ? "Unfollow Player" : "Follow Player",
      isFollowing
        ? `Stop following ${displayName}?`
        : `Follow ${displayName}?`,
      [
        { text: "Cancel", style: "cancel" },
        { text: "OK", onPress: () => followMutation.mutate() },
      ]
    );
  };

  const confirmBlock = () => {
    hapticWarning();
    const isBlocked = Boolean(pub?.isBlocked);
    Alert.alert(
      isBlocked ? "Unblock Player" : "Block Player",
      isBlocked
        ? `Unblock ${displayName}?`
        : `Block ${displayName}? You will no longer see their posts.`,
      [
        { text: "Cancel", style: "cancel" },
        {
          text: "OK",
          style: isBlocked ? "default" : "destructive",
          onPress: () => blockMutation.mutate(),
        },
      ]
    );
  };

  return (
    <Modal
      visible={Boolean(author)}
      transparent
      animationType="fade"
      onRequestClose={onClose}
    >
      <View style={styles.backdrop}>
        <SafeAreaView style={styles.sheetWrap} edges={["bottom"]}>
          {author ? (
            <View style={styles.sheet}>
              <TouchableOpacity
                onPress={() => {
                  hapticLight();
                  onClose();
                }}
                style={styles.closeBtn}
              >
                <X size={18} color={COLORS.textPrimary} strokeWidth={2} />
              </TouchableOpacity>

              <View style={styles.center}>
                {avatarUri ? (
                  <Image source={{ uri: avatarUri }} style={styles.avatar} />
                ) : (
                  <View style={styles.avatarFallback}>
                    <Text style={styles.avatarText}>{initial}</Text>
                  </View>
                )}

                <Text style={styles.name}>
                  {displayName}
                  {(pub?.winnerBadge ?? author?.winnerBadge)
                    ? ` ${pub?.winnerBadge ?? author?.winnerBadge}`
                    : ""}
                </Text>

                {pub ? (
                  <View style={styles.presenceRow}>
                    <View
                      style={[
                        styles.presenceDot,
                        pub.isOnline && styles.presenceDotOnline,
                      ]}
                    />
                    <Text
                      style={[
                        styles.presenceText,
                        pub.isOnline && styles.presenceTextOnline,
                      ]}
                    >
                      {formatLastSeen(pub.isOnline, pub.lastSeenAt)}
                    </Text>
                  </View>
                ) : null}

                {/* Follower & Following Counts */}
                <View style={styles.statsRow}>
                  {profileQuery.isLoading ? (
                    <ActivityIndicator
                      size="small"
                      color={COLORS.brandPrimary}
                    />
                  ) : (
                    <>
                      <Text style={styles.statText}>
                        <Text style={styles.statNum}>
                          {pub?.followerCount ?? 0}
                        </Text>{" "}
                        Followers
                      </Text>
                      <Text style={styles.statDot}>•</Text>
                      <Text style={styles.statText}>
                        <Text style={styles.statNum}>
                          {pub?.followingCount ?? 0}
                        </Text>{" "}
                        Following
                      </Text>
                    </>
                  )}
                </View>

                {playStyle || formation ? (
                  <View style={styles.badges}>
                    {playStyle ? (
                      <View style={styles.crimsonPill}>
                        <Text style={styles.crimsonText}>
                          {formatPlayStyle(playStyle)}
                        </Text>
                      </View>
                    ) : null}
                    {formation ? (
                      <View style={styles.neutralPill}>
                        <Text style={styles.neutralText}>{formation}</Text>
                      </View>
                    ) : null}
                  </View>
                ) : null}
              </View>

              {isMe ? (
                <PrimaryButton
                  title="Open My Profile"
                  onPress={() => {
                    onClose();
                    onViewOwnProfile();
                  }}
                />
              ) : (
                <View style={styles.actionsWrap}>
                  <View style={styles.actionRow}>
                    <TouchableOpacity
                      activeOpacity={0.85}
                      disabled={followMutation.isPending || profileQuery.isLoading}
                      onPress={confirmFollow}
                      style={[
                        styles.secondaryBtn,
                        pub?.isFollowing && styles.followingBtn,
                      ]}
                    >
                      {pub?.isFollowing ? (
                        <UserCheck
                          size={16}
                          color={COLORS.brandPrimary}
                          strokeWidth={2}
                        />
                      ) : (
                        <UserPlus
                          size={16}
                          color={COLORS.textPrimary}
                          strokeWidth={2}
                        />
                      )}
                      <Text
                        style={[
                          styles.secondaryBtnText,
                          pub?.isFollowing && styles.followingBtnText,
                        ]}
                      >
                        {pub?.isFollowing ? "Following" : "Follow"}
                      </Text>
                    </TouchableOpacity>

                    <TouchableOpacity
                      activeOpacity={0.85}
                      disabled={blockMutation.isPending || profileQuery.isLoading}
                      onPress={confirmBlock}
                      style={[
                        styles.secondaryBtn,
                        pub?.isBlocked && styles.blockedBtn,
                      ]}
                    >
                      <Ban
                        size={16}
                        color={
                          pub?.isBlocked
                            ? COLORS.brandPrimary
                            : COLORS.textSecondary
                        }
                        strokeWidth={2}
                      />
                      <Text
                        style={[
                          styles.secondaryBtnText,
                          pub?.isBlocked && styles.followingBtnText,
                        ]}
                      >
                        {pub?.isBlocked ? "Unblock" : "Block"}
                      </Text>
                    </TouchableOpacity>
                  </View>

                  <TouchableOpacity
                    activeOpacity={0.85}
                    onPress={() => {
                      onClose();
                      onMessage(author);
                    }}
                    style={styles.msgBtn}
                  >
                    <MessageCircle
                      size={18}
                      color={COLORS.white}
                      strokeWidth={2}
                    />
                    <Text style={styles.msgBtnText}>Message Player</Text>
                  </TouchableOpacity>
                </View>
              )}
            </View>
          ) : null}
        </SafeAreaView>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: COLORS.backdrop,
    justifyContent: "flex-end",
  },
  sheetWrap: { width: "100%" },
  sheet: {
    backgroundColor: COLORS.bgPrimary,
    borderTopLeftRadius: RADII.sheet,
    borderTopRightRadius: RADII.sheet,
    padding: SPACING.xl,
  },
  closeBtn: {
    alignSelf: "flex-end",
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  center: {
    alignItems: "center",
    marginBottom: SPACING.lg,
  },
  avatar: {
    width: 76,
    height: 76,
    borderRadius: RADII.pill,
    marginBottom: SPACING.md,
  },
  avatarFallback: {
    width: 76,
    height: 76,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: SPACING.md,
  },
  avatarText: {
    fontSize: 28,
    fontWeight: "800",
    color: COLORS.brandPrimary,
  },
  name: {
    fontSize: 19,
    fontWeight: "800",
    color: COLORS.textPrimary,
  },
  presenceRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    marginTop: 4,
  },
  presenceDot: {
    width: 8,
    height: 8,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.textMutedSpec,
  },
  presenceDotOnline: {
    backgroundColor: "#16A34A",
  },
  presenceText: {
    fontSize: 12,
    color: COLORS.textSecondary,
    fontWeight: "500",
  },
  presenceTextOnline: {
    color: "#16A34A",
    fontWeight: "600",
  },
  statsRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    marginTop: 6,
  },
  statText: {
    fontSize: 13,
    color: COLORS.textSecondary,
  },
  statNum: {
    fontWeight: "800",
    color: COLORS.textPrimary,
  },
  statDot: {
    color: COLORS.textMutedSpec,
  },
  badges: {
    flexDirection: "row",
    gap: 8,
    marginTop: 10,
  },
  crimsonPill: {
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 12,
    paddingVertical: 5,
    borderRadius: RADII.pill,
  },
  crimsonText: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  neutralPill: {
    backgroundColor: COLORS.bgSurface,
    paddingHorizontal: 12,
    paddingVertical: 5,
    borderRadius: RADII.pill,
  },
  neutralText: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  actionsWrap: {
    gap: 10,
  },
  actionRow: {
    flexDirection: "row",
    gap: 10,
  },
  secondaryBtn: {
    flex: 1,
    height: 46,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
  },
  followingBtn: {
    backgroundColor: COLORS.brandTint,
  },
  blockedBtn: {
    backgroundColor: COLORS.brandTint,
  },
  secondaryBtnText: {
    fontSize: 14,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  followingBtnText: {
    color: COLORS.brandPrimary,
  },
  msgBtn: {
    height: 52,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandPrimary,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
  },
  msgBtnText: {
    fontSize: 15,
    fontWeight: "700",
    color: COLORS.white,
  },
});
