import { Image, StyleSheet, Text, View } from "react-native";
import { Star } from "lucide-react-native";
import { GuardedPressable } from "@/components/common/GuardedPressable";
import { COLORS, RADII } from "@/theme/tokens";
import { MarketplaceListing } from "@/types";
import { hapticLight } from "@/utils/haptics";

interface MarketListingCardProps {
  item: MarketplaceListing;
  onPress: (item: MarketplaceListing) => void;
}

export function MarketListingCard({ item, onPress }: MarketListingCardProps) {
  const sellerInitial = (item.sellerName || "P").trim().charAt(0).toUpperCase();
  const linkLabels =
    item.loginTypes && item.loginTypes.length > 0
      ? item.loginTypes
      : item.loginType
        ? item.loginType
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean)
        : [];

  return (
    <GuardedPressable
      activeOpacity={0.9}
      onPress={() => {
        hapticLight();
        onPress(item);
      }}
      style={styles.listingCard}
    >
      <View style={styles.sellerHeaderRow}>
        {item.sellerImage ? (
          <Image source={{ uri: item.sellerImage }} style={styles.sellerAvatar} />
        ) : (
          <View style={styles.sellerAvatarFallback}>
            <Text style={styles.sellerAvatarInitial}>{sellerInitial}</Text>
          </View>
        )}
        <View style={styles.sellerHeaderMeta}>
          <Text style={styles.sellerHeaderName} numberOfLines={1}>
            {item.sellerName}
          </Text>
          <View style={styles.sellerRatingRow}>
            <Star size={11} color={COLORS.brandPrimary} fill={COLORS.brandPrimary} />
            <Text style={styles.sellerRatingText}>
              {item.sellerRatingCount > 0
                ? `${item.sellerRatingAvg.toFixed(1)} (${item.sellerRatingCount})`
                : "New Seller"}
            </Text>
          </View>
        </View>
        <View
          style={[
            styles.priceTag,
            item.priceType === "FIXED" ? styles.fixedTag : styles.negoTag,
          ]}
        >
          <Text
            style={[
              styles.priceTagText,
              item.priceType === "FIXED" ? styles.fixedTagText : styles.negoTagText,
            ]}
          >
            {item.priceType === "FIXED" ? "Fixed" : "Nego"}
          </Text>
        </View>
      </View>

      <Image source={{ uri: item.gamePlanImage }} style={styles.fullGamePlanImg} />

      <View style={styles.listingFooter}>
        <View style={styles.listingTitleWrap}>
          <Text style={styles.cardTitle} numberOfLines={1}>
            {item.title}
          </Text>
          {linkLabels.length > 0 ? (
            <Text style={styles.linkSummaryText} numberOfLines={1}>
              {linkLabels.join(" · ")}
            </Text>
          ) : null}
        </View>
        <Text style={styles.coinText}>{item.priceCoins} COIN</Text>
      </View>
    </GuardedPressable>
  );
}

const styles = StyleSheet.create({
  listingCard: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: 12,
    gap: 10,
  },
  sellerHeaderRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  sellerAvatar: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
  },
  sellerAvatarFallback: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
  },
  sellerAvatarInitial: {
    fontSize: 14,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  sellerHeaderMeta: {
    flex: 1,
    gap: 2,
  },
  sellerHeaderName: {
    fontSize: 13,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  sellerRatingRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
  },
  sellerRatingText: {
    fontSize: 11,
    fontWeight: "600",
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
  },
  priceTag: {
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: RADII.pill,
  },
  fixedTag: {
    backgroundColor: COLORS.bgPrimary,
  },
  negoTag: {
    backgroundColor: "#E6F4F1",
  },
  priceTagText: {
    fontSize: 10,
    fontWeight: "700",
  },
  fixedTagText: {
    color: COLORS.textPrimary,
  },
  negoTagText: {
    color: "#0F766E",
  },
  fullGamePlanImg: {
    width: "100%",
    height: 185,
    borderRadius: RADII.sm,
    backgroundColor: COLORS.bgPrimary,
  },
  listingFooter: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 10,
  },
  listingTitleWrap: {
    flex: 1,
    gap: 2,
  },
  cardTitle: {
    flex: 1,
    fontSize: 14,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  linkSummaryText: {
    fontSize: 11,
    color: COLORS.textSecondary,
    fontWeight: "500",
  },
  coinText: {
    fontSize: 14,
    fontWeight: "800",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
});
