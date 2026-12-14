import { useEffect, useState } from "react";
import {
  ActivityIndicator,
  Keyboard,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { useRouter } from "expo-router";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowDownLeft,
  ArrowUpRight,
  CalendarClock,
  Check,
  ChevronRight,
  Copy,
  Info,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react-native";
import { SwipeableBottomSheet } from "@/components/common/SwipeableBottomSheet";
import { CoinLogo } from "@/components/wallet/CoinLogo";
import { SparksEarnGuidePanel } from "@/components/wallet/SparksEarnGuidePanel";
import { SparksLogo } from "@/components/wallet/SparksLogo";
import { walletService } from "@/services/walletService";
import { WalletModalTab } from "@/store/walletModalStore";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import {
  CoinLedgerItem,
  MyWalletPayload,
  TopUpRequestItem,
  WithdrawRequestItem,
} from "@/types";
import { copyTextSafely } from "@/utils/clipboard";
import { formatLocalDateTime, formatRelativeTime } from "@/utils/dateTime";
import { getDeviceFingerprint } from "@/utils/deviceId";
import {
  hapticError,
  hapticLight,
  hapticMedium,
  hapticSelection,
  hapticSuccess,
} from "@/utils/haptics";

type WalletTab = WalletModalTab;

interface WalletModalProps {
  visible: boolean;
  initialTab?: WalletTab;
  openNonce?: number;
  data?: MyWalletPayload;
  loading: boolean;
  refetching: boolean;
  onRefresh: () => void;
  onClose: () => void;
}

function makeUuid(): string {
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

function getApiError(err: unknown, fallback: string): string {
  const e = err as { response?: { data?: { message?: string } }; message?: string };
  return e?.response?.data?.message || e?.message || fallback;
}

export function WalletModal({
  visible,
  initialTab = "history",
  openNonce = 0,
  data,
  loading,
  refetching,
  onRefresh,
  onClose,
}: WalletModalProps) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [activeTab, setActiveTab] = useState<WalletTab>(initialTab);
  const [showSparksGuide, setShowSparksGuide] = useState(false);

  const sparksGuide = data?.sparksEarningGuide;
  const sparksMethods = sparksGuide?.methods ?? [];
  const dailyPromoCap = sparksGuide?.dailyPromoCapSparks ?? 0;

  useEffect(() => {
    if (visible) {
      setActiveTab(initialTab);
      setShowSparksGuide(false);
    }
  }, [visible, initialTab, openNonce]);

  useEffect(() => {
    if (sparksMethods.length === 0 && showSparksGuide) {
      setShowSparksGuide(false);
    }
  }, [sparksMethods.length, showSparksGuide]);
  const [copiedBkash, setCopiedBkash] = useState(false);

  const [senderNumber, setSenderNumber] = useState("");
  const [trxId, setTrxId] = useState("");
  const [amountBdt, setAmountBdt] = useState("");
  const [idemKey, setIdemKey] = useState(() => makeUuid());
  const [formError, setFormError] = useState<string | null>(null);
  const [formSuccess, setFormSuccess] = useState<string | null>(null);

  // Withdraw form state (COIN only)
  const [wdReceiverNumber, setWdReceiverNumber] = useState("");
  const [wdAmountCoins, setWdAmountCoins] = useState("");
  const [wdIdemKey, setWdIdemKey] = useState(() => makeUuid());
  const [wdError, setWdError] = useState<string | null>(null);
  const [ledgerFilter, setLedgerFilter] = useState<"ALL" | "COIN" | "SPARKS">("ALL");

  const bdtPerCoin = data?.config?.bdtPerCoin || 1;
  const sparksPerCoin = data?.config?.sparksPerCoin || 10;
  const bkashNumber = data?.config?.bkashNumber || "";
  const minBdt = data?.config?.minTopupBdt || 50;
  const maxBdt = data?.config?.maxTopupBdt || 25000;
  const minWithdrawBdt = data?.config?.minWithdrawBdt ?? 100;
  const maxWithdrawBdt = data?.config?.maxWithdrawBdt ?? 25000;
  const minWithdrawCoins =
    data?.config?.minWithdrawCoins ?? Math.ceil(minWithdrawBdt / bdtPerCoin);
  const maxWithdrawCoins =
    data?.config?.maxWithdrawCoins ?? Math.floor(maxWithdrawBdt / bdtPerCoin);
  const withdrawFeePercent = data?.config?.withdrawFeePercent ?? 2;
  const isWithdrawOpen = Boolean(data?.config?.isWithdrawOpen);
  const withdrawMode = data?.config?.withdrawMode || "auto";
  const withdrawLaunchAt = data?.config?.withdrawLaunchAt;

  const coinBalance = data?.wallet?.coinBalance ?? 0;
  const sparksBalance = data?.wallet?.sparksBalance ?? 0;
  const isFrozen = Boolean(data?.wallet?.isFrozen);
  const activeBan = data?.activeBan ?? null;

  const parsedBdt = /^\d+$/.test(amountBdt.trim())
    ? parseInt(amountBdt.trim(), 10)
    : 0;
  const previewCoins =
    parsedBdt > 0 && parsedBdt % bdtPerCoin === 0 ? parsedBdt / bdtPerCoin : 0;

  const parsedWdCoins = /^\d+$/.test(wdAmountCoins.trim())
    ? parseInt(wdAmountCoins.trim(), 10)
    : 0;
  const wdGrossBdt = parsedWdCoins * bdtPerCoin;
  const wdFeeBdt =
    parsedWdCoins > 0 && withdrawFeePercent > 0
      ? Math.max(1, Math.ceil((wdGrossBdt * withdrawFeePercent) / 100))
      : 0;
  const wdNetBdt = Math.max(0, wdGrossBdt - wdFeeBdt);

  const submitMutation = useMutation({
    mutationFn: async () => {
      const deviceId = await getDeviceFingerprint();
      return walletService.submitTopUp({
        senderNumber: senderNumber.trim(),
        trxId: trxId.trim().toUpperCase(),
        amountBdt: parsedBdt,
        deviceId,
        idempotencyKey: idemKey,
      });
    },
    onSuccess: () => {
      hapticSuccess();
      Keyboard.dismiss();
      setFormError(null);
      setFormSuccess("Submitted for admin verification.");
      setSenderNumber("");
      setTrxId("");
      setAmountBdt("");
      setIdemKey(makeUuid());
      void queryClient.invalidateQueries({ queryKey: ["my-wallet"] });
      setActiveTab("history");
    },
    onError: (err) => {
      hapticError();
      setFormSuccess(null);
      setFormError(getApiError(err, "Could not submit top-up request."));
    },
  });

  const withdrawMutation = useMutation({
    mutationFn: async () => {
      const deviceId = await getDeviceFingerprint();
      return walletService.submitWithdraw({
        receiverNumber: wdReceiverNumber.trim(),
        amountCoins: parsedWdCoins,
        deviceId,
        idempotencyKey: wdIdemKey,
      });
    },
    onSuccess: () => {
      hapticSuccess();
      Keyboard.dismiss();
      setWdError(null);
      setFormSuccess("Withdrawal submitted. Held until payout.");
      setWdReceiverNumber("");
      setWdAmountCoins("");
      setWdIdemKey(makeUuid());
      void queryClient.invalidateQueries({ queryKey: ["my-wallet"] });
      setActiveTab("history");
    },
    onError: (err) => {
      hapticError();
      setFormSuccess(null);
      setWdError(getApiError(err, "Could not submit withdrawal request."));
    },
  });

  const cancelWithdrawMutation = useMutation({
    mutationFn: (id: string) => walletService.cancelWithdraw(id),
    onSuccess: () => {
      hapticSuccess();
      setFormSuccess("Withdrawal cancelled & refunded.");
      void queryClient.invalidateQueries({ queryKey: ["my-wallet"] });
    },
    onError: (err) => {
      hapticError();
      setFormError(getApiError(err, "Could not cancel withdrawal."));
    },
  });

  const handleCopyBkash = async () => {
    if (!bkashNumber) return;
    const ok = await copyTextSafely(bkashNumber);
    if (ok) {
      hapticSuccess();
      setCopiedBkash(true);
      setTimeout(() => setCopiedBkash(false), 1800);
    }
  };

  const handleSubmitTopUp = () => {
    setFormError(null);
    setFormSuccess(null);

    const normalizedPhone = senderNumber.replace(/[\s\-()]+/g, "").trim();
    const cleanedTrx = trxId.replace(/\s+/g, "").toUpperCase();

    if (!/^(\+?880|0)1[3-9]\d{8}$/.test(normalizedPhone)) {
      hapticError();
      setFormError("Enter a valid bKash number (01XXXXXXXXX).");
      return;
    }
    if (!/^[A-Z0-9]{8,12}$/.test(cleanedTrx)) {
      hapticError();
      setFormError("TrxID must be 8–12 letters/numbers.");
      return;
    }
    if (parsedBdt < minBdt || parsedBdt > maxBdt) {
      hapticError();
      setFormError(`Amount must be ${minBdt}–${maxBdt} BDT.`);
      return;
    }
    if (parsedBdt % bdtPerCoin !== 0) {
      hapticError();
      setFormError(`Amount must be a multiple of ${bdtPerCoin} BDT.`);
      return;
    }

    hapticMedium();
    submitMutation.mutate();
  };

  const resetInputsChanged = (
    setter: (v: string) => void,
    value: string
  ) => {
    setter(value);
    setFormError(null);
    setIdemKey(makeUuid());
  };

  const resetWdInputsChanged = (
    setter: (v: string) => void,
    value: string
  ) => {
    setter(value);
    setWdError(null);
    setWdIdemKey(makeUuid());
  };

  const handleSubmitWithdraw = () => {
    setWdError(null);
    setFormSuccess(null);

    const normalizedPhone = wdReceiverNumber.replace(/[\s\-()]+/g, "").trim();
    if (!/^(\+?880|0)1[3-9]\d{8}$/.test(normalizedPhone)) {
      hapticError();
      setWdError("Enter a valid personal bKash number (01XXXXXXXXX).");
      return;
    }
    if (parsedWdCoins < minWithdrawCoins || parsedWdCoins > maxWithdrawCoins) {
      hapticError();
      setWdError(`Amount must be ${minWithdrawCoins}–${maxWithdrawCoins}.`);
      return;
    }
    if (parsedWdCoins > coinBalance) {
      hapticError();
      setWdError(`Insufficient balance (${coinBalance.toLocaleString()} available).`);
      return;
    }

    hapticMedium();
    withdrawMutation.mutate();
  };

  const filteredLedger = (data?.ledger ?? []).filter((row) => {
    if (ledgerFilter === "ALL") return true;
    return row.currency === ledgerFilter;
  });

  const header = (
    <View style={styles.sheetHeader}>
      <View style={styles.titleRow}>
        <View style={styles.titleLeft}>
          <View style={styles.dualBalanceGroup}>
            <View style={styles.balanceBadge}>
              <CoinLogo size={14} badge badgeSize={26} />
              <Text style={styles.balanceLine}>{coinBalance.toLocaleString()}</Text>
            </View>
            {sparksMethods.length > 0 ? (
              <TouchableOpacity
                activeOpacity={0.8}
                onPress={() => {
                  hapticLight();
                  setShowSparksGuide((prev) => !prev);
                }}
                style={[
                  styles.balanceBadge,
                  showSparksGuide && styles.balanceBadgeActive,
                ]}
                accessibilityLabel="How to earn free Sparks"
              >
                <SparksLogo size={14} badge badgeSize={26} badgeColor={COLORS.bgPrimary} />
                <Text style={styles.balanceLine}>{sparksBalance.toLocaleString()}</Text>
                <Info
                  size={13}
                  color={showSparksGuide ? COLORS.brandPrimary : COLORS.textSecondary}
                  strokeWidth={2.2}
                />
              </TouchableOpacity>
            ) : (
              <View style={styles.balanceBadge}>
                <SparksLogo size={14} badge badgeSize={26} badgeColor={COLORS.bgPrimary} />
                <Text style={styles.balanceLine}>{sparksBalance.toLocaleString()}</Text>
              </View>
            )}
            {isFrozen ? (
              <Text style={styles.frozenTag}>Frozen</Text>
            ) : null}
          </View>
        </View>
        <TouchableOpacity
          onPress={() => {
            hapticLight();
            onClose();
          }}
          style={styles.closeBtn}
          accessibilityLabel="Close wallet"
        >
          <X size={16} color={COLORS.textPrimary} strokeWidth={2} />
        </TouchableOpacity>
      </View>

      <View style={styles.tabRow}>
        {(
          [
            { key: "history", label: "History" },
            { key: "topup", label: "Top Up" },
            { key: "withdraw", label: "Withdraw" },
            { key: "terms", label: "Terms" },
          ] as const
        ).map((t) => {
          const active = !showSparksGuide && activeTab === t.key;
          return (
            <TouchableOpacity
              key={t.key}
              activeOpacity={0.8}
              onPress={() => {
                hapticSelection();
                setShowSparksGuide(false);
                setActiveTab(t.key);
              }}
              style={[styles.tabPill, active && styles.tabPillActive]}
            >
              <Text style={[styles.tabLabel, active && styles.tabLabelActive]}>
                {t.label}
              </Text>
            </TouchableOpacity>
          );
        })}
      </View>
    </View>
  );

  return (
    <SwipeableBottomSheet
      visible={visible}
      onClose={onClose}
      header={header}
      heightRatio={0.78}
      fillHeight
    >
      <ScrollView
        style={styles.scroll}
        contentContainerStyle={styles.scrollContent}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
        refreshControl={
          <RefreshControl
            refreshing={refetching}
            onRefresh={() => {
              hapticLight();
              onRefresh();
            }}
            tintColor={COLORS.brandPrimary}
          />
        }
      >
        {loading && !data ? (
          <View style={styles.centerBox}>
            <ActivityIndicator color={COLORS.brandPrimary} />
          </View>
        ) : null}

        {showSparksGuide ? (
          <SparksEarnGuidePanel
            guide={sparksGuide}
            sparksPerCoin={sparksPerCoin}
            onBack={() => setShowSparksGuide(false)}
            onNavigate={(route) => {
              setShowSparksGuide(false);
              onClose();
              router.push(route as never);
            }}
          />
        ) : (
          <>
            {activeTab === "history" ? (
          <View style={styles.sectionStack}>
            {formSuccess ? (
              <View style={styles.infoBanner}>
                <Text style={styles.infoBannerText}>{formSuccess}</Text>
              </View>
            ) : null}

            <Text style={styles.sectionHeading}>Withdrawals</Text>
            {(data?.withdrawRequests?.length ?? 0) === 0 ? (
              <View style={styles.emptyCard}>
                <Text style={styles.emptyText}>No withdrawal requests yet.</Text>
              </View>
            ) : (
              data!.withdrawRequests!.map((wd) => (
                <WithdrawTimelineCard
                  key={wd._id}
                  item={wd}
                  cancelling={cancelWithdrawMutation.isPending}
                  onCancel={() => {
                    hapticMedium();
                    cancelWithdrawMutation.mutate(wd._id);
                  }}
                />
              ))
            )}

            <Text style={[styles.sectionHeading, { marginTop: SPACING.sm }]}>
              Top-Up Status
            </Text>
            {(data?.topupRequests?.length ?? 0) === 0 ? (
              <View style={styles.emptyCard}>
                <Text style={styles.emptyText}>No top-up requests yet.</Text>
              </View>
            ) : (
              data!.topupRequests.map((req) => (
                <TopUpTimelineCard key={req._id} item={req} />
              ))
            )}

            <View style={styles.ledgerHeaderRow}>
              <Text style={[styles.sectionHeading, { marginTop: SPACING.sm }]}>
                Activity
              </Text>
              <View style={styles.filterChipRow}>
                {(["ALL", "COIN", "SPARKS"] as const).map((f) => {
                  const active = ledgerFilter === f;
                  return (
                    <TouchableOpacity
                      key={f}
                      onPress={() => {
                        hapticSelection();
                        setLedgerFilter(f);
                      }}
                      style={[styles.filterChip, active && styles.filterChipActive]}
                    >
                      {f === "ALL" ? (
                        <Text
                          style={[
                            styles.filterChipText,
                            active && styles.filterChipTextActive,
                          ]}
                        >
                          All
                        </Text>
                      ) : f === "COIN" ? (
                        <CoinLogo size={11} />
                      ) : (
                        <SparksLogo size={11} />
                      )}
                    </TouchableOpacity>
                  );
                })}
              </View>
            </View>
            {filteredLedger.length === 0 ? (
              <View style={styles.emptyCard}>
                <Text style={styles.emptyText}>No transactions yet.</Text>
              </View>
            ) : (
              filteredLedger.map((row) => <LedgerRow key={row._id} item={row} />)
            )}
          </View>
        ) : null}

        {activeTab === "topup" ? (
          <View style={styles.sectionStack}>
            {activeBan ? (
              <View style={styles.banCard}>
                <ShieldAlert
                  size={20}
                  color={COLORS.brandPrimary}
                  strokeWidth={2}
                />
                <View style={{ flex: 1 }}>
                  <Text style={styles.banTitle}>Top-Up Access Suspended</Text>
                  <Text style={styles.banReason}>{activeBan.reason}</Text>
                  <Text style={styles.banMeta}>
                    {activeBan.bannedUntil
                      ? `Ends ${formatLocalDateTime(activeBan.bannedUntil)}`
                      : "Permanent restriction"}
                  </Text>
                </View>
              </View>
            ) : (
              <>
                <View style={styles.bkashCard}>
                  <View style={styles.bkashRow}>
                    <View>
                      <Text style={styles.bkashLabel}>Send Money via bKash</Text>
                      <Text style={styles.bkashNumber}>
                        {bkashNumber || "Not configured"}
                      </Text>
                    </View>
                    <TouchableOpacity
                      onPress={handleCopyBkash}
                      style={styles.copyIconBtn}
                      accessibilityLabel="Copy bKash number"
                    >
                      {copiedBkash ? (
                        <Check
                          size={16}
                          color={COLORS.textPrimary}
                          strokeWidth={2.2}
                        />
                      ) : (
                        <Copy
                          size={16}
                          color={COLORS.textPrimary}
                          strokeWidth={2}
                        />
                      )}
                    </TouchableOpacity>
                  </View>
                  <View style={styles.inlineSparksRow}>
                    <Text style={styles.rateText}>
                      {bdtPerCoin} BDT = 1
                    </Text>
                    <CoinLogo size={12} />
                    <Text style={styles.rateText}>
                      · {minBdt}–{maxBdt} BDT{bdtPerCoin > 1 ? ` (×${bdtPerCoin})` : ""}
                    </Text>
                  </View>
                </View>

                <View style={styles.fieldGroup}>
                  <Text style={styles.fieldLabel}>Sender bKash Number</Text>
                  <TextInput
                    value={senderNumber}
                    onChangeText={(v) => resetInputsChanged(setSenderNumber, v)}
                    placeholder="01XXXXXXXXX"
                    placeholderTextColor={COLORS.textMutedSpec}
                    keyboardType="phone-pad"
                    style={styles.input}
                  />
                </View>

                <View style={styles.fieldGroup}>
                  <Text style={styles.fieldLabel}>bKash TrxID</Text>
                  <TextInput
                    value={trxId}
                    onChangeText={(v) =>
                      resetInputsChanged(setTrxId, v.toUpperCase())
                    }
                    placeholder="e.g. BL98XYZ123"
                    placeholderTextColor={COLORS.textMutedSpec}
                    autoCapitalize="characters"
                    autoCorrect={false}
                    style={styles.input}
                  />
                </View>

                <View style={styles.fieldGroup}>
                  <Text style={styles.fieldLabel}>Amount (BDT)</Text>
                  <TextInput
                    value={amountBdt}
                    onChangeText={(v) =>
                      resetInputsChanged(setAmountBdt, v.replace(/[^0-9]/g, ""))
                    }
                    placeholder={`${minBdt} - ${maxBdt}`}
                    placeholderTextColor={COLORS.textMutedSpec}
                    keyboardType="number-pad"
                    style={styles.input}
                  />
                  {parsedBdt > 0 ? (
                    <View style={styles.inlineSparksRow}>
                      <Text style={styles.previewCoins}>
                        {previewCoins > 0
                          ? `Credit: +${previewCoins.toLocaleString()}`
                          : `Enter multiple of ${bdtPerCoin} BDT`}
                      </Text>
                      {previewCoins > 0 ? <CoinLogo size={12} /> : null}
                    </View>
                  ) : null}
                </View>

                {formError ? (
                  <View style={styles.errorBanner}>
                    <AlertTriangle
                      size={15}
                      color={COLORS.brandPrimary}
                      strokeWidth={2}
                    />
                    <Text style={styles.errorBannerText}>{formError}</Text>
                  </View>
                ) : null}

                <TouchableOpacity
                  activeOpacity={0.85}
                  onPress={handleSubmitTopUp}
                  disabled={submitMutation.isPending}
                  style={[
                    styles.submitBtn,
                    submitMutation.isPending && { opacity: 0.6 },
                  ]}
                >
                  <Text style={styles.submitBtnText}>
                    {submitMutation.isPending ? "Submitting..." : "Submit Request"}
                  </Text>
                </TouchableOpacity>
              </>
            )}
          </View>
        ) : null}

        {activeTab === "withdraw" ? (
          <View style={styles.sectionStack}>
            {!isWithdrawOpen ? (
              <View style={styles.scheduleCard}>
                <CalendarClock
                  size={20}
                  color={COLORS.textPrimary}
                  strokeWidth={2}
                />
                <View style={{ flex: 1, gap: 2 }}>
                  <Text style={styles.scheduleTitle}>
                    {withdrawMode === "paused"
                      ? "Withdrawals Paused"
                      : "Withdrawals Scheduled"}
                  </Text>
                  <Text style={styles.scheduleBody}>
                    {withdrawMode === "paused"
                      ? "Temporarily paused by admin."
                      : `Opens ${
                          withdrawLaunchAt
                            ? formatLocalDateTime(withdrawLaunchAt)
                            : "Jan 1, 2027"
                        }.`}
                  </Text>
                </View>
              </View>
            ) : activeBan || isFrozen ? (
              <View style={styles.banCard}>
                <ShieldAlert
                  size={20}
                  color={COLORS.brandPrimary}
                  strokeWidth={2}
                />
                <View style={{ flex: 1 }}>
                  <Text style={styles.banTitle}>
                    {isFrozen ? "Wallet Frozen" : "Withdraw Access Suspended"}
                  </Text>
                  <Text style={styles.banReason}>
                    {activeBan?.reason || "Wallet is frozen pending review."}
                  </Text>
                </View>
              </View>
            ) : (
              <>
                <View style={styles.bkashCard}>
                  <View style={styles.bkashRow}>
                    <View>
                      <Text style={styles.bkashLabel}>Withdrawable</Text>
                      <View style={styles.inlineSparksRow}>
                        <Text style={styles.bkashNumber}>
                          {coinBalance.toLocaleString()}
                        </Text>
                        <CoinLogo size={14} />
                      </View>
                    </View>
                    <View style={{ alignItems: "flex-end" }}>
                      <Text style={styles.bkashLabel}>Non-withdrawable</Text>
                      <View style={styles.inlineSparksRow}>
                        <Text style={styles.rateText}>
                          {sparksBalance.toLocaleString()}
                        </Text>
                        <SparksLogo size={12} />
                      </View>
                    </View>
                  </View>
                  <View style={styles.inlineSparksRow}>
                    <Text style={styles.rateText}>1</Text>
                    <CoinLogo size={11} />
                    <Text style={styles.rateText}>
                      = {bdtPerCoin} BDT · {withdrawFeePercent}% fee · {minWithdrawCoins}–{maxWithdrawCoins}
                    </Text>
                  </View>
                </View>

                <View style={styles.fieldGroup}>
                  <Text style={styles.fieldLabel}>bKash Number</Text>
                  <TextInput
                    value={wdReceiverNumber}
                    onChangeText={(v) => resetWdInputsChanged(setWdReceiverNumber, v)}
                    placeholder="01XXXXXXXXX"
                    placeholderTextColor={COLORS.textMutedSpec}
                    keyboardType="phone-pad"
                    style={styles.input}
                  />
                </View>

                <View style={styles.fieldGroup}>
                  <View style={styles.inlineSparksRow}>
                    <Text style={styles.fieldLabel}>Amount</Text>
                    <CoinLogo size={12} />
                  </View>
                  <TextInput
                    value={wdAmountCoins}
                    onChangeText={(v) =>
                      resetWdInputsChanged(
                        setWdAmountCoins,
                        v.replace(/[^0-9]/g, "")
                      )
                    }
                    placeholder={`${minWithdrawCoins} - ${maxWithdrawCoins}`}
                    placeholderTextColor={COLORS.textMutedSpec}
                    keyboardType="number-pad"
                    style={styles.input}
                  />
                  {parsedWdCoins > 0 ? (
                    <Text style={styles.previewCoins}>
                      {wdGrossBdt} − {wdFeeBdt} fee = {wdNetBdt} BDT
                    </Text>
                  ) : null}
                </View>

                {wdError ? (
                  <View style={styles.errorBanner}>
                    <AlertTriangle
                      size={15}
                      color={COLORS.brandPrimary}
                      strokeWidth={2}
                    />
                    <Text style={styles.errorBannerText}>{wdError}</Text>
                  </View>
                ) : null}

                <TouchableOpacity
                  activeOpacity={0.85}
                  onPress={handleSubmitWithdraw}
                  disabled={withdrawMutation.isPending}
                  style={[
                    styles.submitBtn,
                    withdrawMutation.isPending && { opacity: 0.6 },
                  ]}
                >
                  <Text style={styles.submitBtnText}>
                    {withdrawMutation.isPending
                      ? "Submitting..."
                      : "Request bKash Withdrawal"}
                  </Text>
                </TouchableOpacity>
              </>
            )}
          </View>
        ) : null}

            {activeTab === "terms" ? (
              <View style={styles.sectionStack}>
                <View style={styles.termsCard}>
                  <View style={styles.termsTitleRow}>
                    <CoinLogo size={15} />
                    <Text style={styles.termsTitle}>COIN &amp; bKash Rules</Text>
                  </View>
                  <Text style={styles.termsBody}>
                    • 1 COIN = {bdtPerCoin} BDT. Top-ups credit COIN via verified bKash TrxID. Unreviewed requests expire after {data?.config?.pendingExpiryHours || 72}h.
                  </Text>
                  <Text style={styles.termsBody}>
                    • Only COIN is withdrawable ({minWithdrawBdt}–{maxWithdrawBdt} BDT, {withdrawFeePercent}% fee). Cancel pending withdrawals anytime for an instant refund.
                  </Text>
                  <Text style={styles.termsBody}>
                    • Fake TrxIDs, duplicate submissions, or chargebacks result in bans.
                  </Text>
                </View>

                <View style={styles.termsCard}>
                  <View style={styles.termsTitleRow}>
                    <SparksLogo size={15} />
                    <Text style={styles.termsTitle}>Sparks &amp; Free Rewards</Text>
                  </View>
                  <Text style={styles.termsBody}>
                    • Sparks are non-withdrawable reward points (1 COIN = {sparksPerCoin} Sparks value) for Giveaways and eligible in-app features. Cannot be topped up or swapped into COIN.
                  </Text>
                  <Text style={styles.termsBody}>
                    {sparksMethods.length > 0
                      ? `• Active free ways: ${sparksMethods.map((m) => m.title).join(", ")}.${dailyPromoCap > 0 ? ` Promo feed limit: ${dailyPromoCap} Sparks/day.` : ""}`
                      : "• Free Sparks earning campaigns are currently paused by admin."}
                  </Text>
                  <Text style={styles.termsBody}>
                    • Anti-cheat checks apply: self-engagement, same-device/IP farming, or deleting rewarded posts triggers automatic Sparks clawback and wallet freeze.
                  </Text>
                  {sparksMethods.length > 0 ? (
                    <TouchableOpacity
                      activeOpacity={0.8}
                      onPress={() => {
                        hapticLight();
                        setShowSparksGuide(true);
                      }}
                      style={styles.termsLinkBtn}
                    >
                      <Text style={styles.termsLinkText}>View Active Sparks Ways</Text>
                      <ChevronRight size={13} color={COLORS.brandPrimary} strokeWidth={2.2} />
                    </TouchableOpacity>
                  ) : null}
                </View>

                <View style={styles.termsCard}>
                  <View style={styles.termsTitleRow}>
                    <ShieldCheck size={15} color={COLORS.textPrimary} strokeWidth={2.1} />
                    <Text style={styles.termsTitle}>Buy &amp; Sell Escrow</Text>
                  </View>
                  <Text style={styles.termsBody}>
                    • Marketplace deals use COIN in 10 COIN multiples. Buyer COIN locks in escrow upon offer acceptance until buyer confirms delivery.
                  </Text>
                  <Text style={styles.termsBody}>
                    • If the buyer does not respond within 10h after seller account handoff, escrow auto-releases to the seller.
                  </Text>
                  <Text style={styles.termsBody}>
                    • Trade chat messages cannot be deleted. Mention @admin anytime for dispute support. Keep screen recordings of login/handoff as proof.
                  </Text>
                </View>

                <View style={styles.termsCard}>
                  <View style={styles.termsTitleRow}>
                    <ShieldAlert size={15} color={COLORS.textPrimary} strokeWidth={2.1} />
                    <Text style={styles.termsTitle}>Privacy &amp; Audit Ledger</Text>
                  </View>
                  <Text style={styles.termsBody}>
                    • bKash numbers, TrxIDs, device fingerprints, and server IPs are stored strictly to prevent duplicate claims, abuse, and fraud.
                  </Text>
                  <Text style={styles.termsBody}>
                    • Every COIN and Sparks balance change is recorded in an immutable ledger for dispute audits.
                  </Text>
                </View>
              </View>
            ) : null}
          </>
        )}
      </ScrollView>
    </SwipeableBottomSheet>
  );
}

function TopUpTimelineCard({ item }: { item: TopUpRequestItem }) {
  const finalStepLabel =
    item.status === "APPROVED"
      ? "Approved"
      : item.status === "REJECTED"
      ? "Rejected"
      : item.status === "EXPIRED"
      ? "Expired"
      : "Review";

  const stepActive = item.status !== "PENDING";
  const isRejected = item.status === "REJECTED";

  return (
    <View style={styles.card}>
      <View style={styles.cardTop}>
        <View>
          <View style={styles.inlineSparksRow}>
            <Text style={styles.cardTitle}>
              +{item.approvedCoins ?? item.requestedCoins}
            </Text>
            <CoinLogo size={13} />
          </View>
          <Text style={styles.cardSub}>
            {item.amountBdt} BDT · TrxID {item.trxId}
          </Text>
        </View>
        <View
          style={[
            styles.statusPill,
            isRejected && { backgroundColor: COLORS.brandTint },
          ]}
        >
          <Text
            style={[
              styles.statusPillText,
              isRejected && { color: COLORS.brandPrimary },
            ]}
          >
            {item.status}
          </Text>
        </View>
      </View>

      {/* Compact 3-Step Timeline */}
      <View style={styles.timelineRow}>
        <TimelineDot label="Submitted" done />
        <View style={styles.timelineLine} />
        <TimelineDot label="Pending" done />
        <View style={styles.timelineLine} />
        <TimelineDot label={finalStepLabel} done={stepActive} warn={isRejected} />
      </View>

      {item.adminNote ? (
        <Text style={styles.adminNote}>Note: {item.adminNote}</Text>
      ) : null}

      <Text style={styles.cardTime}>{formatRelativeTime(item.createdAt)}</Text>
    </View>
  );
}

function TimelineDot({
  label,
  done,
  warn = false,
}: {
  label: string;
  done: boolean;
  warn?: boolean;
}) {
  return (
    <View style={styles.timelineNode}>
      <View
        style={[
          styles.dot,
          done && styles.dotDone,
          warn && { backgroundColor: COLORS.brandPrimary },
        ]}
      />
      <Text style={styles.timelineLabel}>{label}</Text>
    </View>
  );
}

function WithdrawTimelineCard({
  item,
  cancelling,
  onCancel,
}: {
  item: WithdrawRequestItem;
  cancelling: boolean;
  onCancel: () => void;
}) {
  const isRejectedOrCancelled =
    item.status === "REJECTED" || item.status === "CANCELLED";

  return (
    <View style={styles.card}>
      <View style={styles.cardTop}>
        <View>
          <View style={styles.inlineSparksRow}>
            <Text style={styles.cardTitle}>
              {item.netPayoutBdt.toLocaleString()} BDT
            </Text>
            <Text style={styles.cardSub}>
              ({item.requestedCoins.toLocaleString()}
            </Text>
            <CoinLogo size={11} />
            <Text style={styles.cardSub}>− {item.feeBdt} fee)</Text>
          </View>
          <Text style={styles.cardSub}>
            To {item.receiverNumber}
            {item.payoutTrxId ? ` · TrxID ${item.payoutTrxId}` : ""}
          </Text>
        </View>
        <View
          style={[
            styles.statusPill,
            isRejectedOrCancelled && { backgroundColor: COLORS.brandTint },
          ]}
        >
          <Text
            style={[
              styles.statusPillText,
              isRejectedOrCancelled && { color: COLORS.brandPrimary },
            ]}
          >
            {item.status}
          </Text>
        </View>
      </View>

      {item.adminNote ? (
        <Text style={styles.adminNote}>Note: {item.adminNote}</Text>
      ) : null}

      <View style={styles.cardTop}>
        <Text style={styles.cardTime}>{formatRelativeTime(item.createdAt)}</Text>
        {item.status === "PENDING" ? (
          <TouchableOpacity
            onPress={onCancel}
            disabled={cancelling}
            style={styles.cancelChip}
          >
            <Text style={styles.cancelChipText}>
              {cancelling ? "Cancelling..." : "Cancel & Refund"}
            </Text>
          </TouchableOpacity>
        ) : null}
      </View>
    </View>
  );
}

function LedgerRow({ item }: { item: CoinLedgerItem }) {
  const isCredit = item.amount > 0;
  const isCoin = item.currency === "COIN";
  return (
    <View style={styles.ledgerRow}>
      <View style={styles.ledgerIcon}>
        {isCredit ? (
          <ArrowDownLeft size={14} color={COLORS.textPrimary} strokeWidth={2} />
        ) : (
          <ArrowUpRight size={14} color={COLORS.brandPrimary} strokeWidth={2} />
        )}
      </View>
      <View style={{ flex: 1 }}>
        <Text style={styles.ledgerType}>{item.type.replace(/_/g, " ")}</Text>
        <Text style={styles.ledgerSub} numberOfLines={1}>
          {item.note || item.referenceId}
        </Text>
      </View>
      <View style={{ alignItems: "flex-end" }}>
        <View style={styles.inlineSparksRow}>
          <Text
            style={[
              styles.ledgerAmount,
              !isCredit && { color: COLORS.brandPrimary },
            ]}
          >
            {isCredit ? `+${item.amount}` : item.amount}
          </Text>
          {isCoin ? <CoinLogo size={12} /> : <SparksLogo size={12} />}
        </View>
        <Text style={styles.ledgerBal}>
          Bal {item.balanceAfter.toLocaleString()} · {formatRelativeTime(item.createdAt)}
        </Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  sheetHeader: {
    paddingHorizontal: SPACING.base,
    paddingBottom: SPACING.sm,
    gap: SPACING.sm,
  },
  titleRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  titleLeft: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.sm,
  },
  dualBalanceGroup: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.sm,
  },
  balanceBadge: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.pill,
    paddingLeft: 4,
    paddingRight: 10,
    paddingVertical: 4,
  },
  balanceBadgeActive: {
    backgroundColor: COLORS.brandTint,
  },
  frozenTag: {
    fontSize: 11,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  ledgerHeaderRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  filterChipRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
  },
  filterChip: {
    paddingHorizontal: 9,
    paddingVertical: 4,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    minHeight: 24,
    alignItems: "center",
    justifyContent: "center",
  },
  filterChipActive: {
    backgroundColor: COLORS.brandTint,
  },
  filterChipText: {
    fontSize: 10.5,
    fontWeight: "700",
    color: COLORS.textSecondary,
  },
  filterChipTextActive: {
    color: COLORS.brandPrimary,
  },
  inlineSparksRow: {
    flexDirection: "row",
    alignItems: "center",
    flexWrap: "wrap",
    gap: 4,
  },
  termsTitleRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    marginBottom: 2,
  },
  sheetTitle: {
    fontSize: 16,
    fontWeight: "800",
    color: COLORS.textPrimary,
  },
  balanceLine: {
    fontSize: 14,
    fontWeight: "800",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  bucketSubLine: {
    fontSize: 10.5,
    fontWeight: "600",
    color: COLORS.textSecondary,
    fontVariant: ["tabular-nums"],
  },
  closeBtn: {
    width: 30,
    height: 30,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  tabRow: {
    flexDirection: "row",
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.pill,
    padding: 3,
    gap: 3,
  },
  tabPill: {
    flex: 1,
    paddingVertical: 6,
    borderRadius: RADII.pill,
    alignItems: "center",
  },
  tabPillActive: {
    backgroundColor: COLORS.bgPrimary,
  },
  tabLabel: {
    fontSize: 12.5,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  tabLabelActive: {
    fontWeight: "800",
    color: COLORS.textPrimary,
  },
  scroll: {
    flex: 1,
  },
  scrollContent: {
    paddingHorizontal: SPACING.base,
    paddingBottom: SPACING.lg,
  },
  centerBox: {
    paddingVertical: SPACING.lg,
    alignItems: "center",
  },
  sectionStack: {
    gap: SPACING.sm,
  },
  sectionHeading: {
    fontSize: 11.5,
    fontWeight: "800",
    color: COLORS.textSecondary,
    textTransform: "uppercase",
    letterSpacing: 0.4,
  },
  emptyCard: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    padding: SPACING.md,
    alignItems: "center",
  },
  emptyText: {
    fontSize: 12.5,
    color: COLORS.textSecondary,
  },
  card: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    padding: 10,
    gap: 6,
  },
  cardTop: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  cardTitle: {
    fontSize: 14,
    fontWeight: "800",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  cardSub: {
    fontSize: 11.5,
    color: COLORS.textSecondary,
    marginTop: 1,
  },
  statusPill: {
    backgroundColor: COLORS.bgPrimary,
    borderRadius: RADII.pill,
    paddingHorizontal: 8,
    paddingVertical: 3,
  },
  statusPillText: {
    fontSize: 10.5,
    fontWeight: "800",
    color: COLORS.textPrimary,
  },
  timelineRow: {
    flexDirection: "row",
    alignItems: "center",
    paddingTop: 2,
  },
  timelineNode: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
  },
  dot: {
    width: 7,
    height: 7,
    borderRadius: 4,
    backgroundColor: COLORS.textMutedSpec,
  },
  dotDone: {
    backgroundColor: COLORS.textPrimary,
  },
  timelineLabel: {
    fontSize: 10.5,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  timelineLine: {
    flex: 1,
    height: 1,
    backgroundColor: COLORS.textMutedSpec,
    opacity: 0.35,
    marginHorizontal: 5,
  },
  adminNote: {
    fontSize: 11.5,
    color: COLORS.textPrimary,
    backgroundColor: COLORS.bgPrimary,
    paddingHorizontal: 8,
    paddingVertical: 5,
    borderRadius: RADII.sm,
  },
  cardTime: {
    fontSize: 10.5,
    color: COLORS.textMutedSpec,
  },
  ledgerRow: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    padding: 10,
    gap: 8,
  },
  ledgerIcon: {
    width: 28,
    height: 28,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
    alignItems: "center",
    justifyContent: "center",
  },
  ledgerType: {
    fontSize: 12.5,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  ledgerSub: {
    fontSize: 11,
    color: COLORS.textSecondary,
  },
  ledgerAmount: {
    fontSize: 12.5,
    fontWeight: "800",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  ledgerBal: {
    fontSize: 10.5,
    color: COLORS.textMutedSpec,
    fontVariant: ["tabular-nums"],
  },
  bkashCard: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    padding: 12,
    gap: 4,
  },
  bkashRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  bkashLabel: {
    fontSize: 11.5,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  bkashNumber: {
    fontSize: 16,
    fontWeight: "800",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
    marginTop: 1,
  },
  copyIconBtn: {
    width: 32,
    height: 32,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgPrimary,
    alignItems: "center",
    justifyContent: "center",
  },
  rateText: {
    fontSize: 11.5,
    color: COLORS.textSecondary,
  },
  fieldGroup: {
    gap: 4,
  },
  fieldLabel: {
    fontSize: 11.5,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  input: {
    height: 40,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    paddingHorizontal: SPACING.md,
    fontSize: 13.5,
    fontWeight: "600",
    color: COLORS.textPrimary,
  },
  previewCoins: {
    fontSize: 11.5,
    fontWeight: "700",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  infoBanner: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    padding: 10,
  },
  infoBannerText: {
    fontSize: 12.5,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  errorBanner: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    backgroundColor: COLORS.brandTint,
    borderRadius: RADII.sm,
    padding: 10,
  },
  errorBannerText: {
    flex: 1,
    fontSize: 11.5,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  submitBtn: {
    height: 44,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandPrimary,
    alignItems: "center",
    justifyContent: "center",
    marginTop: 2,
  },
  submitBtnText: {
    fontSize: 13.5,
    fontWeight: "800",
    color: COLORS.white,
  },
  banCard: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: SPACING.sm,
    backgroundColor: COLORS.brandTint,
    borderRadius: RADII.sm,
    padding: 12,
  },
  banTitle: {
    fontSize: 13,
    fontWeight: "800",
    color: COLORS.brandPrimary,
  },
  banReason: {
    fontSize: 12,
    color: COLORS.textPrimary,
    marginTop: 2,
  },
  banMeta: {
    fontSize: 11,
    color: COLORS.textSecondary,
    marginTop: 4,
  },
  termsCard: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    padding: 12,
    gap: 4,
  },
  termsTitle: {
    fontSize: 13,
    fontWeight: "800",
    color: COLORS.textPrimary,
  },
  termsBody: {
    fontSize: 11.5,
    lineHeight: 16,
    color: COLORS.textSecondary,
  },
  termsLinkBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 3,
    alignSelf: "flex-start",
    paddingTop: 4,
  },
  termsLinkText: {
    fontSize: 11.5,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  scheduleCard: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: SPACING.sm,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    padding: 12,
  },
  scheduleTitle: {
    fontSize: 13,
    fontWeight: "800",
    color: COLORS.textPrimary,
  },
  scheduleBody: {
    fontSize: 12,
    lineHeight: 17,
    color: COLORS.textSecondary,
  },
  scheduleNote: {
    fontSize: 11,
    fontWeight: "700",
    color: COLORS.brandPrimary,
    marginTop: 2,
  },
  cancelChip: {
    backgroundColor: COLORS.brandTint,
    borderRadius: RADII.pill,
    paddingHorizontal: 10,
    paddingVertical: 4,
  },
  cancelChipText: {
    fontSize: 11,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
});
