import { StyleProp, StyleSheet, View, ViewStyle } from "react-native";
import { Coins } from "lucide-react-native";
import { COLORS, RADII } from "@/theme/tokens";

interface CoinLogoProps {
  size?: number;
  color?: string;
  badge?: boolean;
  badgeSize?: number;
  badgeColor?: string;
  style?: StyleProp<ViewStyle>;
}

/**
 * Shared COIN (paid/withdrawable) currency logo matching UI_DESIGN_SYSTEM.md.
 */
export function CoinLogo({
  size = 14,
  color = COLORS.brandPrimary,
  badge = false,
  badgeSize,
  badgeColor = COLORS.brandTint,
  style,
}: CoinLogoProps) {
  if (!badge) {
    return (
      <View style={[styles.inlineWrap, style]}>
        <Coins size={size} color={color} strokeWidth={2.2} />
      </View>
    );
  }

  const resolvedBadgeSize = badgeSize ?? Math.round(size * 1.72);
  return (
    <View
      style={[
        styles.badge,
        {
          width: resolvedBadgeSize,
          height: resolvedBadgeSize,
          backgroundColor: badgeColor,
        },
        style,
      ]}
    >
      <Coins size={size} color={color} strokeWidth={2.1} />
    </View>
  );
}

const styles = StyleSheet.create({
  inlineWrap: {
    alignItems: "center",
    justifyContent: "center",
  },
  badge: {
    borderRadius: RADII.pill,
    alignItems: "center",
    justifyContent: "center",
  },
});
