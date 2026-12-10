import { Image, StyleSheet, Text, TouchableOpacity, View } from "react-native";
import {
  Edit3,
  Flag,
  Heart,
  MessageCircle,
  MessageSquare,
  Trash2,
} from "lucide-react-native";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { PostAuthor, PostItem } from "@/types";
import { formatRelativeTime } from "@/utils/dateTime";
import { hapticHeavy, hapticLight, hapticSelection } from "@/utils/haptics";

interface PostCardProps {
  post: PostItem;
  isOwner: boolean;
  onPressAuthor?: (author: PostAuthor) => void;
  onPressMessage?: (author: PostAuthor) => void;
  onReport?: (post: PostItem) => void;
  onToggleLike?: (post: PostItem) => void;
  onPressComments?: (post: PostItem) => void;
  onPressTag?: (tag: string) => void;
  onPressPhoto: (uri: string) => void;
  onEdit?: (post: PostItem) => void;
  onDelete?: (post: PostItem) => void;
}

export function PostCard({
  post,
  isOwner,
  onPressAuthor,
  onPressMessage,
  onReport,
  onToggleLike,
  onPressComments,
  onPressTag,
  onPressPhoto,
  onEdit,
  onDelete,
}: PostCardProps) {
  const initial = (post.author.name?.[0] || "P").toUpperCase();

  return (
    <View style={styles.card}>
      {/* Author Header */}
      <View style={styles.headerRow}>
        <TouchableOpacity
          activeOpacity={0.8}
          onPress={() => {
            hapticLight();
            onPressAuthor?.(post.author);
          }}
          style={styles.authorTapArea}
        >
          {post.author.profile_image ? (
            <Image
              source={{ uri: post.author.profile_image }}
              style={styles.avatar}
            />
          ) : (
            <View style={styles.avatarFallback}>
              <Text style={styles.avatarText}>{initial}</Text>
            </View>
          )}

          <View style={styles.authorMeta}>
            <Text style={styles.authorName} numberOfLines={1}>
              {post.author.name}
              {post.author.winnerBadge ? ` ${post.author.winnerBadge}` : ""}
            </Text>
            <View style={styles.subRow}>
              <Text style={styles.timeText}>
                {formatRelativeTime(post.createdAt)}
              </Text>
              {post.author.favoriteFormation ? (
                <Text style={styles.dotMeta}>
                  • {post.author.favoriteFormation}
                </Text>
              ) : null}
            </View>
          </View>
        </TouchableOpacity>

        {isOwner ? (
          <View style={styles.ownerActions}>
            {onEdit ? (
              <TouchableOpacity
                onPress={() => onEdit(post)}
                hitSlop={8}
                style={styles.smallActionBtn}
              >
                <Edit3 size={15} color={COLORS.textSecondary} strokeWidth={1.75} />
              </TouchableOpacity>
            ) : null}
            {onDelete ? (
              <TouchableOpacity
                onPress={() => {
                  hapticHeavy();
                  onDelete(post);
                }}
                hitSlop={8}
                style={styles.smallActionBtn}
              >
                <Trash2 size={15} color={COLORS.brandPrimary} strokeWidth={1.75} />
              </TouchableOpacity>
            ) : null}
          </View>
        ) : (
          <View style={styles.ownerActions}>
            {onPressMessage ? (
              <TouchableOpacity
                onPress={() => {
                  hapticLight();
                  onPressMessage(post.author);
                }}
                hitSlop={8}
                style={styles.smallActionBtn}
                accessibilityLabel="Message player"
              >
                <MessageCircle
                  size={15}
                  color={COLORS.textPrimary}
                  strokeWidth={1.75}
                />
              </TouchableOpacity>
            ) : null}
            {onReport ? (
              <TouchableOpacity
                onPress={() => onReport(post)}
                hitSlop={8}
                style={styles.smallActionBtn}
                accessibilityLabel="Report post"
              >
                <Flag size={14} color={COLORS.textSecondary} strokeWidth={1.75} />
              </TouchableOpacity>
            ) : null}
          </View>
        )}
      </View>

      {/* Headline & Body */}
      {post.headline ? (
        <Text style={styles.headline}>{post.headline}</Text>
      ) : null}
      <Text style={styles.body}>{post.body}</Text>

      {/* Tags */}
      {post.tags.length > 0 ? (
        <View style={styles.tagsRow}>
          {post.tags.map((tag) => (
            <TouchableOpacity
              key={tag}
              activeOpacity={0.75}
              onPress={() => {
                hapticSelection();
                onPressTag?.(tag);
              }}
              style={styles.tagPill}
            >
              <Text style={styles.tagText}>#{tag}</Text>
            </TouchableOpacity>
          ))}
        </View>
      ) : null}

      {/* Photos (up to 2) */}
      {post.photos.length === 1 ? (
        <TouchableOpacity
          activeOpacity={0.9}
          onPress={() => {
            hapticLight();
            onPressPhoto(post.photos[0]!);
          }}
          style={styles.singlePhotoWrap}
        >
          <Image
            source={{ uri: post.photos[0] }}
            style={styles.singlePhoto}
            resizeMode="cover"
          />
        </TouchableOpacity>
      ) : post.photos.length >= 2 ? (
        <View style={styles.doublePhotoGrid}>
          {post.photos.slice(0, 2).map((uri, idx) => (
            <TouchableOpacity
              key={`${uri}-${idx}`}
              activeOpacity={0.9}
              onPress={() => {
                hapticLight();
                onPressPhoto(uri);
              }}
              style={styles.doublePhotoWrap}
            >
              <Image
                source={{ uri }}
                style={styles.doublePhoto}
                resizeMode="cover"
              />
            </TouchableOpacity>
          ))}
        </View>
      ) : null}

      {/* Engagement Footer (Like + Comment) */}
      <View style={styles.footerRow}>
        <TouchableOpacity
          activeOpacity={0.75}
          onPress={() => {
            hapticLight();
            onToggleLike?.(post);
          }}
          style={styles.engageBtn}
        >
          <Heart
            size={16}
            color={post.isLiked ? COLORS.brandPrimary : COLORS.textSecondary}
            fill={post.isLiked ? COLORS.brandPrimary : "transparent"}
            strokeWidth={1.8}
          />
          <Text
            style={[
              styles.engageText,
              post.isLiked && styles.engageTextActive,
            ]}
          >
            {post.likeCount ?? 0}
          </Text>
        </TouchableOpacity>

        <TouchableOpacity
          activeOpacity={0.75}
          onPress={() => {
            hapticLight();
            onPressComments?.(post);
          }}
          style={styles.engageBtn}
        >
          <MessageSquare
            size={16}
            color={COLORS.textSecondary}
            strokeWidth={1.8}
          />
          <Text style={styles.engageText}>{post.commentCount ?? 0}</Text>
        </TouchableOpacity>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: SPACING.base,
    marginBottom: SPACING.md,
  },
  headerRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    marginBottom: 10,
  },
  authorTapArea: {
    flex: 1,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  avatar: {
    width: 40,
    height: 40,
    borderRadius: RADII.pill,
  },
  avatarFallback: {
    width: 40,
    height: 40,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
  },
  avatarText: {
    fontSize: 15,
    fontWeight: "800",
    color: COLORS.brandPrimary,
  },
  authorMeta: { flex: 1 },
  authorName: {
    fontSize: 15,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  subRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    marginTop: 1,
  },
  timeText: { fontSize: 12, color: COLORS.textSecondary },
  dotMeta: { fontSize: 12, fontWeight: "600", color: COLORS.textSecondary },
  ownerActions: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  smallActionBtn: {
    width: 30,
    height: 30,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
    alignItems: "center",
    justifyContent: "center",
  },
  headline: {
    fontSize: 16,
    fontWeight: "700",
    color: COLORS.textPrimary,
    marginBottom: 4,
  },
  body: {
    fontSize: 14,
    lineHeight: 20,
    color: COLORS.textPrimary,
  },
  tagsRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
    marginTop: 10,
  },
  tagPill: {
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: RADII.pill,
  },
  tagText: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  singlePhotoWrap: {
    marginTop: 12,
    borderRadius: RADII.input,
    overflow: "hidden",
    height: 220,
    backgroundColor: COLORS.bgPrimary,
  },
  singlePhoto: { width: "100%", height: "100%" },
  doublePhotoGrid: {
    flexDirection: "row",
    gap: 8,
    marginTop: 12,
  },
  doublePhotoWrap: {
    flex: 1,
    height: 170,
    borderRadius: RADII.input,
    overflow: "hidden",
    backgroundColor: COLORS.bgPrimary,
  },
  doublePhoto: { width: "100%", height: "100%" },
  footerRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 14,
    marginTop: 12,
    paddingTop: 10,
    borderTopWidth: 1,
    borderTopColor: "rgba(17,17,17,0.06)",
  },
  engageBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    paddingVertical: 2,
    paddingHorizontal: 4,
  },
  engageText: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  engageTextActive: {
    color: COLORS.brandPrimary,
  },
});
