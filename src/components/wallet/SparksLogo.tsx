import { StyleProp, StyleSheet, View, ViewStyle } from "react-native";
import { Zap } from "lucide-react-native";
import { COLORS, RADII } from "@/theme/tokens";

interface SparksLogoProps {
  size?: number;
  color?: string;
  badge?: boolean;
  badgeSize?: number;
  badgeColor?: string;
  style?: StyleProp<ViewStyle>;
}

/**
 * Shared Sparks (free/reward) currency logo matching UI_DESIGN_SYSTEM.md.
 */
export function SparksLogo({
  size = 14,
  color = COLORS.textPrimary,
  badge = false,
  badgeSize,
  badgeColor = COLORS.bgSurface,
  style,
}: SparksLogoProps) {
  if (!badge) {
    return (
      <View style={[styles.inlineWrap, style]}>
        <Zap size={size} color={color} strokeWidth={2.2} />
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
      <Zap size={size} color={color} strokeWidth={2.1} />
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
