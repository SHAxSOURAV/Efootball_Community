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
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import {
  Bell,
  Download,
  Gift,
  Heart,
  Megaphone,
  MessageCircle,
  Radio,
  ShieldAlert,
  Sparkles,
  Star,
  Store,
  UserPlus,
  Wallet,
  X,
} from "lucide-react-native";
import { useInAppAlertStore } from "@/store/inAppAlertStore";
import { useUpdateStore } from "@/store/updateStore";
import { useWalletModalStore } from "@/store/walletModalStore";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { hapticLight, hapticSelection } from "@/utils/haptics";

const AUTO_DISMISS_MS = 4200;
const BANNER_SWIPE_X_THRESHOLD = 72;
const BANNER_SWIPE_Y_THRESHOLD = -26;
const SCREEN_WIDTH = Dimensions.get("window").width;

export function navigateFromNotificationData(
  data: Record<string, unknown> | undefined,
  router: ReturnType<typeof useRouter>,
  options?: { fromInbox?: boolean; skipHaptic?: boolean }
): void {
  if (!options?.skipHaptic) {
    hapticLight();
  }
  const type = String(data?.type || "");
  if (type === "chat" && data?.chatId) {
    router.push({
      pathname: "/chat/[id]",
      params: { id: String(data.chatId) },
    });
    return;
  }
  if (
    (type === "marketplace_chat" ||
      type === "marketplace_escalation" ||
      type === "marketplace_dispute") &&
    data?.threadId
  ) {
    router.push({
      pathname: "/marketplace/chat/[id]",
      params: { id: String(data.threadId) },
    });
    return;
  }
  if (type === "marketplace_review") {
    router.push("/(tabs)/market");
    return;
  }
  if (type === "announcement") {
    router.push("/announcements");
    return;
  }
  if (type === "feedback") {
    router.push("/feedback");
    return;
  }
  if (type === "app_update") {
    useUpdateStore.getState().openManual();
    return;
  }
  if (type === "wallet" || type === "coin_topup") {
    const action = String(data?.action || "");
    useWalletModalStore
      .getState()
      .openWallet(
        action === "topup_approved" || action === "topup_rejected"
          ? "topup"
          : "history"
      );
    return;
  }
  if (type === "coin_withdraw") {
    useWalletModalStore.getState().openWallet("withdraw");
    return;
  }
  if (type === "giveaway" || type.startsWith("giveaway_")) {
    router.push("/(tabs)/giveaway");
    return;
  }
  if (type === "daily_bonus" || type === "referral_reward") {
    router.push("/(tabs)/giveaway");
    return;
  }
  if (type === "room" || type === "post") {
    router.push("/(tabs)");
    return;
  }
  if (type === "social") {
    const action = String(data?.action || "");
    router.push(action === "follow" ? "/profile/followers" : "/(tabs)/profile");
    return;
  }
  if (type === "security" || type === "moderation" || type === "account") {
    router.push(options?.fromInbox ? "/(tabs)/profile" : "/notifications");
  }
}

