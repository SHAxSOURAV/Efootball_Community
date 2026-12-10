import { ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { Gavel } from "lucide-react-native";
import { WalletTopAction } from "@/components/wallet/WalletTopAction";
import { COLORS, RADII, SPACING } from "@/theme/tokens";

export default function AuctionScreen() {
  return (
    <SafeAreaView style={styles.safeArea} edges={["top"]}>
      <View style={styles.topBar}>
        <Text style={styles.headerTitle}>Auction</Text>
        <WalletTopAction />
      </View>

      <ScrollView
        style={styles.container}
        contentContainerStyle={styles.content}
        showsVerticalScrollIndicator={false}
      >
        <View style={styles.emptyCard}>
          <View style={styles.iconCircle}>
            <Gavel size={28} color={COLORS.brandPrimary} strokeWidth={1.75} />
          </View>
          <Text style={styles.title}>Live Auctions</Text>
          <Text style={styles.subtitle}>
            Player &amp; squad auctions (Nilam) will appear here. Bid in real
            time with instant updates.
          </Text>
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
    backgroundColor: COLORS.bgPrimary,
  },
  topBar: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: SPACING.lg,
    paddingVertical: 10,
  },
  headerTitle: {
    fontSize: 20,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  container: {
    flex: 1,
    backgroundColor: COLORS.bgPrimary,
  },
  content: {
    flexGrow: 1,
    justifyContent: "center",
    paddingHorizontal: SPACING.xl,
    paddingBottom: 110,
  },
  emptyCard: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sheet,
    padding: SPACING.xl,
    alignItems: "center",
  },
  iconCircle: {
    width: 56,
    height: 56,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: SPACING.base,
  },
  title: {
    fontSize: 20,
    fontWeight: "700",
    color: COLORS.textPrimary,
    marginBottom: 8,
  },
  subtitle: {
    fontSize: 14,
    lineHeight: 20,
    color: COLORS.textSecondary,
    textAlign: "center",
  },
});
