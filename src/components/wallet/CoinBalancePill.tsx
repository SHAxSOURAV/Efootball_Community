import { StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { Plus } from "lucide-react-native";
import { SparksLogo } from "@/components/wallet/SparksLogo";
import { COLORS, RADII } from "@/theme/tokens";

interface CoinBalancePillProps {
  balance?: number;
  loading?: boolean;
  onPress: () => void;
}

export function CoinBalancePill({
  balance = 0,
  loading = false,
  onPress,
}: CoinBalancePillProps) {
  return (
    <TouchableOpacity
      activeOpacity={0.8}
      onPress={onPress}
      style={styles.pill}
      accessibilityRole="button"
      accessibilityLabel={`Coin balance ${balance}. Tap to open wallet`}
    >
      <SparksLogo size={14} badge badgeSize={24} />
      <Text style={styles.amount}>
        {loading ? "…" : balance.toLocaleString()}
      </Text>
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
    paddingLeft: 6,
    paddingRight: 8,
    paddingVertical: 5,
    gap: 6,
  },
  amount: {
    fontSize: 13,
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
