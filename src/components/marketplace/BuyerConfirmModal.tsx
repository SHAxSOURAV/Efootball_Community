import { StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { ShieldCheck, X } from "lucide-react-native";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { DismissableModal } from "@/components/common/DismissableModal";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { hapticLight } from "@/utils/haptics";

export type BuyerConfirmMode = "accept_offer" | "release_escrow";

interface BuyerConfirmModalProps {
  mode: BuyerConfirmMode | null;
  listingTitle: string;
  amountCoins: number;
  offerNote?: string | null;
  loading: boolean;
  errorText?: string | null;
  onConfirm: () => void;
  onClose: () => void;
}

export function BuyerConfirmModal({
  mode,
  listingTitle,
  amountCoins,
  offerNote,
  loading,
  errorText,
  onConfirm,
  onClose,
}: BuyerConfirmModalProps) {
  if (!mode) return null;

  const isAccept = mode === "accept_offer";
  const badgeLabel = isAccept ? "Escrow Protection" : "Final Confirmation";
  const title = isAccept ? "Accept Offer & Pay" : "Confirm Everything is OK";
  const description = isAccept
    ? `${amountCoins} COIN will be held safely in escrow until you receive and verify the eFootball account.`
    : `Only confirm after you have logged into the account and secured the credentials. ${amountCoins} COIN will be permanently released to the seller.`;
  const confirmLabel = isAccept
    ? `Pay ${amountCoins} COIN`
    : `Release ${amountCoins} COIN`;

  return (
    <DismissableModal
      visible
      position="center"
      dismissDisabled={loading}
      overlayStyle={styles.backdrop}
      onClose={onClose}
    >
      <View style={styles.card}>
          <View style={styles.headerRow}>
            <View style={styles.badge}>
              <ShieldCheck size={14} color={COLORS.brandPrimary} strokeWidth={2} />
              <Text style={styles.badgeText}>{badgeLabel}</Text>
            </View>
            <TouchableOpacity
              onPress={() => {
                if (loading) return;
                hapticLight();
                onClose();
              }}
              disabled={loading}
              style={styles.closeBtn}
              hitSlop={10}
              accessibilityLabel="Close confirmation"
            >
              <X size={18} color={COLORS.textSecondary} strokeWidth={2} />
            </TouchableOpacity>
          </View>

          <Text style={styles.title}>{title}</Text>

          <View style={styles.summaryBox}>
            <Text style={styles.listingName} numberOfLines={1}>
              {listingTitle || "eFootball Account"}
            </Text>
            <Text style={styles.amountText}>{amountCoins} COIN</Text>
            {isAccept && offerNote ? (
              <Text style={styles.noteText} numberOfLines={2}>
                Note: {offerNote}
              </Text>
            ) : null}
          </View>

          <Text style={styles.desc}>{description}</Text>

          {errorText ? <Text style={styles.errorText}>{errorText}</Text> : null}

          <PrimaryButton
            title={confirmLabel}
            onPress={onConfirm}
            loading={loading}
            disabled={loading}
            style={styles.confirmBtn}
          />
          <PrimaryButton
            title="Cancel"
            variant="secondary"
            onPress={() => {
              hapticLight();
              onClose();
            }}
            disabled={loading}
            style={styles.cancelBtn}
          />
        </View>
    </DismissableModal>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    paddingHorizontal: SPACING.xl,
  },
  card: {
    backgroundColor: COLORS.bgPrimary,
    borderRadius: RADII.sheet,
    padding: SPACING.xl,
  },
  headerRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: SPACING.md,
  },
  badge: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: RADII.pill,
  },
  badgeText: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  closeBtn: {
    width: 32,
    height: 32,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  title: {
    fontSize: 18,
    fontWeight: "800",
    color: COLORS.textPrimary,
  },
  summaryBox: {
    marginTop: SPACING.md,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.input,
    padding: SPACING.md,
    gap: 4,
  },
  listingName: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  amountText: {
    fontSize: 20,
    fontWeight: "800",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  noteText: {
    fontSize: 12,
    color: COLORS.textSecondary,
    marginTop: 2,
  },
  desc: {
    marginTop: SPACING.md,
    fontSize: 13,
    lineHeight: 19,
    color: COLORS.textSecondary,
  },
  errorText: {
    marginTop: SPACING.sm,
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.brandPrimary,
  },
  confirmBtn: {
    marginTop: SPACING.lg,
  },
  cancelBtn: {
    marginTop: SPACING.sm,
  },
});
