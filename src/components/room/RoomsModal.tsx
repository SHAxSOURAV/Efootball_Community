import { useEffect, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  FlatList,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { Check, Clock, Copy, Plus, Trash2, X } from "lucide-react-native";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { SwipeableBottomSheet } from "@/components/common/SwipeableBottomSheet";
import {
  formatPlayTypeLabel,
  formatRoomCountdown,
} from "@/components/room/LiveRoomBanner";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import {
  CreateRoomPayload,
  MatchRoomItem,
  PlayType,
  RoomType,
} from "@/types";
import {
  hapticError,
  hapticHeavy,
  hapticLight,
  hapticSelection,
  hapticSuccess,
  hapticWarning,
} from "@/utils/haptics";

interface RoomsModalProps {
  visible: boolean;
  initialMode: "list" | "create";
  rooms: MatchRoomItem[];
  myAuthId: string;
  nowMs: number;
  justCopiedId: string | null;
  submitting: boolean;
  onClose: () => void;
  onCreateRoom: (payload: CreateRoomPayload) => Promise<void>;
  onCopyRoom: (room: MatchRoomItem) => void;
  onDeleteRoom: (room: MatchRoomItem) => void;
}

export function RoomsModal({
  visible,
  initialMode,
  rooms,
  myAuthId,
  nowMs,
  justCopiedId,
  submitting,
  onClose,
  onCreateRoom,
  onCopyRoom,
  onDeleteRoom,
}: RoomsModalProps) {
  const [showCreate, setShowCreate] = useState(initialMode === "create");
  const [roomId, setRoomId] = useState("");
  const [roomType, setRoomType] = useState<RoomType>("1v1");
  const [playType, setPlayType] = useState<PlayType>("golden_goal");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!visible) return;
    setShowCreate(initialMode === "create");
    setRoomId("");
    setRoomType("1v1");
    setPlayType("golden_goal");
    setError(null);
  }, [visible, initialMode]);

  const myActiveRoom = rooms.find((r) => r.authorId === myAuthId) ?? null;

  const submitCreate = async () => {
    try {
      await onCreateRoom({
        roomId: roomId.trim(),
        roomType,
        playType,
      });
      setRoomId("");
      setError(null);
      setShowCreate(false);
      hapticSuccess();
    } catch (err: unknown) {
      hapticError();
      setError(
        err instanceof Error ? err.message : "Could not share match room."
      );
    }
  };

  const handleCreatePress = () => {
    const cleaned = roomId.replace(/\D/g, "");
    if (!cleaned || cleaned.length > 16) {
      hapticError();
      setError("Enter a valid numeric Room ID (1 to 16 digits).");
      return;
    }
    setError(null);

    if (myActiveRoom) {
      hapticWarning();
      Alert.alert(
        "Replace Active Room?",
        `Your previous active room (${myActiveRoom.roomId}) will be deleted if you create a new room.`,
        [
          { text: "Cancel", style: "cancel" },
          {
            text: "OK",
            style: "destructive",
            onPress: () => {
              void submitCreate();
            },
          },
        ]
      );
      return;
    }

    void submitCreate();
  };

  const header = (
    <View style={styles.header}>
      <View style={styles.headerLeft}>
        <Text style={styles.title}>
          {showCreate ? "Share Match Room" : "Live Match Rooms"}
        </Text>
        <Text style={styles.subtitle}>
          {showCreate
            ? "Visible to all players for 10 minutes"
            : `${rooms.length} active in the last 10 mins`}
        </Text>
      </View>

      <View style={styles.headerActions}>
        <TouchableOpacity
          activeOpacity={0.8}
          onPress={() => {
            hapticSelection();
            setError(null);
            setShowCreate((prev) => !prev);
          }}
          style={styles.toggleCreateBtn}
        >
          {showCreate ? (
            <Text style={styles.toggleCreateText}>All Rooms</Text>
          ) : (
            <>
              <Plus size={14} color={COLORS.brandPrimary} strokeWidth={2.3} />
              <Text style={styles.toggleCreateText}>Create</Text>
            </>
          )}
        </TouchableOpacity>

        <TouchableOpacity
          activeOpacity={0.8}
          onPress={() => {
            hapticLight();
            onClose();
          }}
          style={styles.closeBtn}
          accessibilityLabel="Close rooms sheet"
        >
          <X size={18} color={COLORS.textPrimary} strokeWidth={2} />
        </TouchableOpacity>
      </View>
    </View>
  );

  return (
    <SwipeableBottomSheet
      visible={visible}
      onClose={onClose}
      header={header}
      heightRatio={0.85}
    >
      {showCreate ? (
        <ScrollView
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
          bounces={false}
          contentContainerStyle={styles.formWrap}
        >
          <Text style={styles.fieldLabel}>eFootball Room ID (Digits only)</Text>
          <TextInput
            value={roomId}
            onChangeText={(text) => {
              setRoomId(text.replace(/\D/g, "").slice(0, 16));
              if (error) setError(null);
            }}
            placeholder="e.g. 04528190"
            placeholderTextColor={COLORS.textMutedSpec}
            keyboardType="number-pad"
            maxLength={16}
            autoFocus
            style={styles.input}
          />

          <Text style={styles.fieldLabel}>Room Type</Text>
          <View style={styles.segmentRow}>
            {(["1v1", "3v3"] as RoomType[]).map((opt) => {
              const active = roomType === opt;
              return (
                <TouchableOpacity
                  key={opt}
                  activeOpacity={0.82}
                  onPress={() => {
                    hapticSelection();
                    setRoomType(opt);
                  }}
                  style={[styles.segmentPill, active && styles.segmentActive]}
                >
                  <Text
                    style={[
                      styles.segmentText,
                      active && styles.segmentTextActive,
                    ]}
                  >
                    {opt.toUpperCase()}
                  </Text>
                </TouchableOpacity>
              );
            })}
          </View>

          <Text style={styles.fieldLabel}>Play Type</Text>
          <View style={styles.segmentRow}>
            {(
              [
                { key: "golden_goal", label: "Golden Goal" },
                { key: "standard", label: "Standard" },
              ] as Array<{ key: PlayType; label: string }>
            ).map((opt) => {
              const active = playType === opt.key;
              return (
                <TouchableOpacity
                  key={opt.key}
                  activeOpacity={0.82}
                  onPress={() => {
                    hapticSelection();
                    setPlayType(opt.key);
                  }}
                  style={[styles.segmentPill, active && styles.segmentActive]}
                >
                  <Text
                    style={[
                      styles.segmentText,
                      active && styles.segmentTextActive,
                    ]}
                  >
                    {opt.label}
                  </Text>
                </TouchableOpacity>
              );
            })}
          </View>

          {myActiveRoom ? (
            <Text style={styles.replaceHint}>
              Note: You currently have room {myActiveRoom.roomId} active.
              Creating a new room will delete it.
            </Text>
          ) : null}

          {error ? <Text style={styles.errorText}>{error}</Text> : null}

          <View style={styles.submitWrap}>
            <PrimaryButton
              title={submitting ? "Sharing..." : "Share Room ID"}
              onPress={handleCreatePress}
              loading={submitting}
            />
          </View>
        </ScrollView>
      ) : (
        <FlatList
          data={rooms}
          keyExtractor={(item) => item._id}
          showsVerticalScrollIndicator={false}
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={styles.listContent}
          renderItem={({ item }) => {
            const isOwner = Boolean(myAuthId && item.authorId === myAuthId);
            const copied = Boolean(
              item.isCopiedByMe || justCopiedId === item._id
            );
            return (
              <View style={styles.roomCard}>
                <View style={styles.roomTop}>
                  <View style={styles.roomIdWrap}>
                    <View style={styles.roomIdCopyRow}>
                      <Text style={styles.roomIdValue} selectable>
                        {item.roomId}
                      </Text>
                      <TouchableOpacity
                        activeOpacity={0.75}
                        onPress={() => {
                          hapticSuccess();
                          onCopyRoom(item);
                        }}
                        hitSlop={6}
                        style={styles.copyIconBtn}
                        accessibilityLabel={
                          copied ? "Room ID copied" : "Copy room ID"
                        }
                      >
                        {copied ? (
                          <Check
                            size={15}
                            color={COLORS.textPrimary}
                            strokeWidth={2.3}
                          />
                        ) : (
                          <Copy
                            size={15}
                            color={COLORS.textPrimary}
                            strokeWidth={2}
                          />
                        )}
                      </TouchableOpacity>
                    </View>
                    <Text style={styles.roomHost} numberOfLines={1}>
                      by {item.author?.name || "Player"}
                    </Text>
                  </View>

                  <View style={styles.timerChip}>
                    <Clock
                      size={12}
                      color={COLORS.textSecondary}
                      strokeWidth={2}
                    />
                    <Text style={styles.timerChipText}>
                      {formatRoomCountdown(item.expiresAt, nowMs)}
                    </Text>
                  </View>
                </View>

                <View style={styles.roomMetaRow}>
                  <View style={styles.badgesRow}>
                    <View style={styles.typeChip}>
                      <Text style={styles.typeChipText}>
                        {item.roomType.toUpperCase()}
                      </Text>
                    </View>
                    <View style={styles.playChip}>
                      <Text style={styles.playChipText}>
                        {formatPlayTypeLabel(item.playType)}
                      </Text>
                    </View>
                  </View>

                  <View style={styles.roomActions}>
                    <View style={styles.copiedCountChip}>
                      <Text style={styles.copiedCountText}>
                        {item.copyCount} copied
                      </Text>
                    </View>

                    {isOwner ? (
                      <TouchableOpacity
                        activeOpacity={0.8}
                        onPress={() => onDeleteRoom(item)}
                        hitSlop={8}
                        style={styles.deleteCircle}
                        accessibilityLabel="Delete room"
                      >
                        <Trash2
                          size={15}
                          color={COLORS.brandPrimary}
                          strokeWidth={2}
                        />
                      </TouchableOpacity>
                    ) : null}
                  </View>
                </View>
              </View>
            );
          }}
          ListEmptyComponent={
            <View style={styles.emptyWrap}>
              {submitting ? (
                <ActivityIndicator size="small" color={COLORS.brandPrimary} />
              ) : (
                <>
                  <Text style={styles.emptyTitle}>No active rooms</Text>
                  <Text style={styles.emptySub}>
                    Rooms expire automatically after 10 minutes.
                  </Text>
                  <TouchableOpacity
                    activeOpacity={0.85}
                    onPress={() => setShowCreate(true)}
                    style={styles.emptyCreateBtn}
                  >
                    <Plus size={15} color={COLORS.white} strokeWidth={2.2} />
                    <Text style={styles.emptyCreateText}>Create Room</Text>
                  </TouchableOpacity>
                </>
              )}
            </View>
          }
        />
      )}
    </SwipeableBottomSheet>
  );
}

