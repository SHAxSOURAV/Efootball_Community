import { Check, ChevronRight, Clock, Copy, Plus, Trash2 } from "lucide-react-native";
import { StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { MatchRoomItem } from "@/types";
import { parseUtcDate } from "@/utils/dateTime";
import { hapticHeavy, hapticLight, hapticMedium, hapticSuccess } from "@/utils/haptics";

interface LiveRoomBannerProps {
  latestRoom: MatchRoomItem | null;
  totalActiveCount: number;
  myAuthId: string;
  nowMs: number;
  justCopiedId: string | null;
  onPressCard: () => void;
  onPressCreate: () => void;
  onCopyRoom: (room: MatchRoomItem) => void;
  onDeleteRoom: (room: MatchRoomItem) => void;
}

export function formatRoomCountdown(expiresAt: string, nowMs: number): string {
  const exp = parseUtcDate(expiresAt);
  if (!exp) return "00:00";
  const remainingSec = Math.max(0, Math.floor((exp.getTime() - nowMs) / 1000));
  const mins = Math.floor(remainingSec / 60);
  const secs = remainingSec % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function formatPlayTypeLabel(playType: MatchRoomItem["playType"]): string {
  return playType === "golden_goal" ? "Golden Goal" : "Standard";
}

export function LiveRoomBanner({
  latestRoom,
  totalActiveCount,
  myAuthId,
  nowMs,
  justCopiedId,
  onPressCard,
  onPressCreate,
  onCopyRoom,
  onDeleteRoom,
}: LiveRoomBannerProps) {
  if (!latestRoom) {
    return (
      <TouchableOpacity
        activeOpacity={0.88}
        onPress={() => {
          hapticMedium();
          onPressCreate();
        }}
        style={styles.emptyCard}
      >
        <View style={styles.emptyLeft}>
          <View style={styles.idleDot} />
          <Text style={styles.emptyTitle} numberOfLines={1}>
            No live match room
          </Text>
        </View>
        <View style={styles.createPrimaryPill}>
          <Plus size={14} color={COLORS.white} strokeWidth={2.3} />
          <Text style={styles.createPrimaryText}>Create</Text>
        </View>
      </TouchableOpacity>
    );
  }

  const isOwner = Boolean(myAuthId && latestRoom.authorId === myAuthId);
  const copied = Boolean(latestRoom.isCopiedByMe || justCopiedId === latestRoom._id);
  const countdown = formatRoomCountdown(latestRoom.expiresAt, nowMs);

  return (
    <TouchableOpacity
      activeOpacity={0.92}
      onPress={() => {
        hapticLight();
        onPressCard();
      }}
      style={styles.card}
    >
      {/* Compact Row 1: Live + Timer + Mode Pills | Create + View All */}
      <View style={styles.topRow}>
        <View style={styles.liveRow}>
          <View style={styles.liveDot} />
          <Text style={styles.liveLabel}>LIVE</Text>
          <View style={styles.timerWrap}>
            <Clock size={11} color={COLORS.textSecondary} strokeWidth={2} />
            <Text style={styles.timerText}>{countdown}</Text>
          </View>
          <View style={styles.typePill}>
            <Text style={styles.typePillText}>
              {latestRoom.roomType.toUpperCase()}
            </Text>
          </View>
          <View style={styles.playPill}>
            <Text style={styles.playPillText}>
              {formatPlayTypeLabel(latestRoom.playType)}
            </Text>
          </View>
        </View>

        <View style={styles.topRightActions}>
          <TouchableOpacity
            activeOpacity={0.8}
            onPress={(e) => {
              e.stopPropagation();
              hapticMedium();
              onPressCreate();
            }}
            hitSlop={6}
            style={styles.shareSmallPill}
          >
            <Plus size={12} color={COLORS.brandPrimary} strokeWidth={2.4} />
            <Text style={styles.shareSmallText}>Create</Text>
          </TouchableOpacity>

          <View style={styles.allCountPill}>
            <Text style={styles.allCountText}>
              {totalActiveCount > 1 ? `All (${totalActiveCount})` : "All"}
            </Text>
            <ChevronRight size={12} color={COLORS.textSecondary} strokeWidth={2} />
          </View>
        </View>
      </View>

      {/* Compact Row 2: Room ID + Copy Icon | Copied Count + Owner Delete */}
      <View style={styles.bottomRow}>
        <View style={styles.idColumn}>
          <View style={styles.idCopyRow}>
            <Text style={styles.roomIdText} numberOfLines={1} selectable>
              {latestRoom.roomId}
            </Text>
            <TouchableOpacity
              activeOpacity={0.75}
              onPress={(e) => {
                e.stopPropagation();
                hapticSuccess();
                onCopyRoom(latestRoom);
              }}
              hitSlop={6}
              style={styles.copyIconBtn}
              accessibilityLabel={copied ? "Room ID copied" : "Copy room ID"}
            >
              {copied ? (
                <Check size={14} color={COLORS.textPrimary} strokeWidth={2.3} />
              ) : (
                <Copy size={14} color={COLORS.textPrimary} strokeWidth={2} />
              )}
            </TouchableOpacity>
          </View>
          <Text style={styles.hostText} numberOfLines={1}>
            by {latestRoom.author?.name || "Player"}
          </Text>
        </View>

        <View style={styles.actionGroup}>
          <View style={styles.copiedCountChip}>
            <Text style={styles.copiedCountText}>
              {latestRoom.copyCount} copied
            </Text>
          </View>

          {isOwner ? (
            <TouchableOpacity
              activeOpacity={0.8}
              onPress={(e) => {
                e.stopPropagation();
                hapticHeavy();
                onDeleteRoom(latestRoom);
              }}
              hitSlop={8}
              style={styles.deleteBtn}
              accessibilityLabel="Delete room"
            >
              <Trash2 size={14} color={COLORS.brandPrimary} strokeWidth={2} />
            </TouchableOpacity>
          ) : null}
        </View>
      </View>
    </TouchableOpacity>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    paddingHorizontal: 14,
    paddingVertical: 10,
    marginBottom: SPACING.md,
  },
  emptyCard: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    paddingHorizontal: 14,
    paddingVertical: 10,
    marginBottom: SPACING.md,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 10,
  },
  emptyLeft: {
    flex: 1,
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  idleDot: {
    width: 7,
    height: 7,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.textMutedSpec,
  },
  emptyTitle: {
    fontSize: 13,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  createPrimaryPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: COLORS.brandPrimary,
    paddingHorizontal: 12,
    minHeight: 32,
    borderRadius: RADII.pill,
  },
  createPrimaryText: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.white,
  },
  topRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 6,
  },
  liveRow: {
    flexDirection: "row",
    alignItems: "center",
    flexWrap: "wrap",
    gap: 5,
    flex: 1,
  },
  liveDot: {
    width: 7,
    height: 7,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandPrimary,
  },
  liveLabel: {
    fontSize: 10,
    fontWeight: "800",
    letterSpacing: 0.5,
    color: COLORS.brandPrimary,
  },
  timerWrap: {
    flexDirection: "row",
    alignItems: "center",
    gap: 3,
  },
  timerText: {
    fontSize: 11,
    fontWeight: "600",
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
  },
  topRightActions: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
  },
  shareSmallPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 2,
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: RADII.pill,
  },
  shareSmallText: {
    fontSize: 11,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  allCountPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 2,
    backgroundColor: COLORS.bgPrimary,
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: RADII.pill,
  },
  allCountText: {
    fontSize: 11,
    fontWeight: "600",
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
  },
  idColumn: {
    flex: 1,
    minWidth: 0,
  },
  idCopyRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  roomIdText: {
    fontSize: 18,
    fontWeight: "800",
    color: COLORS.textPrimary,
    letterSpacing: 0.5,
    fontVariant: ["tabular-nums"],
    flexShrink: 1,
  },
  copyIconBtn: {
    width: 28,
    height: 28,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
    alignItems: "center",
    justifyContent: "center",
  },
  hostText: {
    fontSize: 11,
    color: COLORS.textSecondary,
  },
  typePill: {
    backgroundColor: COLORS.bgPrimary,
    paddingHorizontal: 7,
    paddingVertical: 2,
    borderRadius: RADII.pill,
  },
  typePillText: {
    fontSize: 10,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  playPill: {
    backgroundColor: COLORS.bgPrimary,
    paddingHorizontal: 7,
    paddingVertical: 2,
    borderRadius: RADII.pill,
  },
  playPillText: {
    fontSize: 10,
    fontWeight: "700",
    color: COLORS.textSecondary,
  },
  bottomRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
    marginTop: 8,
  },
  actionGroup: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  copiedCountChip: {
    backgroundColor: COLORS.bgPrimary,
    paddingHorizontal: 10,
    minHeight: 28,
    borderRadius: RADII.pill,
    justifyContent: "center",
  },
  copiedCountText: {
    fontSize: 11,
    fontWeight: "600",
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
  },
  deleteBtn: {
    width: 32,
    height: 32,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
  },
});
