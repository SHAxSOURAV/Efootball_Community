import { StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { useRouter } from "expo-router";
import {
  ChevronRight,
  Heart,
  MessageSquare,
  Newspaper,
  UserCheck,
  Users,
} from "lucide-react-native";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { ActivitySummaryData } from "@/types";
import { hapticLight } from "@/utils/haptics";

interface ActivityRowItem {
  key: string;
  label: string;
  countKey: keyof ActivitySummaryData;
  route:
    | "/profile/posts"
    | "/profile/following"
    | "/profile/followers"
    | "/profile/liked-posts"
    | "/profile/commented-posts";
  Icon: typeof Newspaper;
}

const ACTIVITY_ROWS: ActivityRowItem[] = [
  {
    key: "posts",
    label: "Posts",
    countKey: "postsCount",
    route: "/profile/posts",
    Icon: Newspaper,
  },
  {
    key: "following",
    label: "Following",
    countKey: "followingCount",
    route: "/profile/following",
    Icon: UserCheck,
  },
  {
    key: "followers",
    label: "Followers",
    countKey: "followersCount",
    route: "/profile/followers",
    Icon: Users,
  },
  {
    key: "liked",
    label: "Liked Posts",
    countKey: "likedPostsCount",
    route: "/profile/liked-posts",
    Icon: Heart,
  },
  {
    key: "commented",
    label: "Commented Posts",
    countKey: "commentedPostsCount",
    route: "/profile/commented-posts",
    Icon: MessageSquare,
  },
];

interface ProfileActivityCardProps {
  summary?: ActivitySummaryData;
  loading: boolean;
}

export function ProfileActivityCard({
  summary,
  loading,
}: ProfileActivityCardProps) {
  const router = useRouter();

  return (
    <View style={styles.surfaceGroup}>
      {ACTIVITY_ROWS.map(({ key, label, countKey, route, Icon }) => {
        const count = summary?.[countKey] ?? 0;
        return (
          <TouchableOpacity
            key={key}
            style={styles.row}
            activeOpacity={0.75}
            onPress={() => {
              hapticLight();
              router.push(route);
            }}
            accessibilityRole="button"
            accessibilityLabel={label}
          >
            <View style={styles.rowLeft}>
              <View style={styles.iconCircle}>
                <Icon
                  size={17}
                  color={COLORS.textPrimary}
                  strokeWidth={1.75}
                />
              </View>
              <Text style={styles.rowTitle}>{label}</Text>
            </View>

            <View style={styles.rowRight}>
              {loading && !summary ? (
                <View style={styles.countSkeleton} />
              ) : (
                <View style={styles.countPill}>
                  <Text style={styles.countText}>{count}</Text>
                </View>
              )}
              <ChevronRight
                size={18}
                color={COLORS.textMutedSpec}
                strokeWidth={1.75}
              />
            </View>
          </TouchableOpacity>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  surfaceGroup: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    paddingVertical: SPACING.xs,
    marginBottom: SPACING.xl,
  },
  row: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    minHeight: 52,
    paddingHorizontal: SPACING.base,
    paddingVertical: 10,
  },
  rowLeft: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.md,
    flex: 1,
  },
  iconCircle: {
    width: 36,
    height: 36,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
    alignItems: "center",
    justifyContent: "center",
  },
  rowTitle: {
    fontSize: 15,
    fontWeight: "600",
    color: COLORS.textPrimary,
  },
  rowRight: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.sm,
  },
  countPill: {
    backgroundColor: COLORS.bgPrimary,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: RADII.pill,
    minWidth: 32,
    alignItems: "center",
  },
  countText: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
  },
  countSkeleton: {
    width: 32,
    height: 24,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
    opacity: 0.6,
  },
});
