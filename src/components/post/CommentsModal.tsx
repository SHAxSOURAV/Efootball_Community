import { ComponentRef, useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  FlatList,
  Image,
  Keyboard,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CornerDownRight,
  Send,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  X,
} from "lucide-react-native";
import { SwipeableBottomSheet } from "@/components/common/SwipeableBottomSheet";
import { postService } from "@/services/postService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { CommentReactionType, PostCommentItem } from "@/types";
import { formatRelativeTime } from "@/utils/dateTime";
import {
  hapticError,
  hapticHeavy,
  hapticLight,
  hapticMedium,
  hapticSelection,
  hapticSuccess,
} from "@/utils/haptics";

interface CommentsModalProps {
  postId: string | null;
  postAuthorId?: string;
  myAuthId?: string;
  onClose: () => void;
  onCommentAdded: (postId: string) => void;
  onCommentDeleted?: (postId: string, deletedCount: number) => void;
}

function computeNextReactionState(
  item: PostCommentItem,
  reaction: CommentReactionType
): {
  myReaction: CommentReactionType | null;
  likeCount: number;
  dislikeCount: number;
} {
  let likeCount = item.likeCount ?? 0;
  let dislikeCount = item.dislikeCount ?? 0;
  const current = item.myReaction;

  if (current === reaction) {
    if (reaction === "like") likeCount = Math.max(0, likeCount - 1);
    else dislikeCount = Math.max(0, dislikeCount - 1);
    return { myReaction: null, likeCount, dislikeCount };
  }

  if (current === "like") likeCount = Math.max(0, likeCount - 1);
  if (current === "dislike") dislikeCount = Math.max(0, dislikeCount - 1);

  if (reaction === "like") likeCount += 1;
  else dislikeCount += 1;

  return { myReaction: reaction, likeCount, dislikeCount };
}

