import { useEffect, useState } from "react";
import {
  ActivityIndicator,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Minus, Plus, X } from "lucide-react-native";
import { SwipeableBottomSheet } from "@/components/common/SwipeableBottomSheet";
import { CoinLogo } from "@/components/wallet/CoinLogo";
import { SparksLogo } from "@/components/wallet/SparksLogo";
import { giveawayService } from "@/services/giveawayService";
import { useWalletModalStore } from "@/store/walletModalStore";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { GiveawayItem } from "@/types";
import { getDeviceFingerprint } from "@/utils/deviceId";
import {
  hapticError,
  hapticLight,
  hapticMedium,
  hapticSelection,
  hapticSuccess,
  hapticWarning,
} from "@/utils/haptics";
import { containsEmoji } from "@/utils/textValidators";

interface Props {
  giveaway: GiveawayItem | null;
  coinBalance: number;
  sparksBalance: number;
  sparksPerCoin?: number;
  officialRulesNotice: string;
  onClose: () => void;
  onSuccess: (message: string) => void;
  onTopUp?: () => void;
}

function makeUuid(): string {
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

export function GiveawayEntrySheet({
  giveaway,
  coinBalance,
  sparksBalance,
  sparksPerCoin = 10,
  officialRulesNotice,
  onClose,
  onSuccess,
  onTopUp,
}: Props) {
  const queryClient = useQueryClient();
  const openWallet = useWalletModalStore((s) => s.openWallet);
  const [entryCount, setEntryCount] = useState(1);
  const [payWith, setPayWith] = useState<"SPARKS" | "COIN">("SPARKS");
  const [userEfootballId, setUserEfootballId] = useState("");
  const [idemKey, setIdemKey] = useState(() => makeUuid());
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (giveaway) {
      setEntryCount(1);
      setPayWith(giveaway.currencyMode === "coin_only" ? "COIN" : "SPARKS");
      setUserEfootballId("");
      setIdemKey(makeUuid());
      setErrorMsg(null);
    }
  }, [giveaway?._id]);

  const isSingleEntry = giveaway?.maxEntriesPerUser === 1;
  const maxAllowed = giveaway?.maxEntriesPerUser
    ? Math.max(0, giveaway.maxEntriesPerUser - giveaway.myEntries)
    : giveaway?.maxEntriesPerRequest ?? 100;
  const maxStep = Math.max(
    1,
    Math.min(giveaway?.maxEntriesPerRequest ?? 100, maxAllowed)
  );
  const isCoinOnly = giveaway?.currencyMode === "coin_only";
  const priceSparks = giveaway?.entryPriceSparks ?? 0;
  const safeSparksPerCoin = Math.max(1, sparksPerCoin);
  const priceCoins =
    giveaway?.entryPriceCoins ??
    (priceSparks > 0 && priceSparks % safeSparksPerCoin === 0
      ? priceSparks / safeSparksPerCoin
      : 0);
  const isFree = isCoinOnly ? priceCoins === 0 : priceSparks === 0;
  const canToggleCoin = !isCoinOnly && !isFree && priceCoins > 0;
  const activeCurrency: "SPARKS" | "COIN" = isCoinOnly
    ? "COIN"
    : canToggleCoin
    ? payWith
    : "SPARKS";
  const unitCost = activeCurrency === "COIN" ? priceCoins : priceSparks;
  const totalCost = isFree ? 0 : unitCost * entryCount;
  const activeBalance = activeCurrency === "COIN" ? coinBalance : sparksBalance;
  const insufficient = totalCost > activeBalance;
  const shortfall = Math.max(0, totalCost - activeBalance);
  const hasInsufficientError =
    insufficient || /insufficient|not enough/i.test(errorMsg ?? "");

  const enterMutation = useMutation({
    mutationFn: async () => {
      if (!giveaway) throw new Error("No giveaway selected");
      const deviceId = await getDeviceFingerprint();
      return giveawayService.enter(giveaway._id, {
        entryCount,
        payWith: activeCurrency,
        idempotencyKey: idemKey,
        deviceId,
        userEfootballId: userEfootballId.trim() || null,
      });
    },
    onSuccess: (res) => {
      hapticSuccess();
      void queryClient.invalidateQueries({ queryKey: ["my-wallet"] });
      void queryClient.invalidateQueries({ queryKey: ["giveaways"] });
      void queryClient.invalidateQueries({ queryKey: ["daily-bonus"] });
      void queryClient.invalidateQueries({ queryKey: ["referral-me"] });
      onSuccess(
        `Confirmed ${entryCount} ${entryCount === 1 ? "entry" : "entries"} (${
          res.data.myEntries
        } total).`
      );
      onClose();
    },
    onError: (err: {
      response?: { data?: { message?: string } };
      message?: string;
    }) => {
      hapticError();
      setErrorMsg(
        err?.response?.data?.message || err?.message || "Could not submit entry."
      );
    },
  });

  const handleGoToTopUp = () => {
    hapticMedium();
    onClose();
    setTimeout(() => {
      if (onTopUp) {
        onTopUp();
      } else {
        openWallet("topup");
      }
    }, 220);
  };

  const handleConfirm = () => {
    if (!giveaway) return;
    if (containsEmoji(userEfootballId)) {
      hapticError();
      setErrorMsg("eFootball ID cannot contain emojis.");
      return;
    }
    if (insufficient) {
      hapticWarning();
      setErrorMsg("Not enough balance. Top up or claim Daily Bonus first.");
      return;
    }
    hapticMedium();
    setErrorMsg(null);
    enterMutation.mutate();
  };

  const header = (
    <View style={styles.header}>
      <View style={{ flex: 1 }}>
        <Text style={styles.title} numberOfLines={1}>
          {giveaway?.title || "Enter Giveaway"}
        </Text>
        <Text style={styles.subtitle} numberOfLines={1}>
          {giveaway?.prizeSummary}
        </Text>
      </View>
      <TouchableOpacity
        onPress={() => {
          hapticLight();
          onClose();
        }}
        hitSlop={10}
        style={styles.closeBtn}
      >
        <X size={18} color={COLORS.textPrimary} strokeWidth={2} />
      </TouchableOpacity>
    </View>
  );

  return (
    <SwipeableBottomSheet
      visible={Boolean(giveaway)}
      onClose={onClose}
      header={header}
      heightRatio={0.72}
    >
      <View style={styles.body}>
        <View style={styles.summaryCard}>
          <View style={styles.rowBetween}>
            <Text style={styles.mutedLabel}>Entries</Text>
            {isSingleEntry ? (
              <Text style={styles.singleLabel}>1 entry max per user</Text>
            ) : (
              <View style={styles.stepper}>
                <TouchableOpacity
                  onPress={() => {
                    hapticSelection();
                    setEntryCount((c) => Math.max(1, c - 1));
                  }}
                  disabled={entryCount <= 1}
                  style={styles.stepBtn}
                >
                  <Minus size={14} color={COLORS.textPrimary} strokeWidth={2} />
                </TouchableOpacity>
                <Text style={styles.stepValue}>{entryCount}</Text>
                <TouchableOpacity
                  onPress={() => {
                    hapticSelection();
                    setEntryCount((c) => Math.min(maxStep, c + 1));
                  }}
                  disabled={entryCount >= maxStep}
                  style={styles.stepBtn}
                >
                  <Plus size={14} color={COLORS.textPrimary} strokeWidth={2} />
                </TouchableOpacity>
              </View>
            )}
          </View>

          {canToggleCoin ? (
            <View style={styles.rowBetween}>
              <Text style={styles.mutedLabel}>Pay with</Text>
              <View style={styles.currencyToggle}>
                <TouchableOpacity
                  onPress={() => {
                    hapticSelection();
                    setPayWith("SPARKS");
                    setErrorMsg(null);
                  }}
                  style={[
                    styles.currPill,
                    activeCurrency === "SPARKS" && styles.currPillActive,
                  ]}
                >
                  <SparksLogo size={12} />
                  <Text
                    style={[
                      styles.currPillText,
                      activeCurrency === "SPARKS" && styles.currPillTextActive,
                    ]}
                  >
                    {priceSparks * entryCount}
                  </Text>
                </TouchableOpacity>
                <TouchableOpacity
                  onPress={() => {
                    hapticSelection();
                    setPayWith("COIN");
                    setErrorMsg(null);
                  }}
                  style={[
                    styles.currPill,
                    activeCurrency === "COIN" && styles.currPillActive,
                  ]}
                >
                  <CoinLogo size={12} />
                  <Text
                    style={[
                      styles.currPillText,
                      activeCurrency === "COIN" && styles.currPillTextActive,
                    ]}
                  >
                    {priceCoins * entryCount}
                  </Text>
                </TouchableOpacity>
              </View>
            </View>
          ) : null}

          <View style={styles.rowBetween}>
            <Text style={styles.mutedLabel}>Cost</Text>
            {totalCost === 0 ? (
              <Text style={styles.costValue}>Free</Text>
            ) : (
              <View style={styles.inlineSparksRow}>
                <Text style={styles.costValue}>{totalCost}</Text>
                {activeCurrency === "COIN" ? (
                  <CoinLogo size={13} />
                ) : (
                  <SparksLogo size={13} />
                )}
              </View>
            )}
          </View>

          <View style={styles.rowBetween}>
            <Text style={styles.mutedLabel}>Balance</Text>
            <View style={styles.inlineSparksRow}>
              <Text style={styles.balanceValue}>
                {activeBalance.toLocaleString()}
              </Text>
              {activeCurrency === "COIN" ? (
                <CoinLogo size={12} />
              ) : (
                <SparksLogo size={12} />
              )}
            </View>
          </View>
        </View>

        <View style={styles.inputGroup}>
          <Text style={styles.inputLabel}>Your eFootball ID (optional)</Text>
          <TextInput
            value={userEfootballId}
            onChangeText={setUserEfootballId}
            placeholder="ASAA-000-000-000"
            placeholderTextColor={COLORS.textMutedSpec}
            style={styles.input}
            autoCapitalize="characters"
            autoCorrect={false}
          />
        </View>

        <Text style={styles.rulesText}>{officialRulesNotice}</Text>

        {hasInsufficientError ? (
          <View style={styles.insufficientCard}>
            <AlertTriangle
              size={16}
              color={COLORS.brandPrimary}
              strokeWidth={2}
            />
            <View style={styles.insufficientTextWrap}>
              <View style={styles.inlineSparksRow}>
                <Text style={styles.insufficientTitle}>Insufficient</Text>
                {activeCurrency === "COIN" ? (
                  <CoinLogo size={13} />
                ) : (
                  <SparksLogo size={13} />
                )}
              </View>
              <View style={styles.inlineSparksRow}>
                <Text style={styles.insufficientSub}>
                  {shortfall > 0
                    ? `Need ${shortfall.toLocaleString()} more`
                    : "Top up"}
                </Text>
                {shortfall > 0 ? (
                  activeCurrency === "COIN" ? (
                    <CoinLogo size={11} />
                  ) : (
                    <SparksLogo size={11} />
                  )
                ) : null}
              </View>
            </View>
          </View>
        ) : errorMsg ? (
          <Text style={styles.errorText}>{errorMsg}</Text>
        ) : null}

        {hasInsufficientError ? (
          <TouchableOpacity
            activeOpacity={0.85}
            onPress={handleGoToTopUp}
            style={styles.confirmBtn}
          >
            <View style={styles.inlineSparksRow}>
              <Text style={styles.confirmBtnText}>Top Up</Text>
              <CoinLogo size={15} color={COLORS.white} />
            </View>
          </TouchableOpacity>
        ) : (
          <TouchableOpacity
            activeOpacity={0.85}
            disabled={enterMutation.isPending}
            onPress={handleConfirm}
            style={[
              styles.confirmBtn,
              enterMutation.isPending && styles.confirmBtnDisabled,
            ]}
          >
            {enterMutation.isPending ? (
              <ActivityIndicator size="small" color={COLORS.white} />
            ) : totalCost === 0 ? (
              <Text style={styles.confirmBtnText}>Confirm Free Entry</Text>
            ) : (
              <View style={styles.inlineSparksRow}>
                <Text style={styles.confirmBtnText}>
                  Spend {totalCost}
                </Text>
                {activeCurrency === "COIN" ? (
                  <CoinLogo size={15} color={COLORS.white} />
                ) : (
                  <SparksLogo size={15} color={COLORS.white} />
                )}
              </View>
            )}
          </TouchableOpacity>
        )}
      </View>
    </SwipeableBottomSheet>
  );
}

