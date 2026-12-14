import { StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { Plus } from "lucide-react-native";
import { CoinLogo } from "@/components/wallet/CoinLogo";
import { SparksLogo } from "@/components/wallet/SparksLogo";
import { COLORS, RADII } from "@/theme/tokens";

interface CoinBalancePillProps {
  coinBalance?: number;
  sparksBalance?: number;
  loading?: boolean;
  onPress: () => void;
}

export function CoinBalancePill({
  coinBalance = 0,
  sparksBalance = 0,
  loading = false,
  onPress,
}: CoinBalancePillProps) {
  return (
    <TouchableOpacity
      activeOpacity={0.8}
      onPress={onPress}
      style={styles.pill}
      accessibilityRole="button"
      accessibilityLabel={`COIN ${coinBalance}, Sparks ${sparksBalance}. Tap to open wallet`}
    >
      <View style={styles.segment}>
        <CoinLogo size={12} badge badgeSize={20} />
        <Text style={styles.amount}>
          {loading ? "…" : coinBalance.toLocaleString()}
        </Text>
      </View>

      <View style={styles.sep} />

      <View style={styles.segment}>
        <SparksLogo size={12} badge badgeSize={20} badgeColor={COLORS.bgPrimary} />
        <Text style={styles.amount}>
          {loading ? "…" : sparksBalance.toLocaleString()}
        </Text>
      </View>

      <View style={styles.plusWrap}>
        <Plus size={12} color={COLORS.textPrimary} strokeWidth={2.4} />
      </View>
    </TouchableOpacity>
  );
}

const styles = StyleSheet.create({
  pill: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.pill,
    paddingLeft: 5,
    paddingRight: 7,
    paddingVertical: 5,
    gap: 6,
  },
  segment: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
  },
  sep: {
    width: 1,
    height: 12,
    backgroundColor: COLORS.textMutedSpec,
    opacity: 0.35,
  },
  amount: {
    fontSize: 12.5,
    fontWeight: "800",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  plusWrap: {
    width: 18,
    height: 18,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
    alignItems: "center",
    justifyContent: "center",
    marginLeft: 1,
  },
});
