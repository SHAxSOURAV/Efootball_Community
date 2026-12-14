import { ComponentRef, forwardRef, ReactNode, useState } from "react";
import {
  StyleSheet,
  Text,
  TextInput,
  TextInputProps,
  TouchableOpacity,
  View,
} from "react-native";
import { Eye, EyeOff } from "lucide-react-native";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { hapticSelection } from "@/utils/haptics";

interface AuthInputProps extends TextInputProps {
  label?: string;
  error?: string | null;
  isPassword?: boolean;
  rightAccessory?: ReactNode;
}

export const AuthInput = forwardRef<ComponentRef<typeof TextInput>, AuthInputProps>(function AuthInput(
  {
    label,
    error,
    isPassword = false,
    rightAccessory,
    style,
    onFocus,
    onBlur,
    ...rest
  },
  ref
) {
  const [focused, setFocused] = useState(false);
  const [hidden, setHidden] = useState(isPassword);

  return (
    <View style={styles.wrapper}>
      {label ? <Text style={styles.label}>{label}</Text> : null}
      <View
        style={[
          styles.inputBox,
          focused && styles.focusedBox,
          Boolean(error) && styles.errorBox,
        ]}
      >
        <TextInput
          ref={ref}
          placeholderTextColor={COLORS.textSecondary}
          {...rest}
          secureTextEntry={hidden}
          onFocus={(e) => {
            setFocused(true);
            onFocus?.(e);
          }}
          onBlur={(e) => {
            setFocused(false);
            onBlur?.(e);
          }}
          style={[styles.input, style]}
        />
        {isPassword ? (
          <TouchableOpacity
            onPress={() => {
              hapticSelection();
              setHidden((prev) => !prev);
            }}
            hitSlop={10}
            accessibilityLabel={hidden ? "Show password" : "Hide password"}
            style={styles.eyeButton}
          >
            {hidden ? (
              <Eye size={20} color={COLORS.textSecondary} strokeWidth={1.75} />
            ) : (
              <EyeOff size={20} color={COLORS.textPrimary} strokeWidth={1.75} />
            )}
          </TouchableOpacity>
        ) : (
          rightAccessory ?? null
        )}
      </View>
      {error ? <Text style={styles.errorText}>{error}</Text> : null}
    </View>
  );
});

const styles = StyleSheet.create({
  wrapper: {
    marginBottom: SPACING.base,
  },
  label: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textPrimary,
    marginBottom: 6,
  },
  inputBox: {
    height: 54,
    borderRadius: RADII.input,
    backgroundColor: COLORS.bgSurface,
    paddingHorizontal: SPACING.base,
    flexDirection: "row",
    alignItems: "center",
    borderWidth: 1.5,
    borderColor: "transparent",
  },
  focusedBox: {
    borderColor: COLORS.textPrimary,
  },
  errorBox: {
    borderColor: COLORS.brandPrimary,
  },
  input: {
    flex: 1,
    fontSize: 15,
    color: COLORS.textPrimary,
    paddingVertical: 0,
  },
  eyeButton: {
    minWidth: 36,
    minHeight: 36,
    alignItems: "center",
    justifyContent: "center",
  },
  errorText: {
    marginTop: 6,
    fontSize: 12,
    color: COLORS.brandPrimary,
    fontWeight: "500",
  },
});
