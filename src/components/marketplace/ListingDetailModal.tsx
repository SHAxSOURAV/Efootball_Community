import { useState } from "react";
import {
  Image,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import { MessageCircle, ShieldCheck, Star, X } from "lucide-react-native";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { DismissableModal } from "@/components/common/DismissableModal";
import { ReviewModal } from "@/components/marketplace/ReviewModal";
import { FullScreenImageModal } from "@/components/profile/FullScreenImageModal";
import { marketplaceService } from "@/services/marketplaceService";
import { useWalletModalStore } from "@/store/walletModalStore";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { ApiErrorPayload, MarketplaceListing } from "@/types";
import { hapticError, hapticSuccess } from "@/utils/haptics";

interface ListingDetailModalProps {
  listing: MarketplaceListing | null;
  myAuthId?: string | null;
  myCoinBalance: number;
  onOpenRules: () => void;
  onClose: () => void;
}

export function ListingDetailModal({
  listing,
  myAuthId,
  myCoinBalance,
  onOpenRules,
  onClose,
}: ListingDetailModalProps) {
  const router = useRouter();
  const openWallet = useWalletModalStore((s) => s.openWallet);
  const [zoomUri, setZoomUri] = useState<string | null>(null);
  const [reviewOpen, setReviewOpen] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const sellerAuthId = listing?.sellerAuthId ?? "";
  const liveListingQ = useQuery({
    queryKey: ["marketplace-listing-detail", listing?._id],
    queryFn: async () => (await marketplaceService.getListingDetail(listing!._id)).data,
    enabled: Boolean(listing?._id),
    staleTime: 0,
  });
  const liveListing = liveListingQ.data ?? listing;

  const reviewsQ = useQuery({
    queryKey: ["marketplace-reviews", sellerAuthId],
    queryFn: async () => (await marketplaceService.getUserReviews(sellerAuthId)).data,
    enabled: Boolean(listing && sellerAuthId),
    staleTime: 30_000,
  });

  const startChatMutation = useMutation({
    mutationFn: () => marketplaceService.startOrGetThread(liveListing!._id),
    onSuccess: (res) => {
      hapticSuccess();
      onClose();
      router.push({
        pathname: "/marketplace/chat/[id]",
        params: { id: res.data._id },
      });
    },
    onError: (err: ApiErrorPayload) => {
      hapticError();
      setErrorMsg(err.message || "Could not open trade chat");
    },
  });

  if (!liveListing) return null;

  const isOwner = Boolean(myAuthId && myAuthId === liveListing.sellerAuthId);
  const isSoldOrReserved =
    Boolean(liveListing.isSoldOrReserved) || liveListing.status !== "ACTIVE";
  const isFixedBlocked =
    !isOwner &&
    !isSoldOrReserved &&
    liveListing.priceType === "FIXED" &&
    myCoinBalance < liveListing.priceCoins;
  const linkLabels =
    liveListing.loginTypes && liveListing.loginTypes.length > 0
      ? liveListing.loginTypes
      : liveListing.loginType
        ? liveListing.loginType.split(",").map((s) => s.trim()).filter(Boolean)
        : [];
  const reviewSummary = reviewsQ.data?.summary;
  const reviewsList = reviewsQ.data?.data ?? [];

  return (
    <>
      <DismissableModal visible={Boolean(listing)} onClose={onClose}>
        <SafeAreaView style={styles.sheet} edges={["bottom"]}>
          <View style={styles.header}>
            <Text style={styles.title} numberOfLines={1}>
              {liveListing.title}
            </Text>
            <View style={styles.headerActions}>
              <TouchableOpacity onPress={onOpenRules} style={styles.rulesPill}>
                <ShieldCheck size={14} color={COLORS.textPrimary} strokeWidth={2} />
                <Text style={styles.rulesPillText}>Rules</Text>
              </TouchableOpacity>
              <TouchableOpacity onPress={onClose} hitSlop={10} style={styles.closeBtn}>
                <X size={18} color={COLORS.textPrimary} strokeWidth={2} />
              </TouchableOpacity>
            </View>
          </View>

          <ScrollView showsVerticalScrollIndicator={false} contentContainerStyle={styles.scroll}>
            <TouchableOpacity
              activeOpacity={0.9}
              onPress={() => setZoomUri(liveListing.gamePlanImage)}
            >
              <Image source={{ uri: liveListing.gamePlanImage }} style={styles.heroImg} />
            </TouchableOpacity>

            <View style={styles.priceRow}>
              <View>
                <Text style={styles.priceValue}>{liveListing.priceCoins} COIN</Text>
                <Text style={styles.priceMeta}>
                  {liveListing.priceType === "FIXED" ? "Fixed Price" : "Negotiable"}
                  {isSoldOrReserved ? ` · ${liveListing.status.replace(/_/g, " ")}` : ""}
                </Text>
              </View>
              <View style={styles.ratingBadge}>
                <Star size={14} color={COLORS.brandPrimary} fill={COLORS.brandPrimary} />
                <Text style={styles.ratingText}>
                  {liveListing.sellerRatingCount > 0
                    ? `${liveListing.sellerRatingAvg.toFixed(1)} (${liveListing.sellerRatingCount})`
                    : "New Seller"}
                </Text>
              </View>
            </View>

            <View style={styles.metaGrid}>
              {liveListing.teamStrength ? (
                <View style={styles.metaPill}>
                  <Text style={styles.metaPillText}>TS {liveListing.teamStrength}</Text>
                </View>
              ) : null}
              {liveListing.division ? (
                <View style={styles.metaPill}>
                  <Text style={styles.metaPillText}>{liveListing.division}</Text>
                </View>
              ) : null}
              {linkLabels.map((lbl) => (
                <View
                  key={lbl}
                  style={[styles.metaPill, lbl === "G-Lost" && styles.gLostPill]}
                >
                  <Text
                    style={[
                      styles.metaPillText,
                      lbl === "G-Lost" && styles.gLostText,
                    ]}
                  >
                    {lbl}
                  </Text>
                </View>
              ))}
            </View>

            <Text style={styles.desc}>{liveListing.description}</Text>

            <View style={styles.sellerBox}>
              {liveListing.sellerImage ? (
                <Image source={{ uri: liveListing.sellerImage }} style={styles.sellerAvatar} />
              ) : (
                <View style={styles.sellerAvatarFallback}>
                  <Text style={styles.sellerAvatarInitial}>
                    {(liveListing.sellerName || "P").trim().charAt(0).toUpperCase()}
                  </Text>
                </View>
              )}
              <View style={styles.sellerTextCol}>
                <Text style={styles.sellerLabel}>Seller</Text>
                <Text style={styles.sellerName} numberOfLines={1}>
                  {liveListing.sellerName}
                  {(liveListing.sellerCompletedTrades ?? 0) > 0
                    ? ` (${liveListing.sellerCompletedTrades} sold)`
                    : ""}
                </Text>
              </View>
              {reviewSummary?.canReview ? (
                <TouchableOpacity onPress={() => setReviewOpen(true)}>
                  <Text style={styles.reviewAction}>
                    {reviewSummary.myReview ? "Edit Review" : "Write Review"}
                  </Text>
                </TouchableOpacity>
              ) : null}
            </View>

            {isSoldOrReserved ? (
              <View style={styles.gateBanner}>
                <Text style={styles.gateText}>
                  This account is already reserved or sold and is no longer available.
                </Text>
              </View>
            ) : null}

            {reviewsList.length > 0 ? (
              <View style={styles.reviewsSection}>
                <Text style={styles.reviewsHeading}>Recent Reviews</Text>
                {reviewsList.slice(0, 3).map((rv) => (
                  <View key={rv._id} style={styles.reviewCard}>
                    <View style={styles.reviewTop}>
                      <Text style={styles.reviewerName}>{rv.reviewerName || "Player"}</Text>
                      <Text style={styles.reviewRating}>{rv.rating}/5</Text>
                    </View>
                    <Text style={styles.reviewComment}>{rv.comment}</Text>
                  </View>
                ))}
              </View>
            ) : null}

            {isFixedBlocked ? (
              <View style={styles.gateBanner}>
                <Text style={styles.gateText}>
                  Fixed price requires {liveListing.priceCoins} COIN to chat (you have {myCoinBalance} COIN).
                </Text>
                <TouchableOpacity onPress={() => openWallet("topup")}>
                  <Text style={styles.topUpLink}>Top Up COIN</Text>
                </TouchableOpacity>
              </View>
            ) : null}

            {errorMsg ? <Text style={styles.errorText}>{errorMsg}</Text> : null}
          </ScrollView>

          {!isOwner ? (
            <PrimaryButton
              title={
                isSoldOrReserved
                  ? "Already Reserved / Sold"
                  : isFixedBlocked
                    ? `Need ${liveListing.priceCoins} COIN to Chat`
                    : "Message Seller"
              }
              disabled={isFixedBlocked || isSoldOrReserved}
              loading={startChatMutation.isPending}
              onPress={() => {
                setErrorMsg(null);
                startChatMutation.mutate();
              }}
            />
          ) : (
            <View style={styles.ownerNote}>
              <MessageCircle size={16} color={COLORS.textSecondary} />
              <Text style={styles.ownerText}>
                Open My Chats to respond to buyers and send offers.
              </Text>
            </View>
          )}
        </SafeAreaView>
      </DismissableModal>

      <FullScreenImageModal
        imageUri={zoomUri}
        onClose={() => setZoomUri(null)}
      />

      <ReviewModal
        visible={reviewOpen}
        targetAuthId={liveListing.sellerAuthId}
        targetName={liveListing.sellerName}
        existingReview={reviewSummary?.myReview}
        onClose={() => setReviewOpen(false)}
      />
    </>
  );
}

const styles = StyleSheet.create({
  sheet: {
    backgroundColor: COLORS.bgPrimary,
    borderTopLeftRadius: RADII.sheet,
    borderTopRightRadius: RADII.sheet,
    padding: SPACING.lg,
    maxHeight: "90%",
  },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: SPACING.md,
    gap: SPACING.sm,
  },
  title: {
    flex: 1,
    fontSize: 17,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  headerActions: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  rulesPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: COLORS.bgSurface,
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: RADII.pill,
  },
  rulesPillText: {
    fontSize: 12,
    fontWeight: "600",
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
  scroll: {
    paddingBottom: SPACING.base,
  },
  heroImg: {
    width: "100%",
    height: 190,
    borderRadius: RADII.lg,
    backgroundColor: COLORS.bgSurface,
    marginBottom: SPACING.md,
  },
  priceRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: SPACING.md,
  },
  priceValue: {
    fontSize: 22,
    fontWeight: "800",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  priceMeta: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  ratingBadge: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: COLORS.bgSurface,
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: RADII.pill,
  },
  ratingText: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  metaGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
    marginBottom: SPACING.sm,
  },
  metaPill: {
    backgroundColor: COLORS.bgSurface,
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: RADII.pill,
  },
  gLostPill: {
    backgroundColor: COLORS.brandTint,
  },
  metaPillText: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.textPrimary,
  },
  gLostText: {
    color: COLORS.brandPrimary,
  },
  desc: {
    fontSize: 14,
    lineHeight: 20,
    color: COLORS.textPrimary,
    marginBottom: SPACING.md,
  },
  sellerBox: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    padding: SPACING.md,
    marginBottom: SPACING.md,
  },
  sellerAvatar: {
    width: 36,
    height: 36,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
  },
  sellerAvatarFallback: {
    width: 36,
    height: 36,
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
  sellerTextCol: {
    flex: 1,
  },
  sellerLabel: {
    fontSize: 11,
    color: COLORS.textSecondary,
  },
  sellerName: {
    fontSize: 14,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  reviewAction: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  reviewsSection: {
    gap: 8,
    marginBottom: SPACING.md,
  },
  reviewsHeading: {
    fontSize: 13,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  reviewCard: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    padding: 10,
  },
  reviewTop: {
    flexDirection: "row",
    justifyContent: "space-between",
    marginBottom: 4,
  },
  reviewerName: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  reviewRating: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.brandPrimary,
    fontVariant: ["tabular-nums"],
  },
  reviewComment: {
    fontSize: 12,
    color: COLORS.textSecondary,
  },
  gateBanner: {
    backgroundColor: COLORS.brandTint,
    borderRadius: RADII.sm,
    padding: SPACING.md,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
    marginBottom: SPACING.md,
  },
  gateText: {
    flex: 1,
    fontSize: 12,
    color: COLORS.textPrimary,
  },
  topUpLink: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  errorText: {
    fontSize: 12,
    color: COLORS.brandPrimary,
    marginBottom: SPACING.sm,
  },
  ownerNote: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.pill,
    paddingVertical: 14,
  },
  ownerText: {
    fontSize: 13,
    color: COLORS.textSecondary,
    fontWeight: "600",
  },
});