const styles = StyleSheet.create({
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: SPACING.lg,
    paddingBottom: SPACING.md,
    gap: SPACING.md,
  },
  title: {
    fontSize: 18,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  subtitle: {
    fontSize: 13,
    color: COLORS.textSecondary,
    marginTop: 2,
  },
  closeBtn: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  body: {
    paddingHorizontal: SPACING.lg,
    paddingBottom: SPACING.xl,
    gap: SPACING.base,
  },
  summaryCard: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: SPACING.base,
    gap: SPACING.md,
  },
  rowBetween: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  inlineSparksRow: {
    flexDirection: "row",
    alignItems: "center",
    flexWrap: "wrap",
    gap: 4,
  },
  mutedLabel: {
    fontSize: 13,
    color: COLORS.textSecondary,
  },
  singleLabel: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textPrimary,
  },
  costValue: {
    fontSize: 14,
    fontWeight: "700",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  balanceValue: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
  },
  stepper: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.md,
    backgroundColor: COLORS.bgPrimary,
    borderRadius: RADII.pill,
    paddingHorizontal: SPACING.sm,
    paddingVertical: 4,
  },
  stepBtn: {
    width: 28,
    height: 28,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  stepValue: {
    fontSize: 15,
    fontWeight: "700",
    color: COLORS.textPrimary,
    minWidth: 20,
    textAlign: "center",
    fontVariant: ["tabular-nums"],
  },
  currencyToggle: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  currPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
  },
  currPillActive: {
    backgroundColor: COLORS.brandTint,
  },
  currPillText: {
    fontSize: 12.5,
    fontWeight: "700",
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
  },
  currPillTextActive: {
    color: COLORS.brandPrimary,
    fontWeight: "800",
  },
  inputGroup: {
    gap: 6,
  },
  inputLabel: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  input: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.input,
    paddingHorizontal: SPACING.base,
    paddingVertical: 12,
    fontSize: 14,
    color: COLORS.textPrimary,
  },
  rulesText: {
    fontSize: 11,
    lineHeight: 16,
    color: COLORS.textSecondary,
  },
  insufficientCard: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: SPACING.sm,
    backgroundColor: COLORS.brandTint,
    borderRadius: RADII.sm,
    padding: SPACING.md,
  },
  insufficientTextWrap: {
    flex: 1,
    gap: 2,
  },
  insufficientTitle: {
    fontSize: 13,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  insufficientSub: {
    fontSize: 12,
    fontWeight: "500",
    color: COLORS.textPrimary,
  },
  errorText: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.brandPrimary,
  },
  confirmBtn: {
    backgroundColor: COLORS.brandPrimary,
    borderRadius: RADII.pill,
    minHeight: 48,
    alignItems: "center",
    justifyContent: "center",
  },
  confirmBtnDisabled: {
    opacity: 0.5,
  },
  confirmBtnText: {
    fontSize: 15,
    fontWeight: "700",
    color: COLORS.white,
  },
});
