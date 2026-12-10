import { ComponentRef, useRef } from "react";
import { StyleSheet, TextInput, View } from "react-native";
import { COLORS, RADII } from "@/theme/tokens";

interface OtpCodeInputProps {
  value: string;
  onChange: (code: string) => void;
  length?: number;
}

export function OtpCodeInput({ value, onChange, length = 6 }: OtpCodeInputProps) {
  const inputsRef = useRef<Array<ComponentRef<typeof TextInput> | null>>([]);
  const digits = Array.from({ length }, (_, idx) => value[idx] ?? "");

  const handleChangeText = (text: string, index: number) => {
    const cleaned = text.replace(/\D/g, "");

    // Handle full-code paste into any box
    if (cleaned.length > 1) {
      const next = cleaned.slice(0, length);
      onChange(next);
      const focusIdx = Math.min(next.length, length - 1);
      inputsRef.current[focusIdx]?.focus();
      return;
    }

    const chars = digits.slice();
    chars[index] = cleaned;
    const joined = chars.join("").slice(0, length);
    onChange(joined);

    if (cleaned && index < length - 1) {
      inputsRef.current[index + 1]?.focus();
    }
  };

  const handleKeyPress = (key: string, index: number) => {
    if (key === "Backspace" && !digits[index] && index > 0) {
      inputsRef.current[index - 1]?.focus();
    }
  };

  return (
    <View style={styles.row}>
      {digits.map((digit, index) => (
        <TextInput
          key={index}
          ref={(el) => {
            inputsRef.current[index] = el;
          }}
          value={digit}
          onChangeText={(txt) => handleChangeText(txt, index)}
          onKeyPress={({ nativeEvent }) => handleKeyPress(nativeEvent.key, index)}
          keyboardType="number-pad"
          textContentType="oneTimeCode"
          autoComplete="sms-otp"
          maxLength={length}
          selectTextOnFocus
          style={[styles.box, digit ? styles.filledBox : null]}
        />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: "row",
    justifyContent: "space-between",
    gap: 8,
    marginVertical: 24,
  },
  box: {
    flex: 1,
    height: 56,
    borderRadius: RADII.otp,
    backgroundColor: COLORS.bgSurface,
    textAlign: "center",
    fontSize: 22,
    fontWeight: "700",
    color: COLORS.textPrimary,
    borderWidth: 1.5,
    borderColor: "transparent",
    fontVariant: ["tabular-nums"],
  },
  filledBox: {
    borderColor: COLORS.textPrimary,
  },
});
