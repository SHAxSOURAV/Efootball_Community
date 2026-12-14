import { useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Image,
  RefreshControl,
  ScrollView,
  Share,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import {
  SafeAreaView,
  useSafeAreaInsets,
} from "react-native-safe-area-context";
import {
  Check,
  ChevronRight,
  Clock,
  Copy,
  Flame,
  Gift,
  MessageCircle,
  Share2,
  Trophy,
} from "lucide-react-native";
import { GuardedPressable } from "@/components/common/GuardedPressable";
import { GiveawayEntrySheet } from "@/components/giveaway/GiveawayEntrySheet";
import { PlayerPreviewModal } from "@/components/post/PlayerPreviewModal";
import { FullScreenImageModal } from "@/components/profile/FullScreenImageModal";
import { CoinLogo } from "@/components/wallet/CoinLogo";
import { SparksLogo } from "@/components/wallet/SparksLogo";
import { WalletTopAction } from "@/components/wallet/WalletTopAction";
import { chatService } from "@/services/chatService";
import { giveawayService } from "@/services/giveawayService";
import { rewardsService } from "@/services/rewardsService";
import { userService } from "@/services/userService";
import { walletService } from "@/services/walletService";
import { useWalletModalStore } from "@/store/walletModalStore";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { GiveawayItem, GiveawayWinnerPublic, PostAuthor } from "@/types";
import { copyTextSafely } from "@/utils/clipboard";
import { formatCompactDateTime, formatLocalDateTime } from "@/utils/dateTime";
import { getDeviceFingerprint } from "@/utils/deviceId";
import {
  hapticError,
  hapticLight,
  hapticMedium,
  hapticSelection,
  hapticSuccess,
} from "@/utils/haptics";

type FilterTab = "active" | "scheduled" | "winners";
const TWENTY_FOUR_HOURS_MS = 24 * 60 * 60 * 1000;

function formatWinChance(myEntries: number, totalEntries: number): string {
  if (totalEntries <= 0 || myEntries <= 0) return "0%";
  const pct = Math.min(100, (myEntries / totalEntries) * 100);
  if (pct >= 10) return `${pct.toFixed(1).replace(/\.0$/, "")}%`;
  if (pct >= 0.1) return `${pct.toFixed(1)}%`;
  return `${pct.toFixed(2)}%`;
}

function formatCountdown(ms: number): string {
  const totalSec = Math.max(0, Math.floor(ms / 1000));
  const hrs = Math.floor(totalSec / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;
  return [hrs, mins, secs].map((n) => String(n).padStart(2, "0")).join(":");
}

function winnerToPostAuthor(w: GiveawayWinnerPublic): PostAuthor {
  return {
    userId: w.winnerUserId || w.winnerAuthId,
    authId: w.winnerAuthId,
    name: w.winnerName,
    profile_image: w.winnerImage ?? null,
    playStyle: w.winnerPlayStyle ?? null,
    favoriteFormation: w.winnerFormation ?? null,
    winnerBadge: w.winnerBadge ?? "🏆",
  };
}

export default function GiveawayScreen() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const queryClient = useQueryClient();

  const [filterTab, setFilterTab] = useState<FilterTab>("active");
  const [selectedGiveaway, setSelectedGiveaway] = useState<GiveawayItem | null>(
    null
  );
  const [previewWinner, setPreviewWinner] = useState<PostAuthor | null>(null);
  const [fullImage, setFullImage] = useState<string | null>(null);
  const [copiedCode, setCopiedCode] = useState(false);
  const [banner, setBanner] = useState<{ text: string; rewardSparks?: number } | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [justEndedIds, setJustEndedIds] = useState<string[]>([]);
  const [holdTooltip, setHoldTooltip] = useState<string | null>(null);
  const tooltipTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const autoDrawAttemptsRef = useRef<Record<string, { lastAt: number; attempts: number }>>({});
  const prevStatusMapRef = useRef<Record<string, string>>({});
  const openWallet = useWalletModalStore((s) => s.openWallet);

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

  const profileQ = useQuery({
    queryKey: ["user-profile"],
    queryFn: async () => (await userService.getProfile()).data,
  });
  const myAuthId = profileQ.data?.authId?._id ?? "";

  const giveawaysQ = useQuery({
    queryKey: ["giveaways"],
    queryFn: () => giveawayService.list(),
  });
  const walletQ = useQuery({
    queryKey: ["my-wallet"],
    queryFn: async () => (await walletService.getMyWallet()).data,
    staleTime: 15_000,
  });
  const dailyBonusQ = useQuery({
    queryKey: ["daily-bonus"],
    queryFn: async () => (await rewardsService.getDailyBonus()).data,
  });
  const referralQ = useQuery({
    queryKey: ["referral-me"],
    queryFn: async () => (await rewardsService.getReferralMe()).data,
  });

  const claimDailyMut = useMutation({
    mutationFn: async () => {
      const deviceId = await getDeviceFingerprint();
      return rewardsService.claimDailyBonus(deviceId);
    },
    onSuccess: (res) => {
      hapticSuccess();
      setBanner({
        text: "Claimed",
        rewardSparks: res.data.rewardSparks,
      });
      void queryClient.invalidateQueries({ queryKey: ["daily-bonus"] });
      void queryClient.invalidateQueries({ queryKey: ["my-wallet"] });
      void queryClient.invalidateQueries({ queryKey: ["giveaways"] });
    },
    onError: (err: { response?: { data?: { message?: string } }; message?: string }) => {
      hapticError();
      setBanner({
        text:
          err?.response?.data?.message || err?.message || "Could not claim bonus.",
      });
    },
  });

  const onRefresh = () => {
    hapticLight();
    void giveawaysQ.refetch();
    void dailyBonusQ.refetch();
    void referralQ.refetch();
    void queryClient.invalidateQueries({ queryKey: ["my-wallet"] });
  };

  const giveaways = giveawaysQ.data?.data ?? [];
  const meta = giveawaysQ.data?.meta;
  const sparksName = meta?.sparksName || "Sparks";
  const coinBalance = walletQ.data?.wallet?.coinBalance ?? meta?.coinBalance ?? 0;
  const sparksBalance = walletQ.data?.wallet?.sparksBalance ?? meta?.sparksBalance ?? 0;
  const rulesNotice =
    meta?.officialRulesNotice ||
    "No purchase necessary. Free daily Sparks available. Apple and Google are not sponsors.";

  const daily = dailyBonusQ.data;
  const referral = referralQ.data;

  // Live 1s countdown ticker whenever an active giveaway is within 24h (+60s buffer) of ending
  const needsLiveCountdown = giveaways.some((g) => {
    if (g.status !== "active") return false;
    const endMs = new Date(g.endAt).getTime();
    return Number.isFinite(endMs) && endMs - nowMs <= TWENTY_FOUR_HOURS_MS + 60_000;
  });

  useEffect(() => {
    if (!needsLiveCountdown) return;
    setNowMs(Date.now());
    const timer = setInterval(() => {
      setNowMs(Date.now());
    }, 1000);
    return () => clearInterval(timer);
  }, [needsLiveCountdown]);

  // Immediately trigger server auto-draw & keep card visible when countdown hits 00:00:00
  useEffect(() => {
    if (!giveaways.length) return;
    let shouldRefetch = false;
    const newlyEnded: string[] = [];

    for (const g of giveaways) {
      const prevStatus = prevStatusMapRef.current[g._id];
      if (
        prevStatus &&
        (prevStatus === "active" || prevStatus === "ended") &&
        g.status === "drawn" &&
        g.winners.length > 0
      ) {
        hapticSuccess();
        setBanner({
          text: `🏆 Winner announced for ${g.title}: ${g.winners[0]!.winnerName}!`,
        });
      }
      prevStatusMapRef.current[g._id] = g.status;

      const isEndedPendingDraw =
        g.status === "ended" && g.totalEntries > 0 && g.winners.length === 0;
      const endMs = new Date(g.endAt).getTime();
      const isActiveExpired =
        g.status === "active" && Number.isFinite(endMs) && endMs <= nowMs;

      if (isActiveExpired || isEndedPendingDraw) {
        if (!justEndedIds.includes(g._id)) {
          newlyEnded.push(g._id);
        }
        const rec = autoDrawAttemptsRef.current[g._id] ?? {
          lastAt: 0,
          attempts: 0,
        };
        if (
          !giveawaysQ.isFetching &&
          rec.attempts < 15 &&
          Date.now() - rec.lastAt >= 2000
        ) {
          autoDrawAttemptsRef.current[g._id] = {
            lastAt: Date.now(),
            attempts: rec.attempts + 1,
          };
          shouldRefetch = true;
        }
      }
    }

    if (newlyEnded.length > 0) {
      setJustEndedIds((prev) => Array.from(new Set([...prev, ...newlyEnded])));
    }
    if (shouldRefetch) {
      void giveawaysQ.refetch();
    }
  }, [nowMs, giveaways, giveawaysQ.isFetching, justEndedIds]);

  const filteredGiveaways = giveaways.filter((g) => {
    if (filterTab === "active") {
      return g.status === "active" || justEndedIds.includes(g._id);
    }
    if (filterTab === "scheduled") return g.status === "scheduled";
    return ["ended", "drawn", "prize_delivered"].includes(g.status);
  });

  const handleCopyReferral = async () => {
    if (!referral?.referralCode) return;
    const ok = await copyTextSafely(referral.referralCode);
    if (ok) {
      hapticSuccess();
      setCopiedCode(true);
      setTimeout(() => setCopiedCode(false), 1800);
    }
  };

  const handleShareReferral = async () => {
    if (!referral?.referralCode) return;
    hapticLight();
    await Share.share({
      message: `Join ECommunity with my invite code ${referral.referralCode} and earn bonus ${sparksName}.`,
    });
  };

  const navigateToChat = async (author: PostAuthor) => {
    try {
      hapticMedium();
      const res = await chatService.startOrGetChat(author.authId);
      if (res.data?._id) {
        router.push({
          pathname: "/chat/[id]",
          params: { id: res.data._id },
        });
      }
    } catch (err: unknown) {
      hapticError();
      Alert.alert(
        "Cannot Message",
        err instanceof Error ? err.message : "Could not start conversation."
      );
    }
  };

  return (
    <SafeAreaView style={styles.safeArea} edges={["top"]}>
      <View style={styles.topBar}>
        <Text style={styles.headerTitle}>Giveaway</Text>
        <WalletTopAction />
      </View>

      <ScrollView
        style={styles.container}
        contentContainerStyle={[
          styles.content,
          { paddingBottom: 104 + insets.bottom },
        ]}
        showsVerticalScrollIndicator={false}
        refreshControl={
          <RefreshControl
            refreshing={
              giveawaysQ.isRefetching ||
              dailyBonusQ.isRefetching ||
              referralQ.isRefetching
            }
            onRefresh={onRefresh}
            tintColor={COLORS.brandPrimary}
          />
        }
      >
        {banner ? (
          <View style={styles.bannerBox}>
            {banner.rewardSparks !== undefined ? (
              <View style={styles.inlineSparksRow}>
                <Text style={styles.bannerText}>
                  {banner.text} +{banner.rewardSparks}
                </Text>
                <SparksLogo size={13} />
              </View>
            ) : (
              <Text style={styles.bannerText}>{banner.text}</Text>
            )}
          </View>
        ) : null}

        {/* Daily Bonus Streak Card */}
        <View style={styles.card}>
          <View style={styles.rowBetween}>
            <View style={{ flex: 1 }}>
              <Text style={styles.cardTitle}>Daily Bonus</Text>
              {daily ? (
                <View style={styles.inlineSparksRow}>
                  <Text style={styles.cardSub}>
                    Streak Day {daily.currentStreak} · Next +{daily.nextRewardSparks}
                  </Text>
                  <SparksLogo size={12} />
                </View>
              ) : (
                <Text style={styles.cardSub}>Loading streak...</Text>
              )}
            </View>
            <TouchableOpacity
              activeOpacity={0.85}
              disabled={!daily?.canClaimToday || claimDailyMut.isPending}
              onPress={() => {
                hapticMedium();
                claimDailyMut.mutate();
              }}
              style={[
                styles.claimBtn,
                !daily?.canClaimToday && styles.claimBtnDisabled,
              ]}
            >
              {claimDailyMut.isPending ? (
                <ActivityIndicator size="small" color={COLORS.white} />
              ) : daily?.claimedToday ? (
                <Text
                  style={[
                    styles.claimBtnText,
                    !daily?.canClaimToday && styles.claimBtnTextDisabled,
                  ]}
                >
                  Claimed
                </Text>
              ) : (
                <View style={styles.inlineSparksRow}>
                  <Text
                    style={[
                      styles.claimBtnText,
                      !daily?.canClaimToday && styles.claimBtnTextDisabled,
                    ]}
                  >
                    Claim +{daily?.nextRewardSparks ?? 1}
                  </Text>
                  <SparksLogo
                    size={12}
                    color={
                      daily?.canClaimToday ? COLORS.white : COLORS.textSecondary
                    }
                  />
                </View>
              )}
            </TouchableOpacity>
          </View>

          {daily?.dayRewards?.length ? (
            <View style={styles.streakRow}>
              {daily.dayRewards.map((amt, idx) => {
                const dayNum = idx + 1;
                const filled = dayNum <= daily.currentStreak;
                return (
                  <View
                    key={dayNum}
                    style={[styles.streakPill, filled && styles.streakPillDone]}
                  >
                    <Text
                      style={[
                        styles.streakDayLabel,
                        filled && styles.streakTextDone,
                      ]}
                    >
                      D{dayNum}
                    </Text>
                    <View style={styles.streakRewardRow}>
                      <Text
                        style={[
                          styles.streakRewardLabel,
                          filled && styles.streakTextDone,
                        ]}
                      >
                        +{amt}
                      </Text>
                      <SparksLogo
                        size={10}
                        color={filled ? COLORS.brandPrimary : COLORS.textPrimary}
                      />
                    </View>
                  </View>
                );
              })}
            </View>
          ) : null}
        </View>

        {/* Refer & Earn Card */}
        <View style={styles.compactCard}>
          <View style={styles.rowBetween}>
            <View style={{ flex: 1 }}>
              <Text style={styles.compactCardTitle} numberOfLines={1}>
                {referral?.campaign?.campaignName || "Invite Friends"}
              </Text>
              <View style={styles.inlineSparksRow}>
                <Text style={styles.compactCardSub}>
                  +{referral?.campaign?.referrerRewardSparks ?? 5}
                </Text>
                <SparksLogo size={11} />
                <Text style={styles.compactCardSub}>per verified invite</Text>
              </View>
            </View>
            <View style={styles.refActions}>
              <TouchableOpacity
                onPress={handleCopyReferral}
                style={styles.iconPillBtn}
                hitSlop={6}
              >
                {copiedCode ? (
                  <Check size={13} color={COLORS.textPrimary} strokeWidth={2} />
                ) : (
                  <Copy size={13} color={COLORS.textPrimary} strokeWidth={1.75} />
                )}
                <Text style={styles.codeText}>
                  {referral?.referralCode || "------"}
                </Text>
              </TouchableOpacity>
              <TouchableOpacity
                onPress={handleShareReferral}
                style={styles.iconCircleBtn}
                hitSlop={6}
              >
                <Share2 size={14} color={COLORS.textPrimary} strokeWidth={1.75} />
              </TouchableOpacity>
            </View>
          </View>

          <View style={styles.refStatsRow}>
            <Text style={styles.refStat}>
              Confirmed{" "}
              <Text style={styles.refStatNum}>
                {referral?.stats?.confirmedCount ?? 0}
              </Text>
            </Text>
            <Text style={styles.refStatDot}>·</Text>
            <Text style={styles.refStat}>
              Pending{" "}
              <Text style={styles.refStatNum}>
                {referral?.stats?.pendingCount ?? 0}
              </Text>
            </Text>
            <Text style={styles.refStatDot}>·</Text>
            <View style={styles.inlineSparksRow}>
              <Text style={styles.refStat}>
                Earned{" "}
                <Text style={styles.refStatNum}>
                  {referral?.stats?.totalEarnedSparks ?? 0}
                </Text>
              </Text>
              <SparksLogo size={11} />
            </View>
          </View>
        </View>

        {/* Giveaways Section */}
        <View style={styles.sectionHeaderWrap}>
          {holdTooltip ? (
            <View pointerEvents="none" style={styles.holdTooltipWrap}>
              <View style={styles.holdTooltipPill}>
                <Text style={styles.holdTooltipText}>{holdTooltip}</Text>
              </View>
            </View>
          ) : null}
          <View style={styles.sectionHeaderRow}>
            <Text style={styles.sectionHeader}>Giveaways</Text>
            <View style={styles.tabRow}>
              {(
                [
                  { id: "active", label: "Active", Icon: Flame },
                  { id: "scheduled", label: "Soon", Icon: Clock },
                  { id: "winners", label: "Results", Icon: Trophy },
                ] as const
              ).map(({ id, label, Icon }) => {
                const active = filterTab === id;
                return (
                  <GuardedPressable
                    key={id}
                    holdLabel={label}
                    onHoldStart={showHoldTooltip}
                    onHoldEnd={hideHoldTooltip}
                    onPress={() => {
                      hapticSelection();
                      setFilterTab(id);
                    }}
                    style={[
                      styles.filterIconBtn,
                      active && styles.filterIconBtnActive,
                    ]}
                    accessibilityLabel={label}
                  >
                    <Icon
                      size={17}
                      color={active ? COLORS.brandPrimary : COLORS.textPrimary}
                      strokeWidth={2}
                    />
                  </GuardedPressable>
                );
              })}
            </View>
          </View>
        </View>

        {giveawaysQ.isLoading ? (
          <View style={styles.emptyCard}>
            <ActivityIndicator color={COLORS.brandPrimary} />
          </View>
        ) : filteredGiveaways.length === 0 ? (
          <View style={styles.emptyCard}>
            <View style={styles.emptyIcon}>
              <Gift size={22} color={COLORS.brandPrimary} strokeWidth={1.75} />
            </View>
            <Text style={styles.emptyTitle}>No giveaways here</Text>
            <Text style={styles.emptySub}>
              Check back soon or switch tabs above.
            </Text>
          </View>
        ) : (
          filteredGiveaways.map((g) => {
            const isSingle = g.maxEntriesPerUser === 1;
            const reachedCap =
              g.maxEntriesPerUser !== null &&
              g.maxEntriesPerUser !== undefined &&
              g.myEntries >= g.maxEntriesPerUser;
            const myWin = g.myWin;
            const endMs = new Date(g.endAt).getTime();
            const remainingMs = Number.isFinite(endMs) ? endMs - nowMs : Infinity;
            const showCountdown =
              g.status === "active" && remainingMs < TWENTY_FOUR_HOURS_MS;
            const isDrawingNow = g.status === "active" && remainingMs <= 0;
            const winChanceLabel = formatWinChance(g.myEntries, g.totalEntries);
            const statPills = (
              <View
                pointerEvents={g.gameplanScreenshot ? "none" : "auto"}
                style={
                  g.gameplanScreenshot
                    ? styles.imageStatsOverlay
                    : styles.inlineStatsRow
                }
                accessibilityLabel={`Total entries ${g.totalEntries}, my entries ${g.myEntries}, winning chance ${winChanceLabel}`}
              >
                <View
                  style={
                    g.gameplanScreenshot ? styles.overlayStatPill : styles.inlineStatPill
                  }
                >
                  <Text
                    style={
                      g.gameplanScreenshot
                        ? styles.overlayStatText
                        : styles.inlineStatText
                    }
                  >
                    🎟️ {g.totalEntries}
                  </Text>
                </View>
                <View
                  style={
                    g.gameplanScreenshot ? styles.overlayStatPill : styles.inlineStatPill
                  }
                >
                  <Text
                    style={
                      g.gameplanScreenshot
                        ? styles.overlayStatText
                        : styles.inlineStatText
                    }
                  >
                    👤 {g.myEntries}
                  </Text>
                </View>
                <View
                  style={
                    g.gameplanScreenshot ? styles.overlayStatPill : styles.inlineStatPill
                  }
                >
                  <Text
                    style={
                      g.gameplanScreenshot
                        ? styles.overlayStatText
                        : styles.inlineStatText
                    }
                  >
                    🎯 {winChanceLabel}
                  </Text>
                </View>
              </View>
            );

            return (
              <View key={g._id} style={styles.giveawayCard}>
                {g.gameplanScreenshot ? (
                  <View style={styles.gameplanWrap}>
                    <TouchableOpacity
                      activeOpacity={0.9}
                      onPress={() => {
                        hapticLight();
                        setFullImage(g.gameplanScreenshot!);
                      }}
                    >
                      <Image
                        source={{ uri: g.gameplanScreenshot }}
                        style={styles.gameplanImg}
                      />
                    </TouchableOpacity>
                    {statPills}
                  </View>
                ) : (
                  statPills
                )}

                <View style={styles.rowBetween}>
                  <View style={{ flex: 1 }}>
                    <Text style={styles.giveawayTitle} numberOfLines={1}>
                      {g.title}
                    </Text>
                    <Text style={styles.giveawayPrize} numberOfLines={1}>
                      {g.prizeSummary}
                    </Text>
                  </View>
                  <View style={styles.pricePill}>
                    {g.currencyMode === "coin_only" ? (
                      <View style={styles.inlineSparksRow}>
                        <CoinLogo size={11} />
                        <Text style={styles.pricePillText}>
                          {g.entryPriceCoins ?? 0}
                        </Text>
                      </View>
                    ) : g.entryPriceSparks === 0 ? (
                      <Text style={styles.pricePillText}>Free</Text>
                    ) : (
                      <View style={styles.inlineSparksRow}>
                        <SparksLogo size={11} />
                        <Text style={styles.pricePillText}>
                          {g.entryPriceSparks}
                        </Text>
                        {(g.entryPriceCoins ?? 0) > 0 || g.entryPriceSparks % 10 === 0 ? (
                          <>
                            <Text style={styles.pricePillText}>/</Text>
                            <CoinLogo size={11} />
                            <Text style={styles.pricePillText}>
                              {g.entryPriceCoins ?? g.entryPriceSparks / 10}
                            </Text>
                          </>
                        ) : null}
                      </View>
                    )}
                  </View>
                </View>

                {g.efootballId ? (
                  <Text style={styles.metaLine} numberOfLines={1}>
                    ID: <Text style={styles.metaNum}>{g.efootballId}</Text>
                  </Text>
                ) : null}
                {g.description ? (
                  <Text style={styles.descText} numberOfLines={2}>
                    {g.description}
                  </Text>
                ) : null}

                {g.winners.length > 0 ? (
                  <View style={styles.winnersList}>
                    <Text style={styles.winnersHeader}>
                      🏆 {g.winners.length > 1 ? "Winners Announced" : "Winner Announced"}
                    </Text>
                    {g.winners.map((w) => {
                      const initial = (w.winnerName?.[0] || "P").toUpperCase();
                      const isMeWinner = Boolean(
                        myAuthId && w.winnerAuthId === myAuthId
                      );
                      return (
                        <TouchableOpacity
                          key={w._id}
                          activeOpacity={0.8}
                          onPress={() => {
                            hapticLight();
                            setPreviewWinner(winnerToPostAuthor(w));
                          }}
                          style={styles.winnerRowCard}
                          accessibilityLabel={`View winner ${w.winnerName} profile`}
                        >
                          {w.winnerImage ? (
                            <Image
                              source={{ uri: w.winnerImage }}
                              style={styles.winnerAvatar}
                            />
                          ) : (
                            <View style={styles.winnerAvatarFallback}>
                              <Text style={styles.winnerAvatarText}>
                                {initial}
                              </Text>
                            </View>
                          )}
                          <View style={{ flex: 1 }}>
                            <Text style={styles.winnerNameText} numberOfLines={1}>
                              {w.winnerName}{" "}
                              {w.winnerBadge || "🏆"}
                              {isMeWinner ? " (You)" : ""}
                            </Text>
                            <Text style={styles.winnerSubText} numberOfLines={1}>
                              #{w.rank} · Ticket #{w.winningTicket} ·{" "}
                              {w.status.replace("_", " ")}
                            </Text>
                          </View>
                          <View style={styles.winnerProfilePill}>
                            <Text style={styles.winnerProfileText}>Profile</Text>
                            <ChevronRight
                              size={12}
                              color={COLORS.brandPrimary}
                              strokeWidth={2.2}
                            />
                          </View>
                        </TouchableOpacity>
                      );
                    })}
                  </View>
                ) : g.status === "ended" ? (
                  <View style={styles.drawingNoticeBox}>
                    <Text style={styles.drawingNoticeText}>
                      {g.totalEntries > 0
                        ? "⏳ Announcing winner..."
                        : "Ended with no eligible entries"}
                    </Text>
                  </View>
                ) : null}

                {myWin ? (
                  <View style={styles.winBox}>
                    <Text style={styles.winTitle}>
                      You won (Ticket #{myWin.winningTicket}) 🏆
                    </Text>
                    <Text style={styles.winSub}>
                      Status: {myWin.status.replace("_", " ")} · Deadline{" "}
                      {formatLocalDateTime(myWin.claimDeadlineAt)}
                    </Text>

                    {myWin.chatId ? (
                      <TouchableOpacity
                        onPress={() => {
                          hapticLight();
                          router.push(`/chat/${myWin.chatId}`);
                        }}
                        style={styles.chatBtn}
                      >
                        <MessageCircle
                          size={14}
                          color={COLORS.textPrimary}
                          strokeWidth={1.75}
                        />
                        <Text style={styles.chatBtnText}>Open Admin Chat</Text>
                      </TouchableOpacity>
                    ) : null}
                  </View>
                ) : null}

                <View style={styles.cardFooterRow}>
                  <View style={styles.cardMetaCol}>
                    {showCountdown ? (
                      <View style={styles.countdownPill}>
                        <Text style={styles.countdownText}>
                          {isDrawingNow
                            ? "⏳ Drawing winner..."
                            : `⏳ ${formatCountdown(remainingMs)} left`}
                        </Text>
                      </View>
                    ) : (
                      <Text style={styles.timeText} numberOfLines={1}>
                        {g.status === "scheduled"
                          ? `Starts ${formatCompactDateTime(g.startAt)}`
                          : g.status === "active"
                          ? `Ends ${formatCompactDateTime(g.endAt)}`
                          : `Ended ${formatCompactDateTime(g.endAt)}`}
                      </Text>
                    )}
                    {isSingle ? (
                      <Text style={styles.metaLine} numberOfLines={1}>
                        1 entry per user
                      </Text>
                    ) : null}
                  </View>

                  {g.status === "active" ? (
                    <TouchableOpacity
                      activeOpacity={0.85}
                      disabled={reachedCap || isDrawingNow}
                      onPress={() => {
                        hapticMedium();
                        setSelectedGiveaway(g);
                      }}
                      style={[
                        styles.enterBtn,
                        (reachedCap || isDrawingNow) && styles.enterBtnDisabled,
                      ]}
                    >
                      {isDrawingNow ? (
                        <Text
                          style={[
                            styles.enterBtnText,
                            styles.enterBtnTextDisabled,
                          ]}
                        >
                          Drawing...
                        </Text>
                      ) : reachedCap ? (
                        <Text
                          style={[
                            styles.enterBtnText,
                            styles.enterBtnTextDisabled,
                          ]}
                        >
                          Entered
                        </Text>
                      ) : g.currencyMode === "coin_only" ? (
                        <View style={styles.enterBtnInner}>
                          <Text style={styles.enterBtnText}>
                            Enter · {g.entryPriceCoins ?? 0}
                          </Text>
                          <CoinLogo size={13} color={COLORS.white} />
                        </View>
                      ) : g.entryPriceSparks === 0 ? (
                        <Text style={styles.enterBtnText}>Enter Free</Text>
                      ) : (
                        <View style={styles.enterBtnInner}>
                          <Text style={styles.enterBtnText}>
                            Enter · {g.entryPriceSparks}
                          </Text>
                          <SparksLogo size={13} color={COLORS.white} />
                        </View>
                      )}
                    </TouchableOpacity>
                  ) : null}
                </View>
              </View>
            );
          })
        )}

        <View style={styles.footerRulesRow}>
          <SparksLogo size={12} />
          <Text style={styles.footerRules}>{rulesNotice}</Text>
        </View>
      </ScrollView>

      <GiveawayEntrySheet
        giveaway={selectedGiveaway}
        coinBalance={coinBalance}
        sparksBalance={sparksBalance}
        sparksPerCoin={meta?.sparksPerCoin ?? walletQ.data?.config?.sparksPerCoin ?? 10}
        officialRulesNotice={rulesNotice}
        onClose={() => setSelectedGiveaway(null)}
        onSuccess={(msg) => setBanner({ text: msg })}
        onTopUp={() => openWallet("topup")}
      />

      <FullScreenImageModal
        imageUri={fullImage}
        onClose={() => setFullImage(null)}
      />

      <PlayerPreviewModal
        author={previewWinner}
        isMe={Boolean(myAuthId && previewWinner?.authId === myAuthId)}
        onClose={() => setPreviewWinner(null)}
        onMessage={navigateToChat}
        onViewOwnProfile={() => {
          hapticLight();
          router.push("/(tabs)/profile");
        }}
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
    paddingHorizontal: SPACING.lg,
    paddingTop: SPACING.sm,
    gap: SPACING.base,
  },
  bannerBox: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    paddingHorizontal: SPACING.base,
    paddingVertical: 10,
  },
  bannerText: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textPrimary,
  },
  card: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: SPACING.base,
    gap: SPACING.md,
  },
  compactCard: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: 12,
    gap: 8,
  },
  compactCardTitle: {
    fontSize: 14.5,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  compactCardSub: {
    fontSize: 11.5,
    color: COLORS.textSecondary,
    marginTop: 1,
    fontVariant: ["tabular-nums"],
  },
  rowBetween: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: SPACING.md,
  },
  inlineSparksRow: {
    flexDirection: "row",
    alignItems: "center",
    flexWrap: "wrap",
    gap: 4,
  },
  streakRewardRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 2,
  },
  cardTitle: {
    fontSize: 16,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  cardSub: {
    fontSize: 12,
    color: COLORS.textSecondary,
    marginTop: 2,
    fontVariant: ["tabular-nums"],
  },
  claimBtn: {
    backgroundColor: COLORS.brandPrimary,
    borderRadius: RADII.pill,
    paddingHorizontal: 16,
    minHeight: 38,
    alignItems: "center",
    justifyContent: "center",
  },
  claimBtnDisabled: {
    backgroundColor: COLORS.bgPrimary,
  },
  claimBtnText: {
    fontSize: 13,
    fontWeight: "700",
    color: COLORS.white,
    fontVariant: ["tabular-nums"],
  },
  claimBtnTextDisabled: {
    color: COLORS.textSecondary,
  },
  streakRow: {
    flexDirection: "row",
    gap: 6,
  },
  streakPill: {
    flex: 1,
    backgroundColor: COLORS.bgPrimary,
    borderRadius: RADII.sm,
    paddingVertical: 6,
    alignItems: "center",
  },
  streakPillDone: {
    backgroundColor: COLORS.brandTint,
  },
  streakDayLabel: {
    fontSize: 10,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  streakRewardLabel: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  streakTextDone: {
    color: COLORS.brandPrimary,
  },
  refActions: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  iconPillBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    backgroundColor: COLORS.bgPrimary,
    borderRadius: RADII.pill,
    paddingHorizontal: 10,
    paddingVertical: 6,
  },
  codeText: {
    fontSize: 11.5,
    fontWeight: "700",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  iconCircleBtn: {
    width: 30,
    height: 30,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
    alignItems: "center",
    justifyContent: "center",
  },
  refStatsRow: {
    flexDirection: "row",
    alignItems: "center",
    flexWrap: "wrap",
    gap: 6,
  },
  refStat: {
    fontSize: 11.5,
    color: COLORS.textSecondary,
  },
  refStatDot: {
    fontSize: 11.5,
    color: COLORS.textMutedSpec,
  },
  refStatNum: {
    fontWeight: "700",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  sectionHeaderWrap: {
    position: "relative",
    marginTop: 4,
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
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: RADII.pill,
  },
  holdTooltipText: {
    color: COLORS.white,
    fontSize: 11,
    fontWeight: "600",
  },
  sectionHeaderRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  sectionHeader: {
    fontSize: 18,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  tabRow: {
    flexDirection: "row",
    gap: 8,
  },
  filterIconBtn: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  filterIconBtnActive: {
    backgroundColor: COLORS.brandTint,
  },
  emptyCard: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: SPACING.xl,
    alignItems: "center",
  },
  emptyIcon: {
    width: 44,
    height: 44,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: SPACING.sm,
  },
  emptyTitle: {
    fontSize: 15,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  emptySub: {
    fontSize: 12,
    color: COLORS.textSecondary,
    marginTop: 4,
  },
  giveawayCard: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: 12,
    gap: 8,
  },
  gameplanWrap: {
    position: "relative",
    borderRadius: RADII.sm,
    overflow: "hidden",
  },
  gameplanImg: {
    width: "100%",
    height: 144,
    borderRadius: RADII.sm,
    backgroundColor: COLORS.bgPrimary,
  },
  imageStatsOverlay: {
    position: "absolute",
    top: 8,
    left: 8,
    right: 8,
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
  },
  overlayStatPill: {
    backgroundColor: "rgba(15, 23, 42, 0.78)",
    borderRadius: RADII.pill,
    paddingHorizontal: 8,
    paddingVertical: 4,
  },
  overlayStatText: {
    fontSize: 11.5,
    fontWeight: "700",
    color: COLORS.white,
    fontVariant: ["tabular-nums"],
  },
  inlineStatsRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
  },
  inlineStatPill: {
    backgroundColor: COLORS.bgPrimary,
    borderRadius: RADII.pill,
    paddingHorizontal: 8,
    paddingVertical: 4,
  },
  inlineStatText: {
    fontSize: 11.5,
    fontWeight: "700",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  countdownPill: {
    alignSelf: "flex-start",
    backgroundColor: COLORS.brandTint,
    borderRadius: RADII.pill,
    paddingHorizontal: 9,
    paddingVertical: 4,
  },
  countdownText: {
    fontSize: 11.5,
    fontWeight: "800",
    color: COLORS.brandPrimary,
    fontVariant: ["tabular-nums"],
  },
  drawingNoticeBox: {
    backgroundColor: COLORS.brandTint,
    borderRadius: RADII.sm,
    paddingHorizontal: 10,
    paddingVertical: 8,
  },
  drawingNoticeText: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  giveawayTitle: {
    fontSize: 15,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  giveawayPrize: {
    fontSize: 12,
    color: COLORS.textSecondary,
    marginTop: 1,
  },
  pricePill: {
    backgroundColor: COLORS.bgPrimary,
    borderRadius: RADII.pill,
    paddingHorizontal: 9,
    paddingVertical: 4,
  },
  pricePillText: {
    fontSize: 11.5,
    fontWeight: "700",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  descText: {
    fontSize: 12,
    lineHeight: 16,
    color: COLORS.textSecondary,
  },
  cardFooterRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: SPACING.sm,
    paddingTop: 2,
  },
  cardMetaCol: {
    flex: 1,
    gap: 2,
  },
  metaLine: {
    fontSize: 11.5,
    color: COLORS.textSecondary,
  },
  metaNum: {
    fontWeight: "700",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  timeText: {
    fontSize: 11.5,
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
  },
  winBox: {
    backgroundColor: COLORS.bgPrimary,
    borderRadius: RADII.sm,
    padding: SPACING.md,
    gap: 8,
  },
  winTitle: {
    fontSize: 14,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  winSub: {
    fontSize: 12,
    color: COLORS.textSecondary,
  },
  chatBtn: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.pill,
    paddingVertical: 8,
  },
  chatBtnText: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.textPrimary,
  },
  winnersList: {
    backgroundColor: COLORS.bgPrimary,
    borderRadius: RADII.sm,
    padding: 10,
    gap: 8,
  },
  winnersHeader: {
    fontSize: 12,
    fontWeight: "800",
    color: COLORS.brandPrimary,
    letterSpacing: 0.2,
  },
  winnerRowCard: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    paddingHorizontal: 10,
    paddingVertical: 8,
  },
  winnerAvatar: {
    width: 34,
    height: 34,
    borderRadius: 17,
    backgroundColor: COLORS.bgPrimary,
  },
  winnerAvatarFallback: {
    width: 34,
    height: 34,
    borderRadius: 17,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
  },
  winnerAvatarText: {
    fontSize: 14,
    fontWeight: "800",
    color: COLORS.brandPrimary,
  },
  winnerNameText: {
    fontSize: 13,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  winnerSubText: {
    fontSize: 11,
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
    marginTop: 1,
  },
  winnerProfilePill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 2,
    backgroundColor: COLORS.brandTint,
    borderRadius: RADII.pill,
    paddingHorizontal: 8,
    paddingVertical: 4,
  },
  winnerProfileText: {
    fontSize: 11,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  enterBtn: {
    backgroundColor: COLORS.brandPrimary,
    borderRadius: RADII.pill,
    minHeight: 34,
    paddingHorizontal: 14,
    paddingVertical: 7,
    alignItems: "center",
    justifyContent: "center",
    flexShrink: 0,
  },
  enterBtnInner: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
  },
  enterBtnDisabled: {
    backgroundColor: COLORS.bgPrimary,
  },
  enterBtnText: {
    fontSize: 12.5,
    fontWeight: "700",
    color: COLORS.white,
    fontVariant: ["tabular-nums"],
  },
  enterBtnTextDisabled: {
    color: COLORS.textSecondary,
  },
  footerRulesRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    paddingHorizontal: SPACING.sm,
  },
  footerRules: {
    flexShrink: 1,
    fontSize: 11,
    lineHeight: 16,
    color: COLORS.textSecondary,
    textAlign: "center",
  },
});
