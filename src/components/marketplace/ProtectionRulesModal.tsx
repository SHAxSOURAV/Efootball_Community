import { ScrollView, StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useQuery } from "@tanstack/react-query";
import { ShieldCheck, X } from "lucide-react-native";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { DismissableModal } from "@/components/common/DismissableModal";
import { marketplaceService } from "@/services/marketplaceService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { ProtectionRulesData } from "@/types";

const FALLBACK_RULES: ProtectionRulesData = {
  title: "Buy & Sell Protection Rules",
  autoReleaseHours: 10,
  offerMultiplier: 10,
  rules: [
    {
      heading: "Escrow Protection",
      detail: "Coins are held safely by admin escrow until delivery is confirmed.",
    },
    {
      heading: "10-Multiplier Pricing",
      detail: "All seller offers must be multiples of 10 COIN.",
    },
    {
      heading: "10-Hour Auto-Release",
      detail: "After seller delivery, coins auto-release if buyer does not confirm or report within 10 hours.",
    },
    {
      heading: "Immutable Chat & @admin",
      detail: "Messages cannot be deleted. Mention @admin anytime for full history review.",
    },
    {
      heading: "Optional Proof for Faster Support",
      detail: "Recording a quick screen video when receiving and logging into the account is optional, and helps admins verify any scam claim faster if an issue happens.",
    },
    {
      heading: "Disputes & Bans",
      detail: "Disputes pause the 10h timer. Admin can split escrow, compensate, or ban fraud accounts.",
    },
  ],
};

interface ProtectionRulesModalProps {
  visible: boolean;
  onClose: () => void;
}

export function ProtectionRulesModal({ visible, onClose }: ProtectionRulesModalProps) {
  const rulesQ = useQuery({
    queryKey: ["marketplace-rules"],
    queryFn: async () => (await marketplaceService.getProtectionRules()).data,
    enabled: visible,
    staleTime: 600_000,
  });

  const data = rulesQ.data ?? FALLBACK_RULES;

  return (
    <DismissableModal visible={visible} onClose={onClose}>
      <SafeAreaView style={styles.sheet} edges={["bottom"]}>
          <View style={styles.header}>
            <View style={styles.titleRow}>
              <View style={styles.iconCircle}>
                <ShieldCheck size={18} color={COLORS.brandPrimary} strokeWidth={2} />
              </View>
              <Text style={styles.title}>{data.title}</Text>
            </View>
            <TouchableOpacity onPress={onClose} hitSlop={10} style={styles.closeBtn}>
              <X size={18} color={COLORS.textPrimary} strokeWidth={2} />
            </TouchableOpacity>
          </View>

          <ScrollView showsVerticalScrollIndicator={false} contentContainerStyle={styles.list}>
            {data.rules.map((item, idx) => (
              <View key={item.heading} style={styles.ruleCard}>
                <Text style={styles.ruleHeading}>
                  {idx + 1}. {item.heading}
                </Text>
                <Text style={styles.ruleDetail}>{item.detail}</Text>
              </View>
            ))}
          </ScrollView>

          <PrimaryButton title="Got It" onPress={onClose} />
        </SafeAreaView>
    </DismissableModal>
  );
}

const styles = StyleSheet.create({
  sheet: {
    backgroundColor: COLORS.bgPrimary,
    borderTopLeftRadius: RADII.sheet,
    borderTopRightRadius: RADII.sheet,
    padding: SPACING.lg,
    maxHeight: "82%",
  },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: SPACING.base,
  },
  titleRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.sm,
  },
  iconCircle: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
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
  list: {
    gap: SPACING.sm,
    paddingBottom: SPACING.base,
  },
  ruleCard: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    padding: SPACING.md,
  },
  ruleHeading: {
    fontSize: 14,
    fontWeight: "700",
    color: COLORS.textPrimary,
    marginBottom: 4,
  },
  ruleDetail: {
    fontSize: 13,
    lineHeight: 18,
    color: COLORS.textSecondary,
  },
});