export function NotificationIcon({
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
  if (type === "security" || type === "moderation") {
    return <ShieldAlert size={18} color={COLORS.brandPrimary} strokeWidth={2} />;
  }
  if (type === "wallet" || type === "coin_topup" || type === "coin_withdraw" || type === "payment") {
    return <Wallet size={18} color={COLORS.brandPrimary} strokeWidth={2} />;
  }
  if (type === "daily_bonus" || type === "referral_reward" || type === "reward") {
    return <Sparkles size={18} color={COLORS.brandPrimary} strokeWidth={2} />;
  }
  if (type === "app_update") {
    return <Download size={18} color={COLORS.brandPrimary} strokeWidth={2} />;
  }
  if (type === "announcement") {
    return <Megaphone size={18} color={COLORS.brandPrimary} strokeWidth={2} />;
  }
  if (type === "marketplace_review") {
    return <Star size={18} color={COLORS.brandPrimary} strokeWidth={2} />;
  }
  if (
    type === "marketplace" ||
    type === "marketplace_chat" ||
    type === "marketplace_escalation" ||
    type === "marketplace_dispute"
  ) {
    return <Store size={18} color={COLORS.brandPrimary} strokeWidth={2} />;
  }
  if (type === "giveaway" || type.startsWith("giveaway_")) {
    return <Gift size={18} color={COLORS.brandPrimary} strokeWidth={2} />;
  }
  return <Bell size={18} color={COLORS.brandPrimary} strokeWidth={2} />;
}

function AlertIcon(props: { type: string; action?: string }) {
  return <NotificationIcon {...props} />;
}

export function InAppNotificationBanner() {
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const current = useInAppAlertStore((s) => s.current);
  const dismissAlert = useInAppAlertStore((s) => s.dismissAlert);

  const translateX = useRef(new Animated.Value(0)).current;
  const translateY = useRef(new Animated.Value(-140)).current;
  const opacity = useRef(new Animated.Value(0)).current;
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const closingRef = useRef(false);

  const animateOut = (
    direction: "up" | "left" | "right" = "up",
    onDone?: () => void
  ) => {
    if (closingRef.current) return;
    closingRef.current = true;
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    const exitAnims =
      direction === "up"
        ? [
            Animated.timing(translateY, {
              toValue: -140,
              duration: 200,
              easing: Easing.in(Easing.cubic),
              useNativeDriver: true,
            }),
            Animated.timing(opacity, {
              toValue: 0,
              duration: 180,
              useNativeDriver: true,
            }),
          ]
        : [
            Animated.timing(translateX, {
              toValue: direction === "right" ? SCREEN_WIDTH : -SCREEN_WIDTH,
              duration: 185,
              easing: Easing.out(Easing.cubic),
              useNativeDriver: true,
            }),
            Animated.timing(opacity, {
              toValue: 0,
              duration: 165,
              useNativeDriver: true,
            }),
          ];

    Animated.parallel(exitAnims).start(() => {
      dismissAlert();
      onDone?.();
    });
  };

  const panResponder = useRef(
    PanResponder.create({
      onMoveShouldSetPanResponder: (_evt, g) =>
        !closingRef.current &&
        (Math.abs(g.dx) > 10 || (g.dy < -8 && Math.abs(g.dy) > Math.abs(g.dx))),
      onPanResponderGrant: () => {
        if (timerRef.current) {
          clearTimeout(timerRef.current);
          timerRef.current = null;
        }
      },
      onPanResponderMove: (_evt, g) => {
        if (closingRef.current) return;
        if (Math.abs(g.dx) >= Math.abs(g.dy)) {
          translateX.setValue(g.dx);
        } else if (g.dy < 0) {
          translateY.setValue(g.dy);
        }
      },
      onPanResponderRelease: (_evt, g) => {
        if (closingRef.current) return;
        if (
          Math.abs(g.dx) >= BANNER_SWIPE_X_THRESHOLD ||
          (Math.abs(g.vx) >= 0.65 && Math.abs(g.dx) >= 36)
        ) {
          hapticSelection();
          animateOut(g.dx >= 0 ? "right" : "left");
          return;
        }
        if (g.dy <= BANNER_SWIPE_Y_THRESHOLD || g.vy <= -0.65) {
          hapticSelection();
          animateOut("up");
          return;
        }
        Animated.spring(translateX, {
          toValue: 0,
          tension: 140,
          friction: 14,
          useNativeDriver: true,
        }).start();
        Animated.spring(translateY, {
          toValue: 0,
          tension: 140,
          friction: 14,
          useNativeDriver: true,
        }).start();
        timerRef.current = setTimeout(() => {
          animateOut("up");
        }, AUTO_DISMISS_MS);
      },
      onPanResponderTerminate: () => {
        if (closingRef.current) return;
        Animated.spring(translateX, {
          toValue: 0,
          tension: 140,
          friction: 14,
          useNativeDriver: true,
        }).start();
        Animated.spring(translateY, {
          toValue: 0,
          tension: 140,
          friction: 14,
          useNativeDriver: true,
        }).start();
      },
    })
  ).current;

  useEffect(() => {
    if (!current) return;

    closingRef.current = false;
    translateX.setValue(0);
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
      animateOut("up");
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
      {...panResponder.panHandlers}
      style={[
        styles.wrapper,
        {
          top: Math.max(insets.top, 10) + 6,
          opacity,
          transform: [{ translateX }, { translateY }],
        },
      ]}
    >
      <TouchableOpacity
        activeOpacity={0.92}
        onPress={() => {
          if (closingRef.current) return;
          hapticLight();
          const payloadData = current.data;
          animateOut("up", () => {
            navigateFromNotificationData(payloadData, router, {
              skipHaptic: true,
            });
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
            if (closingRef.current) return;
            hapticLight();
            animateOut("up");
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
