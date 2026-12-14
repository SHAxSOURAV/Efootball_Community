import { StyleSheet, Text, TouchableOpacity, View } from "react-native";
import {
  ArrowLeft,
  CalendarCheck,
  ChevronRight,
  Heart,
  MessageSquare,
  PenLine,
  Users,
} from "lucide-react-native";
import { SparksLogo } from "@/components/wallet/SparksLogo";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { SparksEarningGuide, SparksEarningMethod } from "@/types";
import { hapticLight } from "@/utils/haptics";

interface SparksEarnGuidePanelProps {
  guide?: SparksEarningGuide;
  sparksPerCoin: number;
  onBack: () => void;
  onNavigate: (route: string) => void;
}

function renderMethodIcon(id: string) {
  const color = COLORS.textPrimary;
  switch (id) {
    case "daily_bonus":
      return <CalendarCheck size={16} color={color} strokeWidth={2} />;
    case "referral":
      return <Users size={16} color={color} strokeWidth={2} />;
    case "promo_post":
      return <PenLine size={16} color={color} strokeWidth={2} />;
    case "promo_comment":
    case "promo_comment_received":
      return <MessageSquare size={16} color={color} strokeWidth={2} />;
    case "promo_like_received":
      return <Heart size={16} color={color} strokeWidth={2} />;
    default:
      return <SparksLogo size={16} />;
  }
}

export function SparksEarnGuidePanel({
  guide,
  sparksPerCoin,
  onBack,
  onNavigate,
}: SparksEarnGuidePanelProps) {
  const methods = guide?.methods ?? [];
  const dailyPromoCap = guide?.dailyPromoCapSparks ?? 0;

  return (
    <View style={styles.container}>
      <View style={styles.headerCard}>
        <View style={styles.headerTopRow}>
          <TouchableOpacity
            onPress={() => {
              hapticLight();
              onBack();
            }}
            hitSlop={8}
            style={styles.backBtn}
            accessibilityLabel="Back to wallet"
          >
            <ArrowLeft size={16} color={COLORS.textPrimary} strokeWidth={2.2} />
          </TouchableOpacity>
          <View style={styles.titleRow}>
            <SparksLogo size={16} />
            <Text style={styles.title}>How to Earn Free Sparks</Text>
          </View>
        </View>
        <Text style={styles.subtitle}>
          Active ways right now. 1 COIN = {sparksPerCoin} Sparks value for giveaways and rewards.
          {dailyPromoCap > 0
            ? ` Feed promo cap: ${dailyPromoCap} Sparks/day.`
            : ""}
        </Text>
      </View>

      {methods.length === 0 ? (
        <View style={styles.emptyCard}>
          <Text style={styles.emptyTitle}>No Active Campaigns</Text>
          <Text style={styles.emptyBody}>
            Free Sparks earning methods are currently paused by admin. Check back later.
          </Text>
        </View>
      ) : (
        <View style={styles.list}>
          {methods.map((item: SparksEarningMethod) => (
            <TouchableOpacity
              key={item.id}
              activeOpacity={0.8}
              onPress={() => {
                hapticLight();
                onNavigate(item.route);
              }}
              style={styles.methodCard}
            >
              <View style={styles.iconBox}>{renderMethodIcon(item.id)}</View>
              <View style={styles.methodBody}>
                <View style={styles.methodTopRow}>
                  <Text style={styles.methodTitle} numberOfLines={1}>
                    {item.title}
                  </Text>
                  <View style={styles.rewardPill}>
                    <Text style={styles.rewardPillText}>{item.badge}</Text>
                  </View>
                </View>
                <Text style={styles.methodDesc}>{item.description}</Text>
              </View>
              <View style={styles.actionWrap}>
                <Text style={styles.actionText}>{item.actionLabel}</Text>
                <ChevronRight size={13} color={COLORS.brandPrimary} strokeWidth={2.3} />
              </View>
            </TouchableOpacity>
          ))}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    gap: SPACING.sm,
  },
  headerCard: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    padding: 12,
    gap: 6,
  },
  headerTopRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  backBtn: {
    width: 28,
    height: 28,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
    alignItems: "center",
    justifyContent: "center",
  },
  titleRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    flex: 1,
  },
  title: {
    fontSize: 14,
    fontWeight: "800",
    color: COLORS.textPrimary,
  },
  subtitle: {
    fontSize: 11.5,
    lineHeight: 16,
    color: COLORS.textSecondary,
  },
  emptyCard: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    padding: SPACING.md,
    gap: 4,
  },
  emptyTitle: {
    fontSize: 13,
    fontWeight: "800",
    color: COLORS.textPrimary,
  },
  emptyBody: {
    fontSize: 12,
    lineHeight: 17,
    color: COLORS.textSecondary,
  },
  list: {
    gap: 8,
  },
  methodCard: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    padding: 10,
  },
  iconBox: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
    alignItems: "center",
    justifyContent: "center",
  },
  methodBody: {
    flex: 1,
    gap: 3,
  },
  methodTopRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 6,
  },
  methodTitle: {
    fontSize: 12.5,
    fontWeight: "800",
    color: COLORS.textPrimary,
    flexShrink: 1,
  },
  rewardPill: {
    backgroundColor: COLORS.brandTint,
    borderRadius: RADII.pill,
    paddingHorizontal: 7,
    paddingVertical: 2,
  },
  rewardPillText: {
    fontSize: 10,
    fontWeight: "800",
    color: COLORS.brandPrimary,
    fontVariant: ["tabular-nums"],
  },
  methodDesc: {
    fontSize: 11,
    lineHeight: 15,
    color: COLORS.textSecondary,
  },
  actionWrap: {
    flexDirection: "row",
    alignItems: "center",
    gap: 2,
  },
  actionText: {
    fontSize: 11,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
});
