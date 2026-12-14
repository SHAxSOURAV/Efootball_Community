import { useEffect, useRef } from "react";
import {
  Animated,
  Dimensions,
  Easing,
  PanResponder,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { Trash2, X } from "lucide-react-native";
import { NotificationIcon } from "@/components/common/InAppNotificationBanner";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { NotificationItem } from "@/types";
import { formatRelativeTime } from "@/utils/dateTime";
import { hapticLight, hapticSelection } from "@/utils/haptics";

const SCREEN_WIDTH = Dimensions.get("window").width;
const SWIPE_DELETE_THRESHOLD = Math.min(115, SCREEN_WIDTH * 0.28);
const BORDER_COLOR = "#E5E7EB";

interface SwipeableNotificationRowProps {
  item: NotificationItem;
  onPress: (item: NotificationItem) => void;
  onDelete: (id: string) => void;
}

export function SwipeableNotificationRow({
  item,
  onPress,
  onDelete,
}: SwipeableNotificationRowProps) {
  const translateX = useRef(new Animated.Value(0)).current;
  const rowOpacity = useRef(new Animated.Value(1)).current;
  const thresholdHapticRef = useRef(false);
  const dismissedRef = useRef(false);
  const movedRef = useRef(false);
  const onDeleteRef = useRef(onDelete);
  onDeleteRef.current = onDelete;
  const itemIdRef = useRef(item._id);
  itemIdRef.current = item._id;

  useEffect(() => {
    translateX.setValue(0);
    rowOpacity.setValue(1);
    thresholdHapticRef.current = false;
    dismissedRef.current = false;
    movedRef.current = false;
  }, [item._id, rowOpacity, translateX]);

  const commitDeleteAnimation = (
    direction: 1 | -1,
    source: "swipe" | "button" = "swipe"
  ) => {
    if (dismissedRef.current) return;
    dismissedRef.current = true;
    if (!thresholdHapticRef.current) {
      thresholdHapticRef.current = true;
      if (source === "button") {
        hapticLight();
      } else {
        hapticSelection();
      }
    }
    Animated.parallel([
      Animated.timing(translateX, {
        toValue: direction * SCREEN_WIDTH,
        duration: 185,
        easing: Easing.out(Easing.cubic),
        useNativeDriver: true,
      }),
      Animated.timing(rowOpacity, {
        toValue: 0,
        duration: 165,
        useNativeDriver: true,
      }),
    ]).start(() => {
      onDeleteRef.current(itemIdRef.current);
    });
  };

  const panResponder = useRef(
    PanResponder.create({
      onMoveShouldSetPanResponder: (_evt, g) =>
        !dismissedRef.current &&
        Math.abs(g.dx) > 10 &&
        Math.abs(g.dx) > Math.abs(g.dy) * 1.45,
      onPanResponderTerminationRequest: () => false,
      onPanResponderGrant: () => {
        thresholdHapticRef.current = false;
        movedRef.current = false;
      },
      onPanResponderMove: (_evt, g) => {
        if (dismissedRef.current) return;
        if (Math.abs(g.dx) > 6) {
          movedRef.current = true;
        }
        translateX.setValue(g.dx);
        if (!thresholdHapticRef.current && Math.abs(g.dx) >= SWIPE_DELETE_THRESHOLD) {
          thresholdHapticRef.current = true;
          hapticSelection();
        } else if (
          thresholdHapticRef.current &&
          Math.abs(g.dx) < SWIPE_DELETE_THRESHOLD * 0.78
        ) {
          thresholdHapticRef.current = false;
        }
      },
      onPanResponderRelease: (_evt, g) => {
        if (dismissedRef.current) return;
        const passedDistance = Math.abs(g.dx) >= SWIPE_DELETE_THRESHOLD;
        const passedVelocity = Math.abs(g.vx) >= 0.7 && Math.abs(g.dx) >= 48;
        if (passedDistance || passedVelocity) {
          commitDeleteAnimation(g.dx >= 0 ? 1 : -1);
          return;
        }
        Animated.spring(translateX, {
          toValue: 0,
          tension: 140,
          friction: 14,
          useNativeDriver: true,
        }).start(() => {
          movedRef.current = false;
        });
      },
      onPanResponderTerminate: () => {
        if (dismissedRef.current) return;
        Animated.spring(translateX, {
          toValue: 0,
          tension: 140,
          friction: 14,
          useNativeDriver: true,
        }).start(() => {
          movedRef.current = false;
        });
      },
    })
  ).current;

  const underlayOpacity = translateX.interpolate({
    inputRange: [-SWIPE_DELETE_THRESHOLD, -12, 0, 12, SWIPE_DELETE_THRESHOLD],
    outputRange: [1, 0.45, 0, 0.45, 1],
    extrapolate: "clamp",
  });

  const actionScale = translateX.interpolate({
    inputRange: [-SWIPE_DELETE_THRESHOLD, -24, 0, 24, SWIPE_DELETE_THRESHOLD],
    outputRange: [1.05, 0.85, 0.7, 0.85, 1.05],
    extrapolate: "clamp",
  });

  const payloadType = String(item.data?.type || item.type || "system");
  const action = String(item.data?.action || "");

  return (
    <Animated.View style={[styles.outerWrap, { opacity: rowOpacity }]}>
      <Animated.View
        pointerEvents="none"
        style={[styles.deleteUnderlay, { opacity: underlayOpacity }]}
      >
        <Animated.View
          style={[styles.underlaySide, { transform: [{ scale: actionScale }] }]}
        >
          <Trash2 size={16} color={COLORS.white} strokeWidth={2.2} />
          <Text style={styles.underlayText}>Delete</Text>
        </Animated.View>
        <Animated.View
          style={[styles.underlaySide, { transform: [{ scale: actionScale }] }]}
        >
          <Text style={styles.underlayText}>Delete</Text>
          <Trash2 size={16} color={COLORS.white} strokeWidth={2.2} />
        </Animated.View>
      </Animated.View>

      <Animated.View
        {...panResponder.panHandlers}
        style={{ transform: [{ translateX }] }}
      >
        <TouchableOpacity
          activeOpacity={0.85}
          onPress={() => {
            if (dismissedRef.current || movedRef.current) return;
            onPress(item);
          }}
          style={[styles.card, !item.isRead && styles.cardUnread]}
        >
          <View style={styles.cardIcon}>
            <NotificationIcon type={payloadType} action={action} />
          </View>
          <View style={styles.cardBody}>
            <View style={styles.cardTopRow}>
              <Text style={styles.cardTitle} numberOfLines={1}>
                {item.title}
              </Text>
              {!item.isRead ? <View style={styles.unreadDot} /> : null}
            </View>
            <Text style={styles.cardMsg} numberOfLines={2}>
              {item.message}
            </Text>
            <Text style={styles.cardTime}>
              {formatRelativeTime(item.createdAt)}
            </Text>
          </View>
          <TouchableOpacity
            onPress={(e) => {
              e.stopPropagation();
              if (dismissedRef.current) return;
              commitDeleteAnimation(-1, "button");
            }}
            hitSlop={10}
            style={styles.deleteBtn}
            accessibilityLabel="Delete notification"
          >
            <X size={15} color={COLORS.textSecondary} strokeWidth={2} />
          </TouchableOpacity>
        </TouchableOpacity>
      </Animated.View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  outerWrap: {
    position: "relative",
    overflow: "hidden",
    borderRadius: RADII.sm,
  },
  deleteUnderlay: {
    ...StyleSheet.absoluteFill,
    backgroundColor: COLORS.brandPrimary,
    borderRadius: RADII.sm,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: SPACING.base,
  },
  underlaySide: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  underlayText: {
    fontSize: 12.5,
    fontWeight: "700",
    color: COLORS.white,
  },
  card: {
    flexDirection: "row",
    alignItems: "flex-start",
    padding: SPACING.sm + 4,
    borderRadius: RADII.sm,
    backgroundColor: COLORS.bgPrimary,
    borderWidth: 1,
    borderColor: BORDER_COLOR,
    gap: 10,
  },
  cardUnread: {
    borderColor: COLORS.brandPrimary,
    backgroundColor: COLORS.brandTint,
  },
  cardIcon: {
    width: 34,
    height: 34,
    borderRadius: RADII.sm,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
    marginTop: 2,
  },
  cardBody: {
    flex: 1,
    gap: 3,
  },
  cardTopRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  cardTitle: {
    flex: 1,
    fontSize: 13.5,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  unreadDot: {
    width: 7,
    height: 7,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandPrimary,
  },
  cardMsg: {
    fontSize: 12.5,
    lineHeight: 17,
    color: COLORS.textSecondary,
  },
  cardTime: {
    fontSize: 11,
    color: COLORS.textSecondary,
    marginTop: 2,
  },
  deleteBtn: {
    padding: 4,
  },
});