export function CommentsModal({
  postId,
  postAuthorId = "",
  myAuthId = "",
  onClose,
  onCommentAdded,
  onCommentDeleted,
}: CommentsModalProps) {
  const queryClient = useQueryClient();
  const inputRef = useRef<ComponentRef<typeof TextInput>>(null);
  const [text, setText] = useState("");
  const [replyingTo, setReplyingTo] = useState<PostCommentItem | null>(null);
  const [expandedReplies, setExpandedReplies] = useState<Record<string, boolean>>({});
  const [repliesByParent, setRepliesByParent] = useState<
    Record<string, PostCommentItem[]>
  >({});
  const [loadingReplies, setLoadingReplies] = useState<Record<string, boolean>>({});

  useEffect(() => {
    if (!postId) {
      setText("");
      setReplyingTo(null);
      setExpandedReplies({});
      setRepliesByParent({});
      setLoadingReplies({});
    }
  }, [postId]);

  const commentsQuery = useQuery({
    queryKey: ["post-comments", postId],
    queryFn: async () => {
      if (!postId) return [];
      const res = await postService.getComments(postId, 1, 30);
      return res.data;
    },
    enabled: Boolean(postId),
  });

  const loadReplies = async (parentId: string) => {
    setLoadingReplies((prev) => ({ ...prev, [parentId]: true }));
    try {
      const res = await postService.getCommentReplies(parentId, 1, 30);
      setRepliesByParent((prev) => ({ ...prev, [parentId]: res.data }));
      setExpandedReplies((prev) => ({ ...prev, [parentId]: true }));
    } catch (err: unknown) {
      Alert.alert(
        "Failed",
        err instanceof Error ? err.message : "Could not load replies."
      );
    } finally {
      setLoadingReplies((prev) => ({ ...prev, [parentId]: false }));
    }
  };

  const toggleReplies = (parentId: string) => {
    hapticSelection();
    if (expandedReplies[parentId]) {
      setExpandedReplies((prev) => ({ ...prev, [parentId]: false }));
      return;
    }
    if (repliesByParent[parentId]) {
      setExpandedReplies((prev) => ({ ...prev, [parentId]: true }));
      return;
    }
    void loadReplies(parentId);
  };

  const addMutation = useMutation({
    mutationFn: async ({
      commentText,
      parentId,
    }: {
      commentText: string;
      parentId?: string | null;
    }) => {
      if (!postId) throw new Error("Missing post");
      return postService.addComment(postId, commentText, parentId);
    },
    onSuccess: (res) => {
      hapticSuccess();
      const created = res.data;
      setText("");
      setReplyingTo(null);
      Keyboard.dismiss();

      if (created.parentId) {
        const rootId = created.parentId;
        queryClient.setQueryData<PostCommentItem[]>(
          ["post-comments", postId],
          (prev) =>
            prev
              ? prev.map((c) =>
                  c._id === rootId
                    ? { ...c, replyCount: (c.replyCount ?? 0) + 1 }
                    : c
                )
              : prev
        );
        setRepliesByParent((prev) => ({
          ...prev,
          [rootId]: [...(prev[rootId] ?? []), created],
        }));
        setExpandedReplies((prev) => ({ ...prev, [rootId]: true }));
      } else {
        queryClient.setQueryData<PostCommentItem[]>(
          ["post-comments", postId],
          (prev) => (prev ? [created, ...prev] : [created])
        );
      }

      if (postId) onCommentAdded(postId);
      const earned = created.promoSparksEarned ?? 0;
      if (earned > 0) {
        void queryClient.invalidateQueries({ queryKey: ["my-wallet"] });
        Alert.alert(
          "Sparks Earned",
          `+${earned} Sparks credited to your wallet.`
        );
      }
    },
    onError: (err: unknown) => {
      hapticError();
      Alert.alert(
        "Comment Failed",
        err instanceof Error ? err.message : "Could not post comment."
      );
    },
  });

  const reactMutation = useMutation({
    mutationFn: ({
      comment,
      reaction,
    }: {
      comment: PostCommentItem;
      reaction: CommentReactionType;
    }) => postService.reactToComment(comment._id, reaction),
    onMutate: async ({ comment, reaction }) => {
      hapticLight();
      await queryClient.cancelQueries({ queryKey: ["post-comments", postId] });
      const prevComments = queryClient.getQueryData<PostCommentItem[]>([
        "post-comments",
        postId,
      ]);
      const prevReplies = repliesByParent;
      const next = computeNextReactionState(comment, reaction);

      if (comment.parentId) {
        const pid = comment.parentId;
        setRepliesByParent((prev) => ({
          ...prev,
          [pid]: (prev[pid] ?? []).map((r) =>
            r._id === comment._id ? { ...r, ...next } : r
          ),
        }));
      } else {
        queryClient.setQueryData<PostCommentItem[]>(
          ["post-comments", postId],
          (prev) =>
            prev
              ? prev.map((c) => (c._id === comment._id ? { ...c, ...next } : c))
              : prev
        );
      }

      return { prevComments, prevReplies };
    },
    onError: (_err, _vars, ctx) => {
      if (ctx?.prevComments) {
        queryClient.setQueryData(["post-comments", postId], ctx.prevComments);
      }
      if (ctx?.prevReplies) {
        setRepliesByParent(ctx.prevReplies);
      }
    },
    onSuccess: (res, { comment }) => {
      const serverData = res.data;
      if (comment.parentId) {
        const pid = comment.parentId;
        setRepliesByParent((prev) => ({
          ...prev,
          [pid]: (prev[pid] ?? []).map((r) =>
            r._id === comment._id ? { ...r, ...serverData } : r
          ),
        }));
      } else {
        queryClient.setQueryData<PostCommentItem[]>(
          ["post-comments", postId],
          (prev) =>
            prev
              ? prev.map((c) =>
                  c._id === comment._id ? { ...c, ...serverData } : c
                )
              : prev
        );
      }
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (comment: PostCommentItem) =>
      postService.deleteComment(comment._id),
    onSuccess: (res, comment) => {
      hapticSuccess();
      const deletedCount = res.data?.deletedCount ?? 1;
      if (comment.parentId) {
        const rootId = comment.parentId;
        setRepliesByParent((prev) => ({
          ...prev,
          [rootId]: (prev[rootId] ?? []).filter((r) => r._id !== comment._id),
        }));
        queryClient.setQueryData<PostCommentItem[]>(
          ["post-comments", postId],
          (prev) =>
            prev
              ? prev.map((c) =>
                  c._id === rootId
                    ? { ...c, replyCount: Math.max(0, (c.replyCount ?? 1) - 1) }
                    : c
                )
              : prev
        );
      } else {
        queryClient.setQueryData<PostCommentItem[]>(
          ["post-comments", postId],
          (prev) => (prev ? prev.filter((c) => c._id !== comment._id) : prev)
        );
        setRepliesByParent((prev) => {
          const copy = { ...prev };
          delete copy[comment._id];
          return copy;
        });
      }
      if (postId) onCommentDeleted?.(postId, deletedCount);
    },
    onError: (err: unknown) => {
      hapticError();
      Alert.alert(
        "Delete Failed",
        err instanceof Error ? err.message : "Could not delete comment."
      );
    },
  });

  const handleSend = () => {
    const cleaned = text.trim();
    if (!cleaned || addMutation.isPending) return;
    hapticMedium();
    addMutation.mutate({
      commentText: cleaned,
      parentId: replyingTo?._id ?? null,
    });
  };

  const handlePressReply = (comment: PostCommentItem) => {
    hapticSelection();
    setReplyingTo(comment);
    setTimeout(() => {
      inputRef.current?.focus();
    }, 60);
  };

  const handlePressDelete = (comment: PostCommentItem) => {
    hapticHeavy();
    Alert.alert("Delete Comment", "Remove this comment?", [
      { text: "Cancel", style: "cancel" },
      {
        text: "Delete",
        style: "destructive",
        onPress: () => deleteMutation.mutate(comment),
      },
    ]);
  };

  const renderCommentItem = (item: PostCommentItem, isReply = false) => {
    const initial = (item.authorName?.[0] || "P").toUpperCase();
    const canDelete = Boolean(
      myAuthId &&
        (item.authorId === myAuthId ||
          (postAuthorId && postAuthorId === myAuthId))
    );
    const liked = item.myReaction === "like";
    const disliked = item.myReaction === "dislike";

    return (
      <View
        key={item._id}
        style={[styles.commentRow, isReply && styles.replyRow]}
      >
        {item.authorImage ? (
          <Image
            source={{ uri: item.authorImage }}
            style={isReply ? styles.replyAvatar : styles.avatar}
          />
        ) : (
          <View
            style={
              isReply ? styles.replyAvatarFallback : styles.avatarFallback
            }
          >
            <Text style={styles.avatarText}>{initial}</Text>
          </View>
        )}

        <View style={styles.commentBodyWrap}>
          <View style={styles.bubble}>
            <View style={styles.bubbleTop}>
              <Text style={styles.authorName} numberOfLines={1}>
                {item.authorName}
                {item.authorBadge ? ` ${item.authorBadge}` : ""}
              </Text>
              <Text style={styles.time}>
                {formatRelativeTime(item.createdAt)}
              </Text>
            </View>
            <Text style={styles.commentText}>
              {isReply && item.replyToName ? (
                <Text style={styles.mentionText}>@{item.replyToName} </Text>
              ) : null}
              {item.text}
            </Text>
          </View>

          <View style={styles.actionsRow}>
            <TouchableOpacity
              activeOpacity={0.75}
              onPress={() =>
                reactMutation.mutate({ comment: item, reaction: "like" })
              }
              hitSlop={6}
              style={styles.reactionBtn}
            >
              <ThumbsUp
                size={13}
                color={liked ? COLORS.brandPrimary : COLORS.textSecondary}
                strokeWidth={liked ? 2.3 : 1.8}
              />
              {item.likeCount > 0 ? (
                <Text
                  style={[
                    styles.reactionCount,
                    liked && styles.reactionCountActive,
                  ]}
                >
                  {item.likeCount}
                </Text>
              ) : null}
            </TouchableOpacity>

            <TouchableOpacity
              activeOpacity={0.75}
              onPress={() =>
                reactMutation.mutate({ comment: item, reaction: "dislike" })
              }
              hitSlop={6}
              style={styles.reactionBtn}
            >
              <ThumbsDown
                size={13}
                color={disliked ? COLORS.textPrimary : COLORS.textSecondary}
                strokeWidth={disliked ? 2.3 : 1.8}
              />
              {item.dislikeCount > 0 ? (
                <Text
                  style={[
                    styles.reactionCount,
                    disliked && styles.dislikeCountActive,
                  ]}
                >
                  {item.dislikeCount}
                </Text>
              ) : null}
            </TouchableOpacity>

            <TouchableOpacity
              activeOpacity={0.75}
              onPress={() => handlePressReply(item)}
              hitSlop={6}
              style={styles.replyActionBtn}
            >
              <Text style={styles.replyActionText}>Reply</Text>
            </TouchableOpacity>

            {canDelete ? (
              <TouchableOpacity
                activeOpacity={0.75}
                onPress={() => handlePressDelete(item)}
                hitSlop={6}
                style={styles.deleteBtn}
                accessibilityLabel="Delete comment"
              >
                <Trash2
                  size={13}
                  color={COLORS.brandPrimary}
                  strokeWidth={1.85}
                />
              </TouchableOpacity>
            ) : null}
          </View>
        </View>
      </View>
    );
  };

  const header = (
    <View style={styles.header}>
      <Text style={styles.title}>Comments</Text>
      <TouchableOpacity onPress={onClose} style={styles.closeBtn}>
        <X size={18} color={COLORS.textPrimary} strokeWidth={2} />
      </TouchableOpacity>
    </View>
  );

  return (
    <SwipeableBottomSheet
      visible={Boolean(postId)}
      onClose={onClose}
      header={header}
      heightRatio={0.85}
      fillHeight
    >
      <FlatList
        data={commentsQuery.data ?? []}
        keyExtractor={(item) => item._id}
        style={styles.listFlex}
        contentContainerStyle={styles.list}
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="on-drag"
        showsVerticalScrollIndicator={false}
        renderItem={({ item }) => {
          const replies = repliesByParent[item._id] ?? [];
          const isExpanded = Boolean(expandedReplies[item._id]);
          const isLoading = Boolean(loadingReplies[item._id]);

          return (
            <View style={styles.threadWrap}>
              {renderCommentItem(item, false)}

              {item.replyCount > 0 ? (
                <TouchableOpacity
                  activeOpacity={0.75}
                  onPress={() => toggleReplies(item._id)}
                  style={styles.viewRepliesBtn}
                >
                  <CornerDownRight
                    size={13}
                    color={COLORS.textSecondary}
                    strokeWidth={2}
                  />
                  {isLoading ? (
                    <ActivityIndicator
                      size="small"
                      color={COLORS.brandPrimary}
                    />
                  ) : (
                    <Text style={styles.viewRepliesText}>
                      {isExpanded
                        ? "Hide replies"
                        : `View ${item.replyCount} ${
                            item.replyCount === 1 ? "reply" : "replies"
                          }`}
                    </Text>
                  )}
                </TouchableOpacity>
              ) : null}

              {isExpanded && replies.length > 0 ? (
                <View style={styles.repliesList}>
                  {replies.map((reply) => renderCommentItem(reply, true))}
                </View>
              ) : null}
            </View>
          );
        }}
        ListEmptyComponent={
          commentsQuery.isLoading ? (
            <View style={styles.center}>
              <ActivityIndicator size="small" color={COLORS.brandPrimary} />
            </View>
          ) : (
            <View style={styles.center}>
              <Text style={styles.emptyText}>No comments yet.</Text>
            </View>
          )
        }
      />

      {replyingTo ? (
        <View style={styles.replyingBar}>
          <Text style={styles.replyingText} numberOfLines={1}>
            Replying to{" "}
            <Text style={styles.replyingName}>{replyingTo.authorName}</Text>
          </Text>
          <TouchableOpacity
            onPress={() => setReplyingTo(null)}
            hitSlop={8}
            accessibilityLabel="Cancel reply"
          >
            <X size={15} color={COLORS.textSecondary} strokeWidth={2} />
          </TouchableOpacity>
        </View>
      ) : null}

      <View style={styles.inputRow}>
        <TextInput
          ref={inputRef}
          value={text}
          onChangeText={setText}
          placeholder={
            replyingTo
              ? `Reply to ${replyingTo.authorName}...`
              : "Write a comment..."
          }
          placeholderTextColor={COLORS.textMutedSpec}
          maxLength={1000}
          returnKeyType="send"
          onSubmitEditing={handleSend}
          style={styles.input}
        />
        <TouchableOpacity
          onPress={handleSend}
          disabled={!text.trim() || addMutation.isPending}
          style={[
            styles.sendBtn,
            (!text.trim() || addMutation.isPending) && styles.sendDisabled,
          ]}
        >
          {addMutation.isPending ? (
            <ActivityIndicator size="small" color={COLORS.white} />
          ) : (
            <Send size={16} color={COLORS.white} strokeWidth={2} />
          )}
        </TouchableOpacity>
      </View>
    </SwipeableBottomSheet>
  );
}

const styles = StyleSheet.create({
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingBottom: SPACING.md,
  },
  title: { fontSize: 18, fontWeight: "700", color: COLORS.textPrimary },
  closeBtn: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  listFlex: {
    flex: 1,
  },
  list: {
    paddingHorizontal: SPACING.lg,
    paddingBottom: 16,
    flexGrow: 1,
  },
  threadWrap: {
    marginBottom: SPACING.md,
  },
  commentRow: {
    flexDirection: "row",
    gap: 10,
  },
  replyRow: {
    marginTop: 10,
  },
  avatar: { width: 34, height: 34, borderRadius: RADII.pill },
  replyAvatar: { width: 26, height: 26, borderRadius: RADII.pill },
  avatarFallback: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
  },
  replyAvatarFallback: {
    width: 26,
    height: 26,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
  },
  avatarText: { fontSize: 12, fontWeight: "800", color: COLORS.brandPrimary },
  commentBodyWrap: {
    flex: 1,
  },
  bubble: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.input,
    paddingHorizontal: 12,
    paddingVertical: 9,
  },
  bubbleTop: {
    flexDirection: "row",
    justifyContent: "space-between",
    gap: 8,
    marginBottom: 2,
  },
  authorName: {
    fontSize: 13,
    fontWeight: "700",
    color: COLORS.textPrimary,
    flexShrink: 1,
  },
  time: { fontSize: 11, color: COLORS.textSecondary },
  commentText: { fontSize: 13, lineHeight: 18, color: COLORS.textPrimary },
  mentionText: { fontWeight: "700", color: COLORS.brandPrimary },
  actionsRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 14,
    marginTop: 5,
    paddingLeft: 4,
  },
  reactionBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    minHeight: 24,
  },
  reactionCount: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
  },
  reactionCountActive: {
    color: COLORS.brandPrimary,
    fontWeight: "700",
  },
  dislikeCountActive: {
    color: COLORS.textPrimary,
    fontWeight: "700",
  },
  replyActionBtn: {
    minHeight: 24,
    justifyContent: "center",
  },
  replyActionText: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  deleteBtn: {
    minHeight: 24,
    justifyContent: "center",
    marginLeft: "auto",
  },
  viewRepliesBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    marginLeft: 44,
    marginTop: 6,
    minHeight: 24,
  },
  viewRepliesText: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.textSecondary,
  },
  repliesList: {
    marginLeft: 44,
  },
  center: {
    paddingVertical: 40,
    alignItems: "center",
  },
  emptyText: { fontSize: 13, color: COLORS.textSecondary },
  replyingBar: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    backgroundColor: COLORS.bgSurface,
    paddingHorizontal: SPACING.lg,
    paddingVertical: 8,
  },
  replyingText: {
    fontSize: 12,
    color: COLORS.textSecondary,
    flex: 1,
    marginRight: 8,
  },
  replyingName: {
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  inputRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    paddingHorizontal: SPACING.lg,
    paddingTop: SPACING.sm,
    paddingBottom: SPACING.xs,
    backgroundColor: COLORS.bgPrimary,
  },
  input: {
    flex: 1,
    height: 44,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    paddingHorizontal: 16,
    fontSize: 14,
    color: COLORS.textPrimary,
  },
  sendBtn: {
    width: 44,
    height: 44,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandPrimary,
    alignItems: "center",
    justifyContent: "center",
  },
  sendDisabled: { opacity: 0.45 },
});
