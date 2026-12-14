import { useEffect, useState } from "react";
import {
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { X } from "lucide-react-native";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { DismissableModal } from "@/components/common/DismissableModal";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { MarketplaceOffer } from "@/types";

interface TradeOfferModalProps {
  visible: boolean;
  existingOffer?: MarketplaceOffer | null;
  loading: boolean;
  onSubmit: (payload: { amountCoins: number; note?: string }) => void;
  onClose: () => void;
}

export function TradeOfferModal({
  visible,
  existingOffer,
  loading,
  onSubmit,
  onClose,
}: TradeOfferModalProps) {
  const [amountText, setAmountText] = useState("");
  const [note, setNote] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (visible) {
      setAmountText(existingOffer ? String(existingOffer.amountCoins) : "");
      setNote(existingOffer?.note ?? "");
      setErrorMsg(null);
    }
  }, [visible, existingOffer]);

  const handleSave = () => {
    const val = Number(amountText.trim());
    if (!Number.isInteger(val) || val < 10 || val % 10 !== 0) {
      setErrorMsg("Offer must be a multiple of 10 COIN (e.g. 30, 450).");
      return;
    }
    setErrorMsg(null);
    onSubmit({ amountCoins: val, note: note.trim() || undefined });
  };

  return (
    <DismissableModal visible={visible} onClose={onClose}>
      <SafeAreaView style={styles.sheet} edges={["bottom"]}>
        <ScrollView
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
          bounces={false}
        >
          <View style={styles.header}>
            <Text style={styles.title}>
              {existingOffer ? "Edit Price Offer" : "Send Price Offer"}
            </Text>
            <TouchableOpacity onPress={onClose} hitSlop={10} style={styles.closeBtn}>
              <X size={18} color={COLORS.textPrimary} strokeWidth={2} />
            </TouchableOpacity>
          </View>

          <Text style={styles.hint}>
            Enter a multiple of 10 COIN. Editable until buyer accepts into escrow.
          </Text>

          <TextInput
            style={styles.input}
            placeholder="Amount in COIN (e.g. 450)"
            placeholderTextColor={COLORS.textMutedSpec}
            value={amountText}
            onChangeText={setAmountText}
            keyboardType="number-pad"
            maxLength={7}
          />

          <TextInput
            style={styles.input}
            placeholder="Optional note (e.g. includes full email transfer)"
            placeholderTextColor={COLORS.textMutedSpec}
            value={note}
            onChangeText={setNote}
            maxLength={240}
          />

          {errorMsg ? <Text style={styles.errorText}>{errorMsg}</Text> : null}

          <PrimaryButton
            title={existingOffer ? "Update Offer" : "Send Offer"}
            onPress={handleSave}
            loading={loading}
          />
        </ScrollView>
      </SafeAreaView>
    </DismissableModal>
  );
}

const styles = StyleSheet.create({
  sheet: {
    width: "100%",
    maxHeight: "88%",
    backgroundColor: COLORS.bgPrimary,
    borderTopLeftRadius: RADII.sheet,
    borderTopRightRadius: RADII.sheet,
    padding: SPACING.lg,
  },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: 6,
  },
  title: {
    fontSize: 17,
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
  hint: {
    fontSize: 12,
    color: COLORS.textSecondary,
    marginBottom: SPACING.md,
  },
  input: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.input,
    paddingHorizontal: SPACING.md,
    paddingVertical: 12,
    fontSize: 14,
    color: COLORS.textPrimary,
    marginBottom: SPACING.md,
  },
  errorText: {
    fontSize: 12,
    color: COLORS.brandPrimary,
    fontWeight: "600",
    marginBottom: SPACING.sm,
  },
});
