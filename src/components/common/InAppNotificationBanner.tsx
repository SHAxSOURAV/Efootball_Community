import { useEffect, useRef } from "react";
import {
  Animated,
  Easing,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import {
  Bell,
  Gift,
  Heart,
  MessageCircle,
  Radio,
  ShieldAlert,
  UserPlus,
  X,
} from "lucide-react-native";
import { useInAppAlertStore } from "@/store/inAppAlertStore";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { hapticLight } from "@/utils/haptics";

const AUTO_DISMISS_MS = 4200;

export function navigateFromNotificationData(
  data: Record<string, unknown> | undefined,
  router: ReturnType<typeof useRouter>
): void {
  hapticLight();
  const type = String(data?.type || "");
  if (type === "chat" && data?.chatId) {
    router.push({
      pathname: "/chat/[id]",
      params: { id: String(data.chatId) },
    });
    return;
  }
  if (type === "room") {
    router.push("/(tabs)");
    return;
  }
  if (type === "social" && data?.action === "follow") {
    router.push("/profile/followers");
    return;
  }
  if (type === "post") {
    router.push("/(tabs)");
    return;
  }
  if (type === "announcement") {
    router.push("/announcements");
    return;
  }
  if (type === "giveaway" || type.startsWith("giveaway_")) {
    router.push("/(tabs)/giveaway");
  }
}

function AlertIcon({
  type,
  action,
}: {
  type: string;
  action?: string;
}) {
  if (type === "chat") {
    return <MessageCircle size={18} color={COLORS.brandPrimary} strokeWidth={2} />;
  }
  if (type === "room") {
    return <Radio size={18} color={COLORS.brandPrimary} strokeWidth={2} />;
  }
  if (type === "social" && action === "follow") {
    return <UserPlus size={18} color={COLORS.brandPrimary} strokeWidth={2} />;
  }
  if (type === "post" && action === "like") {
    return <Heart size={18} color={COLORS.brandPrimary} strokeWidth={2} />;
  }
  if (type === "post") {
    return <MessageCircle size={18} color={COLORS.brandPrimary} strokeWidth={2} />;
  }
  if (type === "security") {
    return <ShieldAlert size={18} color={COLORS.brandPrimary} strokeWidth={2} />;
  }
  if (type === "giveaway" || type.startsWith("giveaway_")) {
    return <Gift size={18} color={COLORS.brandPrimary} strokeWidth={2} />;
  }
  return <Bell size={18} color={COLORS.brandPrimary} strokeWidth={2} />;
}

export function InAppNotificationBanner() {
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const current = useInAppAlertStore((s) => s.current);
  const dismissAlert = useInAppAlertStore((s) => s.dismissAlert);

  const translateY = useRef(new Animated.Value(-140)).current;
  const opacity = useRef(new Animated.Value(0)).current;
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const animateOut = (onDone?: () => void) => {
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    Animated.parallel([
      Animated.timing(translateY, {
        toValue: -140,
        duration: 210,
        easing: Easing.in(Easing.cubic),
        useNativeDriver: true,
      }),
      Animated.timing(opacity, {
        toValue: 0,
        duration: 180,
        useNativeDriver: true,
      }),
    ]).start(() => {
      dismissAlert();
      onDone?.();
    });
  };

  useEffect(() => {
    if (!current) return;

    translateY.setValue(-140);
    opacity.setValue(0);

    Animated.parallel([
      Animated.spring(translateY, {
        toValue: 0,
        tension: 65,
        friction: 10,
        useNativeDriver: true,
      }),
      Animated.timing(opacity, {
        toValue: 1,
        duration: 200,
        useNativeDriver: true,
      }),
    ]).start();

    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => {
      animateOut();
    }, AUTO_DISMISS_MS);

    return () => {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };
  }, [current?.id]);

  if (!current) return null;

  const action = String(current.data?.action || "");

  return (
    <Animated.View
      pointerEvents="box-none"
      style={[
        styles.wrapper,
        {
          top: Math.max(insets.top, 10) + 6,
          opacity,
          transform: [{ translateY }],
        },
      ]}
    >
      <TouchableOpacity
        activeOpacity={0.92}
        onPress={() => {
          const payloadData = current.data;
          animateOut(() => {
            navigateFromNotificationData(payloadData, router);
          });
        }}
        style={styles.card}
      >
        <View style={styles.iconCircle}>
          <AlertIcon type={current.type} action={action} />
        </View>

        <View style={styles.textWrap}>
          <Text style={styles.title} numberOfLines={1}>
            {current.title}
          </Text>
          <Text style={styles.message} numberOfLines={2}>
            {current.message}
          </Text>
        </View>

        <TouchableOpacity
          activeOpacity={0.75}
          onPress={(e) => {
            e.stopPropagation();
            animateOut();
          }}
          hitSlop={10}
          style={styles.closeBtn}
          accessibilityLabel="Dismiss notification"
        >
          <X size={15} color={COLORS.textSecondary} strokeWidth={2} />
        </TouchableOpacity>
      </TouchableOpacity>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  wrapper: {
    position: "absolute",
    left: SPACING.lg,
    right: SPACING.lg,
    zIndex: 9999,
  },
  card: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    backgroundColor: COLORS.bgPrimary,
    borderRadius: RADII.lg,
    paddingHorizontal: 14,
    paddingVertical: 12,
    borderWidth: 1,
    borderColor: "rgba(17, 17, 17, 0.06)",
    shadowColor: COLORS.textPrimary,
    shadowOffset: { width: 0, height: 10 },
    shadowOpacity: 0.1,
    shadowRadius: 18,
    elevation: 10,
  },
  iconCircle: {
    width: 38,
    height: 38,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
  },
  textWrap: {
    flex: 1,
    minWidth: 0,
  },
  title: {
    fontSize: 14,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  message: {
    fontSize: 12,
    lineHeight: 16,
    color: COLORS.textSecondary,
    marginTop: 2,
  },
  closeBtn: {
    width: 28,
    height: 28,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
});
