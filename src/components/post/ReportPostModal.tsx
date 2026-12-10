import { useEffect, useState } from "react";
import {
  KeyboardAvoidingView,
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { X } from "lucide-react-native";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { ReportPostPayload, ReportReason } from "@/types";
import { hapticLight, hapticSelection } from "@/utils/haptics";

const REASONS: Array<{ value: ReportReason; label: string }> = [
  { value: "SPAM", label: "Spam" },
  { value: "HARASSMENT", label: "Harassment" },
  { value: "INAPPROPRIATE", label: "Inappropriate" },
  { value: "SCAM", label: "Scam" },
  { value: "OTHER", label: "Other" },
];

interface ReportPostModalProps {
  visible: boolean;
  submitting?: boolean;
  error?: string | null;
  onClose: () => void;
  onSubmit: (payload: ReportPostPayload) => Promise<void>;
}

export function ReportPostModal({
  visible,
  submitting = false,
  error = null,
  onClose,
  onSubmit,
}: ReportPostModalProps) {
  const insets = useSafeAreaInsets();
  const [reason, setReason] = useState<ReportReason>("SPAM");
  const [details, setDetails] = useState("");

  useEffect(() => {
    if (!visible) return;
    setReason("SPAM");
    setDetails("");
  }, [visible]);

  return (
    <Modal
      visible={visible}
      transparent
      animationType="slide"
      statusBarTranslucent
      onRequestClose={onClose}
    >
      <KeyboardAvoidingView behavior="padding" style={styles.backdrop}>
        <Pressable
          style={StyleSheet.absoluteFill}
          onPress={() => {
            hapticLight();
            onClose();
          }}
        />
        <View
          style={[
            styles.sheet,
            { paddingBottom: Math.max(insets.bottom, 16) + 12 },
          ]}
        >
          <ScrollView
            keyboardShouldPersistTaps="handled"
            showsVerticalScrollIndicator={false}
            bounces={false}
          >
            <View style={styles.header}>
              <Text style={styles.title}>Report Post</Text>
              <TouchableOpacity
                onPress={() => {
                  hapticLight();
                  onClose();
                }}
                style={styles.closeBtn}
              >
                <X size={18} color={COLORS.textPrimary} strokeWidth={2} />
              </TouchableOpacity>
            </View>

            <View style={styles.pillGroup}>
              {REASONS.map((r) => {
                const active = reason === r.value;
                return (
                  <TouchableOpacity
                    key={r.value}
                    activeOpacity={0.8}
                    onPress={() => {
                      hapticSelection();
                      setReason(r.value);
                    }}
                    style={[styles.pill, active && styles.pillActive]}
                  >
                    <Text
                      style={[styles.pillText, active && styles.pillTextActive]}
                    >
                      {r.label}
                    </Text>
                  </TouchableOpacity>
                );
              })}
            </View>

            <TextInput
              value={details}
              onChangeText={setDetails}
              placeholder="Optional details..."
              placeholderTextColor={COLORS.textMutedSpec}
              multiline
              maxLength={500}
              style={styles.input}
            />

            {error ? <Text style={styles.errorText}>{error}</Text> : null}

            <PrimaryButton
              title="Submit Report"
              onPress={() =>
                onSubmit({
                  reason,
                  details: details.trim() || undefined,
                })
              }
              loading={submitting}
              disabled={submitting}
            />
          </ScrollView>
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: COLORS.backdrop,
    justifyContent: "flex-end",
  },
  sheet: {
    backgroundColor: COLORS.bgPrimary,
    borderTopLeftRadius: RADII.sheet,
    borderTopRightRadius: RADII.sheet,
    paddingHorizontal: SPACING.xl,
    paddingTop: SPACING.xl,
    maxHeight: "86%",
  },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: SPACING.base,
  },
  title: {
    fontSize: 18,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  closeBtn: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  pillGroup: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
    marginBottom: SPACING.base,
  },
  pill: {
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
  },
  pillActive: {
    backgroundColor: COLORS.brandTint,
  },
  pillText: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  pillTextActive: {
    color: COLORS.brandPrimary,
  },
  input: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.input,
    padding: SPACING.base,
    height: 90,
    fontSize: 14,
    color: COLORS.textPrimary,
    textAlignVertical: "top",
    marginBottom: SPACING.base,
  },
  errorText: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.brandPrimary,
    marginBottom: SPACING.md,
  },
});
