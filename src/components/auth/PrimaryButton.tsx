import {
  ActivityIndicator,
  StyleSheet,
  Text,
  TouchableOpacity,
  ViewStyle,
} from "react-native";
import { COLORS, RADII } from "@/theme/tokens";
import { hapticMedium } from "@/utils/haptics";

interface PrimaryButtonProps {
  title: string;
  onPress: () => void;
  disabled?: boolean;
  loading?: boolean;
  variant?: "primary" | "secondary";
  style?: ViewStyle;
}

export function PrimaryButton({
  title,
  onPress,
  disabled = false,
  loading = false,
  variant = "primary",
  style,
}: PrimaryButtonProps) {
  const isDisabled = disabled || loading;
  const isSecondary = variant === "secondary";

  return (
    <TouchableOpacity
      activeOpacity={0.85}
      disabled={isDisabled}
      onPress={() => {
        hapticMedium();
        onPress();
      }}
      style={[
        styles.button,
        isSecondary ? styles.secondaryButton : styles.primaryButton,
        isDisabled && !isSecondary && styles.disabledButton,
        style,
      ]}
    >
      {loading ? (
        <ActivityIndicator
          size="small"
          color={isSecondary ? COLORS.textPrimary : COLORS.white}
        />
      ) : (
        <Text
          style={[
            styles.text,
            isSecondary ? styles.secondaryText : styles.primaryText,
            isDisabled && !isSecondary && styles.disabledText,
          ]}
        >
          {title}
        </Text>
      )}
    </TouchableOpacity>
  );
}

const styles = StyleSheet.create({
  button: {
    height: 54,
    borderRadius: RADII.pill,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 24,
  },
  primaryButton: {
    backgroundColor: COLORS.brandPrimary,
  },
  secondaryButton: {
    backgroundColor: COLORS.bgSurface,
  },
  disabledButton: {
    backgroundColor: COLORS.bgSurface,
  },
  text: {
    fontSize: 15,
    fontWeight: "700",
  },
  primaryText: {
    color: COLORS.white,
  },
  secondaryText: {
    color: COLORS.textPrimary,
  },
  disabledText: {
    color: COLORS.textMutedSpec,
  },
});