const styles = StyleSheet.create({
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 10,
    paddingBottom: SPACING.md,
  },
  headerLeft: {
    flex: 1,
  },
  title: {
    fontSize: 18,
    fontWeight: "700",
    color: COLORS.textPrimary,
    letterSpacing: -0.3,
  },
  subtitle: {
    fontSize: 12,
    color: COLORS.textSecondary,
    marginTop: 2,
    fontVariant: ["tabular-nums"],
  },
  headerActions: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  toggleCreateBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 12,
    minHeight: 34,
    borderRadius: RADII.pill,
  },
  toggleCreateText: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  closeBtn: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  formWrap: {
    paddingHorizontal: SPACING.lg,
    paddingTop: SPACING.xs,
    paddingBottom: 20,
  },
  fieldLabel: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textPrimary,
    marginBottom: 8,
    marginTop: 12,
  },
  input: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.input,
    paddingHorizontal: 16,
    height: 48,
    fontSize: 18,
    fontWeight: "700",
    color: COLORS.textPrimary,
    letterSpacing: 1,
    fontVariant: ["tabular-nums"],
  },
  segmentRow: {
    flexDirection: "row",
    gap: 10,
  },
  segmentPill: {
    flex: 1,
    minHeight: 42,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 14,
  },
  segmentActive: {
    backgroundColor: COLORS.brandTint,
  },
  segmentText: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  segmentTextActive: {
    color: COLORS.brandPrimary,
    fontWeight: "700",
  },
  replaceHint: {
    fontSize: 12,
    color: COLORS.textSecondary,
    marginTop: 12,
  },
  errorText: {
    fontSize: 13,
    color: "#B91C1C",
    marginTop: 10,
    fontWeight: "600",
  },
  submitWrap: {
    marginTop: 18,
  },
  listContent: {
    paddingHorizontal: SPACING.lg,
    paddingTop: SPACING.xs,
    paddingBottom: 18,
  },
  roomCard: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: 14,
    marginBottom: 12,
  },
  roomTop: {
    flexDirection: "row",
    alignItems: "flex-start",
    justifyContent: "space-between",
    gap: 10,
  },
  roomIdWrap: {
    flex: 1,
  },
  roomIdCopyRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  roomIdValue: {
    fontSize: 19,
    fontWeight: "800",
    color: COLORS.textPrimary,
    letterSpacing: 0.5,
    fontVariant: ["tabular-nums"],
    flexShrink: 1,
  },
  copyIconBtn: {
    width: 30,
    height: 30,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
    alignItems: "center",
    justifyContent: "center",
  },
  roomHost: {
    fontSize: 12,
    color: COLORS.textSecondary,
    marginTop: 2,
  },
  timerChip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: COLORS.bgPrimary,
    paddingHorizontal: 9,
    paddingVertical: 4,
    borderRadius: RADII.pill,
  },
  timerChipText: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
  },
  roomMetaRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    flexWrap: "wrap",
    gap: 8,
    marginTop: 10,
  },
  badgesRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  typeChip: {
    backgroundColor: COLORS.bgPrimary,
    paddingHorizontal: 9,
    paddingVertical: 4,
    borderRadius: RADII.pill,
  },
  typeChipText: {
    fontSize: 11,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  playChip: {
    backgroundColor: COLORS.bgPrimary,
    paddingHorizontal: 9,
    paddingVertical: 4,
    borderRadius: RADII.pill,
  },
  playChipText: {
    fontSize: 11,
    fontWeight: "700",
    color: COLORS.textSecondary,
  },
  roomActions: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  copiedCountChip: {
    backgroundColor: COLORS.bgPrimary,
    paddingHorizontal: 10,
    minHeight: 30,
    borderRadius: RADII.pill,
    justifyContent: "center",
  },
  copiedCountText: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
  },
  deleteCircle: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
  },
  emptyWrap: {
    paddingVertical: 36,
    alignItems: "center",
  },
  emptyTitle: {
    fontSize: 15,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  emptySub: {
    fontSize: 13,
    color: COLORS.textSecondary,
    marginTop: 4,
    textAlign: "center",
  },
  emptyCreateBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    backgroundColor: COLORS.brandPrimary,
    paddingHorizontal: 16,
    minHeight: 40,
    borderRadius: RADII.pill,
    marginTop: 14,
  },
  emptyCreateText: {
    fontSize: 13,
    fontWeight: "700",
    color: COLORS.white,
  },
});
