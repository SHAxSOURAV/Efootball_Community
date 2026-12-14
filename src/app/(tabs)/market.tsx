import { useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  FlatList,
  Image,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { SafeAreaView, useSafeAreaInsets } from "react-native-safe-area-context";
import { useQuery } from "@tanstack/react-query";
import { useLocalSearchParams, useRouter } from "expo-router";
import {
  ArrowDownWideNarrow,
  ArrowUpNarrowWide,
  Award,
  Clock,
  Handshake,
  IdCard,
  Layers,
  Lock,
  Plus,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Store,
  Tag,
  X,
} from "lucide-react-native";
import { GuardedPressable } from "@/components/common/GuardedPressable";
import { CreateListingModal } from "@/components/marketplace/CreateListingModal";
import { ListingDetailModal } from "@/components/marketplace/ListingDetailModal";
import { MarketListingCard } from "@/components/marketplace/MarketListingCard";
import { ProtectionRulesModal } from "@/components/marketplace/ProtectionRulesModal";
import { WalletTopAction } from "@/components/wallet/WalletTopAction";
import { marketplaceService } from "@/services/marketplaceService";
import { userService } from "@/services/userService";
import { walletService } from "@/services/walletService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { MarketplaceListing, MarketplaceThread } from "@/types";
import { hapticLight, hapticSelection } from "@/utils/haptics";

type ViewMode = "browse" | "my_listings" | "chats";
type PriceFilter = "ALL" | "FIXED" | "NEGOTIABLE";
type SortMode = "recommended" | "newest" | "price_asc" | "price_desc";

export default function BuySellMarketScreen() {
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { mode, ts } = useLocalSearchParams<{ mode?: string; ts?: string }>();

  const [viewMode, setViewMode] = useState<ViewMode>("browse");

  useEffect(() => {
    if (mode === "browse" || mode === "my_listings" || mode === "chats") {
      setViewMode(mode);
    }
  }, [mode, ts]);
  const [searchOpen, setSearchOpen] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [searchInput, setSearchInput] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [priceFilter, setPriceFilter] = useState<PriceFilter>("ALL");
  const [sortMode, setSortMode] = useState<SortMode>("recommended");
  const [createOpen, setCreateOpen] = useState(false);
  const [rulesOpen, setRulesOpen] = useState(false);
  const [selectedListing, setSelectedListing] = useState<MarketplaceListing | null>(null);
  const [holdTooltip, setHoldTooltip] = useState<string | null>(null);
  const tooltipTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const showHoldTooltip = (label: string) => {
    if (tooltipTimerRef.current) {
      clearTimeout(tooltipTimerRef.current);
      tooltipTimerRef.current = null;
    }
    setHoldTooltip(label);
  };

  const hideHoldTooltip = () => {
    if (tooltipTimerRef.current) {
      clearTimeout(tooltipTimerRef.current);
    }
    tooltipTimerRef.current = setTimeout(() => {
      setHoldTooltip(null);
      tooltipTimerRef.current = null;
    }, 1000);
  };

  useEffect(() => {
    return () => {
      if (tooltipTimerRef.current) clearTimeout(tooltipTimerRef.current);
    };
  }, []);

  useEffect(() => {
    const t = setTimeout(() => setDebouncedQuery(searchInput.trim()), 250);
    return () => clearTimeout(t);
  }, [searchInput]);

  const profileQ = useQuery({
    queryKey: ["user-profile"],
    queryFn: async () => (await userService.getProfile()).data,
  });
  const walletQ = useQuery({
    queryKey: ["my-wallet"],
    queryFn: async () => (await walletService.getMyWallet()).data,
    staleTime: 15_000,
  });

  const listingsQ = useQuery({
    queryKey: ["marketplace-listings", debouncedQuery, priceFilter, sortMode],
    queryFn: async () =>
      marketplaceService.listListings({
        q: debouncedQuery || undefined,
        priceType: priceFilter === "ALL" ? undefined : priceFilter,
        sort: sortMode,
        limit: 30,
      }),
    enabled: viewMode === "browse",
  });

  const myListingsQ = useQuery({
    queryKey: ["my-marketplace-listings"],
    queryFn: async () => marketplaceService.getMyListings({ limit: 40 }),
    staleTime: 15_000,
  });

  const threadsQ = useQuery({
    queryKey: ["marketplace-threads"],
    queryFn: async () => marketplaceService.listThreads({ limit: 40 }),
    staleTime: 15_000,
    refetchInterval: viewMode === "chats" ? 10_000 : false,
  });

  const rawAuth = profileQ.data?.authId as string | { _id?: string } | undefined;
  const myAuthId =
    typeof rawAuth === "string"
      ? rawAuth
      : rawAuth?._id
        ? String(rawAuth._id)
        : null;
  const myCoinBalance = walletQ.data?.wallet?.coinBalance ?? 0;

  const activeListings: MarketplaceListing[] =
    viewMode === "browse"
      ? listingsQ.data?.data ?? []
      : myListingsQ.data?.data ?? [];
  const threads: MarketplaceThread[] = threadsQ.data?.data ?? [];
  const hasMyListings = (myListingsQ.data?.data?.length ?? 0) > 0;
  const hasTradeChats = threads.length > 0;

  useEffect(() => {
    if (
      viewMode === "my_listings" &&
      !myListingsQ.isLoading &&
      !myListingsQ.isFetching &&
      !hasMyListings
    ) {
      setViewMode("browse");
    } else if (
      viewMode === "chats" &&
      !threadsQ.isLoading &&
      !threadsQ.isFetching &&
      !hasTradeChats
    ) {
      setViewMode("browse");
    }
  }, [
    hasMyListings,
    hasTradeChats,
    myListingsQ.isFetching,
    myListingsQ.isLoading,
    threadsQ.isFetching,
    threadsQ.isLoading,
    viewMode,
  ]);
  const unreadTradeCount = threads.reduce((acc, t) => {
    if (!myAuthId) return acc;
    return acc + (myAuthId === t.sellerAuthId ? t.unreadBySeller : t.unreadByBuyer);
  }, 0);
  const modeTitle =
    viewMode === "browse"
      ? "Marketplace"
      : viewMode === "my_listings"
        ? "My IDs"
        : "Trade Chats";

  const renderListingCard = ({ item }: { item: MarketplaceListing }) => (
    <MarketListingCard item={item} onPress={setSelectedListing} />
  );

  const renderThreadRow = ({ item }: { item: MarketplaceThread }) => {
    const isSeller = myAuthId === item.sellerAuthId;
    const peerName = isSeller ? item.buyer?.name || "Buyer" : item.seller?.name || "Seller";
    const unread = isSeller ? item.unreadBySeller : item.unreadByBuyer;
    const orderStatus = item.activeOrder?.status;

    return (
      <GuardedPressable
        activeOpacity={0.88}
        onPress={() => {
          hapticLight();
          router.push({
            pathname: "/marketplace/chat/[id]",
            params: { id: item._id },
          });
        }}
        style={styles.card}
      >
        <Image source={{ uri: item.listingImage }} style={styles.threadThumb} />
        <View style={styles.cardBody}>
          <View style={styles.cardTopRow}>
            <Text style={styles.cardTitle} numberOfLines={1}>
              {item.listingTitle}
            </Text>
            {unread > 0 ? (
              <View style={styles.unreadBadge}>
                <Text style={styles.unreadText}>{unread}</Text>
              </View>
            ) : null}
          </View>
          <Text style={styles.tagLine} numberOfLines={1}>
            {isSeller ? "Buyer" : "Seller"}: {peerName}
            {item.adminEscalated ? "  •  Admin Active" : ""}
          </Text>
          <View style={styles.cardFooter}>
            <Text style={styles.threadPreview} numberOfLines={1}>
              {item.lastMessageText || "Open trade chat"}
            </Text>
            {orderStatus ? (
              <View style={styles.statusPill}>
                <Text style={styles.statusPillText}>{orderStatus.replace(/_/g, " ")}</Text>
              </View>
            ) : null}
          </View>
        </View>
      </GuardedPressable>
    );
  };

  return (
    <SafeAreaView style={styles.safeArea} edges={["top"]}>
      <View style={styles.topBar}>
        <View style={styles.brandRow}>
          <Text style={styles.headerTitle}>Buy &amp; Sell</Text>
          <GuardedPressable
            onPress={() => {
              hapticLight();
              setRulesOpen(true);
            }}
            style={styles.rulesBtn}
          >
            <ShieldCheck size={14} color={COLORS.textPrimary} strokeWidth={2} />
            <Text style={styles.rulesText}>Rules</Text>
          </GuardedPressable>
        </View>
        <WalletTopAction />
      </View>

      <View style={styles.controlsWrap}>
        {holdTooltip ? (
          <View pointerEvents="none" style={styles.holdTooltipWrap}>
            <View style={styles.holdTooltipPill}>
              <Text style={styles.holdTooltipText}>{holdTooltip}</Text>
            </View>
          </View>
        ) : null}

        <View style={styles.modeRow}>
          <Text style={styles.modeTitle} numberOfLines={1}>
            {modeTitle}
          </Text>
          <View style={styles.actionBtnsRow}>
            <GuardedPressable
              activeOpacity={0.8}
              holdLabel="Marketplace"
              onHoldStart={showHoldTooltip}
              onHoldEnd={hideHoldTooltip}
              onPress={() => {
                hapticSelection();
                setViewMode("browse");
              }}
              style={[
                styles.actionCircleBtn,
                viewMode === "browse" && styles.actionCircleBtnActive,
              ]}
              accessibilityLabel="Marketplace"
            >
              <Store
                size={17}
                color={viewMode === "browse" ? COLORS.brandPrimary : COLORS.textPrimary}
                strokeWidth={2}
              />
            </GuardedPressable>

            <GuardedPressable
              activeOpacity={0.8}
              holdLabel="Search"
              onHoldStart={showHoldTooltip}
              onHoldEnd={hideHoldTooltip}
              onPress={() => {
                hapticLight();
                if (viewMode !== "browse") {
                  setViewMode("browse");
                  setSearchOpen(true);
                  return;
                }
                if (searchOpen) setSearchInput("");
                setSearchOpen((v) => !v);
              }}
              style={[
                styles.actionCircleBtn,
                viewMode === "browse" && searchOpen && styles.actionCircleBtnActive,
              ]}
              accessibilityLabel="Search marketplace"
            >
              <Search
                size={17}
                color={
                  viewMode === "browse" && searchOpen
                    ? COLORS.brandPrimary
                    : COLORS.textPrimary
                }
                strokeWidth={2}
              />
            </GuardedPressable>

            {hasMyListings || viewMode === "my_listings" ? (
              <GuardedPressable
                activeOpacity={0.8}
                holdLabel="My IDs"
                onHoldStart={showHoldTooltip}
                onHoldEnd={hideHoldTooltip}
                onPress={() => {
                  hapticSelection();
                  setViewMode("my_listings");
                }}
                style={[
                  styles.actionCircleBtn,
                  viewMode === "my_listings" && styles.actionCircleBtnActive,
                ]}
                accessibilityLabel="My IDs"
              >
                <IdCard
                  size={17}
                  color={
                    viewMode === "my_listings"
                      ? COLORS.brandPrimary
                      : COLORS.textPrimary
                  }
                  strokeWidth={2}
                />
              </GuardedPressable>
            ) : null}

            {hasTradeChats || viewMode === "chats" ? (
              <GuardedPressable
                activeOpacity={0.8}
                holdLabel="Trade Chats"
                onHoldStart={showHoldTooltip}
                onHoldEnd={hideHoldTooltip}
                onPress={() => {
                  hapticSelection();
                  setViewMode("chats");
                }}
                style={[
                  styles.actionCircleBtn,
                  viewMode === "chats" && styles.actionCircleBtnActive,
                ]}
                accessibilityLabel="Trade Chats"
              >
                <Handshake
                  size={17}
                  color={viewMode === "chats" ? COLORS.brandPrimary : COLORS.textPrimary}
                  strokeWidth={2}
                />
                {unreadTradeCount > 0 ? (
                  <View style={styles.iconUnreadBadge}>
                    <Text style={styles.iconUnreadText}>
                      {unreadTradeCount > 99 ? "99+" : unreadTradeCount}
                    </Text>
                  </View>
                ) : null}
              </GuardedPressable>
            ) : null}

            <GuardedPressable
              activeOpacity={0.8}
              holdLabel="Filter & Sort"
              onHoldStart={showHoldTooltip}
              onHoldEnd={hideHoldTooltip}
              onPress={() => {
                hapticLight();
                if (viewMode !== "browse") {
                  setViewMode("browse");
                  setFiltersOpen(true);
                  return;
                }
                setFiltersOpen((v) => !v);
              }}
              style={[
                styles.actionCircleBtn,
                viewMode === "browse" && filtersOpen && styles.actionCircleBtnActive,
              ]}
              accessibilityLabel="Filter and sort"
            >
              <SlidersHorizontal
                size={17}
                color={
                  viewMode === "browse" && filtersOpen
                    ? COLORS.brandPrimary
                    : COLORS.textPrimary
                }
                strokeWidth={2}
              />
              {priceFilter !== "ALL" || sortMode !== "recommended" ? (
                <View style={styles.filterActiveDot} />
              ) : null}
            </GuardedPressable>

            <GuardedPressable
              activeOpacity={0.85}
              holdLabel="Sell ID"
              onHoldStart={showHoldTooltip}
              onHoldEnd={hideHoldTooltip}
              onPress={() => {
                hapticLight();
                setCreateOpen(true);
              }}
              style={styles.sellCircleBtn}
              accessibilityLabel="Sell ID"
            >
              <Plus size={18} color={COLORS.white} strokeWidth={2.2} />
            </GuardedPressable>
          </View>
        </View>

        {viewMode === "browse" ? (
          <>
            {searchOpen ? (
              <View style={styles.searchBox}>
                <Search size={16} color={COLORS.textSecondary} strokeWidth={1.75} />
                <TextInput
                  style={styles.searchInput}
                  placeholder="Search..."
                  placeholderTextColor={COLORS.textMutedSpec}
                  value={searchInput}
                  onChangeText={setSearchInput}
                  autoFocus
                  returnKeyType="search"
                />
                {searchInput ? (
                  <GuardedPressable
                    onPress={() => {
                      hapticLight();
                      setSearchInput("");
                    }}
                    hitSlop={8}
                  >
                    <X size={16} color={COLORS.textSecondary} strokeWidth={2} />
                  </GuardedPressable>
                ) : null}
              </View>
            ) : null}

            {filtersOpen ? (
              <ScrollView
                horizontal
                showsHorizontalScrollIndicator={false}
                contentContainerStyle={styles.filterRow}
              >
                {(
                  [
                    { id: "ALL", label: "All Prices", Icon: Layers },
                    { id: "FIXED", label: "Fixed Price", Icon: Lock },
                    { id: "NEGOTIABLE", label: "Negotiable", Icon: Tag },
                  ] as const
                ).map(({ id, label, Icon }) => {
                  const active = priceFilter === id;
                  return (
                    <GuardedPressable
                      key={id}
                      holdLabel={label}
                      onHoldStart={showHoldTooltip}
                      onHoldEnd={hideHoldTooltip}
                      onPress={() => {
                        hapticSelection();
                        setPriceFilter(id);
                      }}
                      style={[
                        styles.filterIconPill,
                        active && styles.filterPillActive,
                      ]}
                      accessibilityLabel={label}
                    >
                      <Icon
                        size={16}
                        color={active ? COLORS.brandPrimary : COLORS.textSecondary}
                        strokeWidth={2}
                      />
                    </GuardedPressable>
                  );
                })}

                <View style={styles.filterDivider} />

                {(
                  [
                    { id: "recommended", label: "Top Trusted", Icon: Award },
                    { id: "newest", label: "Newest", Icon: Clock },
                    { id: "price_asc", label: "Lowest COIN", Icon: ArrowUpNarrowWide },
                    { id: "price_desc", label: "Highest COIN", Icon: ArrowDownWideNarrow },
                  ] as const
                ).map(({ id, label, Icon }) => {
                  const active = sortMode === id;
                  return (
                    <GuardedPressable
                      key={id}
                      holdLabel={label}
                      onHoldStart={showHoldTooltip}
                      onHoldEnd={hideHoldTooltip}
                      onPress={() => {
                        hapticSelection();
                        setSortMode(id);
                      }}
                      style={[
                        styles.filterIconPill,
                        active && styles.filterPillActive,
                      ]}
                      accessibilityLabel={label}
                    >
                      <Icon
                        size={16}
                        color={active ? COLORS.brandPrimary : COLORS.textSecondary}
                        strokeWidth={2}
                      />
                    </GuardedPressable>
                  );
                })}
              </ScrollView>
            ) : null}
          </>
        ) : null}
      </View>

      {viewMode === "chats" ? (
        <FlatList
          data={threads}
          keyExtractor={(item) => item._id}
          renderItem={renderThreadRow}
          contentContainerStyle={{
            paddingHorizontal: SPACING.lg,
            paddingBottom: 108 + insets.bottom,
            gap: 10,
            flexGrow: 1,
          }}
          refreshControl={
            <RefreshControl
              refreshing={threadsQ.isRefetching}
              onRefresh={() => void threadsQ.refetch()}
              tintColor={COLORS.brandPrimary}
            />
          }
          ListEmptyComponent={
            threadsQ.isLoading ? (
              <ActivityIndicator style={styles.loader} color={COLORS.brandPrimary} />
            ) : (
              <View style={styles.emptyBox}>
                <Handshake size={26} color={COLORS.textSecondary} strokeWidth={1.75} />
                <Text style={styles.emptyTitle}>No trade chats yet</Text>
                <Text style={styles.emptySub}>
                  Message a seller or list your ID to start trading.
                </Text>
              </View>
            )
          }
        />
      ) : (
        <FlatList
          data={activeListings}
          keyExtractor={(item) => item._id}
          renderItem={renderListingCard}
          contentContainerStyle={{
            paddingHorizontal: SPACING.lg,
            paddingBottom: 108 + insets.bottom,
            gap: 10,
            flexGrow: 1,
          }}
          refreshControl={
            <RefreshControl
              refreshing={
                viewMode === "browse" ? listingsQ.isRefetching : myListingsQ.isRefetching
              }
              onRefresh={() =>
                void (viewMode === "browse" ? listingsQ.refetch() : myListingsQ.refetch())
              }
              tintColor={COLORS.brandPrimary}
            />
          }
          ListEmptyComponent={
            (viewMode === "browse" ? listingsQ.isLoading : myListingsQ.isLoading) ? (
              <ActivityIndicator style={styles.loader} color={COLORS.brandPrimary} />
            ) : (
              <View style={styles.emptyBox}>
                <Store size={26} color={COLORS.textSecondary} strokeWidth={1.75} />
                <Text style={styles.emptyTitle}>No accounts found</Text>
                <Text style={styles.emptySub}>
                  {viewMode === "my_listings"
                    ? "Tap + to publish your first account."
                    : "Try another keyword or clear your filters."}
                </Text>
              </View>
            )
          }
        />
      )}

      <CreateListingModal
        visible={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={() => setViewMode("my_listings")}
      />
      <ProtectionRulesModal visible={rulesOpen} onClose={() => setRulesOpen(false)} />
      <ListingDetailModal
        listing={selectedListing}
        myAuthId={myAuthId}
        myCoinBalance={myCoinBalance}
        onOpenRules={() => setRulesOpen(true)}
        onClose={() => setSelectedListing(null)}
      />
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
  brandRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  headerTitle: {
    fontSize: 20,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  rulesBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: COLORS.bgSurface,
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: RADII.pill,
  },
  rulesText: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.textPrimary,
  },
  controlsWrap: {
    position: "relative",
    paddingHorizontal: SPACING.lg,
    gap: 10,
    marginBottom: 10,
  },
  holdTooltipWrap: {
    position: "absolute",
    top: -32,
    left: 0,
    right: 0,
    alignItems: "center",
    zIndex: 20,
  },
  holdTooltipPill: {
    backgroundColor: COLORS.textPrimary,
    paddingHorizontal: 12,
    paddingVertical: 5,
    borderRadius: RADII.pill,
  },
  holdTooltipText: {
    fontSize: 11,
    fontWeight: "700",
    color: COLORS.white,
  },
  modeRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  modeTitle: {
    flexShrink: 1,
    fontSize: 14,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  actionBtnsRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  actionCircleBtn: {
    position: "relative",
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  actionCircleBtnActive: {
    backgroundColor: COLORS.brandTint,
  },
  sellCircleBtn: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandPrimary,
    alignItems: "center",
    justifyContent: "center",
  },
  filterActiveDot: {
    position: "absolute",
    top: 4,
    right: 4,
    width: 6,
    height: 6,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandPrimary,
  },
  iconUnreadBadge: {
    position: "absolute",
    top: -4,
    right: -4,
    minWidth: 18,
    height: 18,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandPrimary,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 4,
    borderWidth: 1.5,
    borderColor: COLORS.bgPrimary,
  },
  iconUnreadText: {
    fontSize: 10,
    fontWeight: "800",
    color: COLORS.white,
    includeFontPadding: false,
  },
  searchBox: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.pill,
    paddingHorizontal: 14,
    height: 42,
  },
  searchInput: {
    flex: 1,
    fontSize: 13,
    color: COLORS.textPrimary,
  },
  filterRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    paddingVertical: 2,
  },
  filterIconPill: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  filterPillActive: {
    backgroundColor: COLORS.brandTint,
  },
  filterDivider: {
    width: 1,
    height: 18,
    backgroundColor: "rgba(17, 17, 17, 0.12)",
    marginHorizontal: 2,
  },
  card: {
    flexDirection: "row",
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: 10,
    gap: 12,
    alignItems: "center",
  },
  threadThumb: {
    width: 56,
    height: 56,
    borderRadius: RADII.sm,
    backgroundColor: COLORS.bgPrimary,
  },
  cardBody: {
    flex: 1,
    gap: 4,
  },
  cardTopRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  cardTitle: {
    flex: 1,
    fontSize: 14,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  tagLine: {
    fontSize: 11,
    color: COLORS.textSecondary,
  },
  cardFooter: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  unreadBadge: {
    minWidth: 20,
    height: 20,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandPrimary,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 6,
  },
  unreadText: {
    fontSize: 11,
    fontWeight: "700",
    color: COLORS.white,
    fontVariant: ["tabular-nums"],
  },
  threadPreview: {
    flex: 1,
    fontSize: 12,
    color: COLORS.textSecondary,
  },
  statusPill: {
    backgroundColor: "#E6F4F1",
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: RADII.pill,
  },
  statusPillText: {
    fontSize: 10,
    fontWeight: "700",
    color: "#0F766E",
  },
  loader: {
    marginTop: 48,
  },
  emptyBox: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    paddingVertical: 64,
    gap: 6,
  },
  emptyTitle: {
    fontSize: 15,
    fontWeight: "700",
    color: COLORS.textPrimary,
    marginTop: 4,
  },
  emptySub: {
    fontSize: 12,
    color: COLORS.textSecondary,
    textAlign: "center",
  },
});
