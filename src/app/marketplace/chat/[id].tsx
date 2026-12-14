import { ComponentRef, useEffect, useMemo, useRef, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  FlatList,
  Image,
  KeyboardAvoidingView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import * as ImagePicker from "expo-image-picker";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocalSearchParams, useRouter } from "expo-router";
import {
  ArrowLeft,
  Handshake,
  ImagePlus,
  Send,
  ShieldAlert,
  ShieldCheck,
  Star,
  X,
} from "lucide-react-native";
import {
  BuyerConfirmModal,
  BuyerConfirmMode,
} from "@/components/marketplace/BuyerConfirmModal";
import { ProtectionRulesModal } from "@/components/marketplace/ProtectionRulesModal";
import { ReviewModal } from "@/components/marketplace/ReviewModal";
import { TradeOfferModal } from "@/components/marketplace/TradeOfferModal";
import { FullScreenImageModal } from "@/components/profile/FullScreenImageModal";
import { marketplaceService } from "@/services/marketplaceService";
import { userService } from "@/services/userService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { ApiErrorPayload, MarketplaceMessage } from "@/types";
import { formatMessageTime } from "@/utils/dateTime";
import { getDeviceFingerprint } from "@/utils/deviceId";
import { hapticError, hapticLight, hapticSelection, hapticSuccess } from "@/utils/haptics";

function formatCountdown(iso?: string | null, nowMs = Date.now()): string {
  if (!iso) return "";
  const diff = Math.max(0, new Date(iso).getTime() - nowMs);
  const totalSec = Math.floor(diff / 1000);
  const h = Math.floor(totalSec / 3600);
  const m = Math.floor((totalSec % 3600) / 60);
  const s = totalSec % 60;
  return [h, m, s].map((v) => String(v).padStart(2, "0")).join(":");
}

export default function MarketplaceChatScreen() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { id: threadId } = useLocalSearchParams<{ id: string }>();

  const [text, setText] = useState("");
  const inputRef = useRef<ComponentRef<typeof TextInput>>(null);
  const [photos, setPhotos] = useState<string[]>([]);
  const [uploading, setUploading] = useState(false);
  const [rulesOpen, setRulesOpen] = useState(false);
  const [offerModalOpen, setOfferModalOpen] = useState(false);
  const [reviewOpen, setReviewOpen] = useState(false);
  const [buyerConfirmMode, setBuyerConfirmMode] =
    useState<BuyerConfirmMode | null>(null);
  const [confirmError, setConfirmError] = useState<string | null>(null);
  const [zoomUri, setZoomUri] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState(Date.now());

  const profileQ = useQuery({
    queryKey: ["user-profile"],
    queryFn: async () => (await userService.getProfile()).data,
  });

  const detailQ = useQuery({
    queryKey: ["marketplace-thread", threadId],
    queryFn: async () => (await marketplaceService.getThreadMessages(threadId)).data,
    enabled: Boolean(threadId),
    refetchInterval: 4_000,
  });

  const data = detailQ.data;
  const thread = data?.thread;
  const activeOffer = data?.activeOffer;
  const activeOrder = data?.activeOrder;
  const messages = useMemo(() => data?.messages ?? [], [data?.messages]);

  const rawAuth = profileQ.data?.authId as string | { _id?: string } | undefined;
  const myAuthId =
    typeof rawAuth === "string"
      ? rawAuth
      : rawAuth?._id
        ? String(rawAuth._id)
        : "";
  const isSeller = Boolean(thread && myAuthId === thread.sellerAuthId);
  const peer = isSeller ? thread?.buyer : thread?.seller;
  const peerAuthId = peer?.authId ?? "";

  const showAdminMention = useMemo(() => {
    const match = /(?:^|\s)@([a-zA-Z]*)$/.exec(text);
    if (!match) return false;
    const query = match[1].toLowerCase();
    return query !== "admin" && "admin".startsWith(query);
  }, [text]);

  const handleSelectAdminMention = () => {
    hapticSelection();
    setText((prev) => prev.replace(/(^|\s)@[a-zA-Z]*$/, "$1@admin "));
    inputRef.current?.focus();
  };

  const reviewsQ = useQuery({
    queryKey: ["marketplace-reviews", peerAuthId],
    queryFn: async () => (await marketplaceService.getUserReviews(peerAuthId)).data,
    enabled: Boolean(peerAuthId),
  });

  useEffect(() => {
    if (activeOrder?.status !== "DELIVERED_PENDING_CONFIRMATION") return;
    const id = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(id);
  }, [activeOrder?.status]);

  const refreshThread = () => {
    void queryClient.invalidateQueries({ queryKey: ["marketplace-thread", threadId] });
    void queryClient.invalidateQueries({ queryKey: ["marketplace-threads"] });
    void queryClient.invalidateQueries({ queryKey: ["my-wallet"] });
    void queryClient.invalidateQueries({ queryKey: ["marketplace-listings"] });
  };

  const sendMutation = useMutation({
    mutationFn: (payload: {
      body?: string;
      photos?: string[];
      escalateAdmin?: boolean;
      clientTempId?: string;
    }) => marketplaceService.sendMessage(threadId, payload),
    onSuccess: () => {
      setActionError(null);
      setText("");
      setPhotos([]);
      refreshThread();
    },
    onError: (err: ApiErrorPayload) => {
      hapticError();
      setActionError(err.message || "Could not send message");
    },
  });

  const offerMutation = useMutation({
    mutationFn: (payload: { amountCoins: number; note?: string }) =>
      activeOffer && activeOffer.status === "PENDING"
        ? marketplaceService.editOffer(activeOffer._id, payload)
        : marketplaceService.createOffer(threadId, payload),
    onSuccess: () => {
      hapticSuccess();
      setOfferModalOpen(false);
      setActionError(null);
      refreshThread();
    },
    onError: (err: ApiErrorPayload) => {
      hapticError();
      setActionError(err.message || "Offer action failed");
    },
  });

  const acceptOfferMutation = useMutation({
    mutationFn: async () => {
      if (!activeOffer) throw new Error("No offer available");
      const deviceId = await getDeviceFingerprint();
      return marketplaceService.acceptOffer(activeOffer._id, {
        expectedVersion: activeOffer.version,
        expectedAmountCoins: activeOffer.amountCoins,
        deviceId,
      });
    },
    onSuccess: () => {
      hapticSuccess();
      setActionError(null);
      setConfirmError(null);
      setBuyerConfirmMode(null);
      refreshThread();
    },
    onError: (err: ApiErrorPayload) => {
      hapticError();
      const msg = err.message || "Could not accept offer";
      setActionError(msg);
      setConfirmError(msg);
      refreshThread();
    },
  });

  const deliverMutation = useMutation({
    mutationFn: () => marketplaceService.deliverOrder(activeOrder!._id),
    onSuccess: () => {
      hapticSuccess();
      refreshThread();
    },
    onError: (err: ApiErrorPayload) => {
      hapticError();
      setActionError(err.message || "Could not mark delivered");
    },
  });

  const confirmMutation = useMutation({
    mutationFn: () => marketplaceService.confirmOrder(activeOrder!._id),
    onSuccess: () => {
      hapticSuccess();
      setConfirmError(null);
      setBuyerConfirmMode(null);
      refreshThread();
      if (peerAuthId) {
        void queryClient.invalidateQueries({ queryKey: ["marketplace-reviews", peerAuthId] });
      }
    },
    onError: (err: ApiErrorPayload) => {
      hapticError();
      const msg = err.message || "Could not release escrow";
      setActionError(msg);
      setConfirmError(msg);
    },
  });

  const disputeMutation = useMutation({
    mutationFn: (reason: string) =>
      marketplaceService.disputeOrder(activeOrder!._id, reason),
    onSuccess: () => {
      hapticSuccess();
      refreshThread();
    },
    onError: (err: ApiErrorPayload) => {
      hapticError();
      setActionError(err.message || "Could not open dispute");
    },
  });

  const handlePickPhoto = async () => {
    if (photos.length >= 2) return;
    const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) return;
    const res = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ["images"],
      quality: 0.85,
    });
    if (res.canceled || !res.assets?.[0]) return;
    setUploading(true);
    try {
      const a = res.assets[0];
      const url = await marketplaceService.uploadImage({
        uri: a.uri,
        fileName: a.fileName,
        mimeType: a.mimeType,
        fileSize: a.fileSize,
      });
      setPhotos((prev) => [...prev, url].slice(0, 2));
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  };

  const handleConfirmDispute = () => {
    Alert.alert(
      "Report Issue & Pause Timer",
      "This pauses the 10h auto-release and invites admin to review full chat history.",
      [
        { text: "Cancel", style: "cancel" },
        {
          text: "Pause & Call Admin",
          style: "destructive",
          onPress: () => disputeMutation.mutate("Trade issue reported by participant"),
        },
      ]
    );
  };

  const handleCallAdmin = () => {
    Alert.alert(
      "Invite Admin (@admin)",
      "Admins will see all past and future messages in this trade chat.",
      [
        { text: "Cancel", style: "cancel" },
        {
          text: "Call Admin",
          onPress: () =>
            sendMutation.mutate({
              body: "@admin Please review this trade conversation.",
              escalateAdmin: true,
            }),
        },
      ]
    );
  };

  const canReview =
    Boolean(reviewsQ.data?.summary?.canReview) ||
    activeOrder?.status === "COMPLETED" ||
    activeOrder?.status === "AUTO_RELEASED" ||
    activeOrder?.status === "SPLIT_RESOLVED";

  const renderMessage = ({ item }: { item: MarketplaceMessage }) => {
    const isMine = item.senderAuthId === myAuthId && item.senderRole !== "SYSTEM";
    if (item.senderRole === "SYSTEM") {
      return (
        <View style={styles.systemRow}>
          <Text style={styles.systemText}>{item.body}</Text>
        </View>
      );
    }
    return (
      <View style={[styles.msgRow, isMine ? styles.msgMine : styles.msgTheirs]}>
        <Text style={styles.msgSender}>
          {item.senderName} ({item.senderRole})
        </Text>
        <View
          style={[
            styles.bubble,
            isMine ? styles.bubbleMine : styles.bubbleTheirs,
            item.senderRole === "ADMIN" && styles.bubbleAdmin,
          ]}
        >
          {item.body ? (
            <Text style={[styles.msgText, isMine && styles.msgTextMine]}>
              {item.body}
            </Text>
          ) : null}
          {item.photos?.map((uri) => (
            <TouchableOpacity key={uri} onPress={() => setZoomUri(uri)}>
              <Image source={{ uri }} style={styles.msgPhoto} />
            </TouchableOpacity>
          ))}
        </View>
        <Text style={styles.msgTime}>{formatMessageTime(item.createdAt)}</Text>
      </View>
    );
  };

  return (
    <SafeAreaView style={styles.safeArea} edges={["top", "bottom"]}>
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()} hitSlop={10} style={styles.backBtn}>
          <ArrowLeft size={18} color={COLORS.textPrimary} strokeWidth={2} />
        </TouchableOpacity>
        <View style={styles.headerMeta}>
          <View style={styles.headerTitleRow}>
            <Handshake size={15} color={COLORS.brandPrimary} strokeWidth={2} />
            <Text style={styles.headerTitle} numberOfLines={1}>
              {thread?.listingTitle || "Trade Chat"}
            </Text>
          </View>
          <Text style={styles.headerSub} numberOfLines={1}>
            {peer?.name || "Trader"}
            {thread?.adminEscalated ? "  •  Admin Joined" : "  •  Non-deletable"}
          </Text>
        </View>
        <TouchableOpacity onPress={() => setRulesOpen(true)} style={styles.headerPill}>
          <ShieldCheck size={13} color={COLORS.textPrimary} />
          <Text style={styles.headerPillText}>Rules</Text>
        </TouchableOpacity>
        {!thread?.adminEscalated ? (
          <TouchableOpacity onPress={handleCallAdmin} style={styles.adminPill}>
            <ShieldAlert size={13} color={COLORS.brandPrimary} />
            <Text style={styles.adminPillText}>@admin</Text>
          </TouchableOpacity>
        ) : null}
      </View>

      {/* Escrow & Offer Control Bar */}
      <View style={styles.escrowBar}>
        {!activeOrder ? (
          <>
            <View style={styles.escrowInfo}>
              <Text style={styles.escrowTitle}>
                {activeOffer && activeOffer.status === "PENDING"
                  ? `Offer: ${activeOffer.amountCoins} COIN (v${activeOffer.version})`
                  : `Listed: ${thread?.listingPriceCoins ?? 0} COIN`}
              </Text>
              <Text style={styles.escrowSub}>
                {activeOffer?.note || "Offers must be multiples of 10 COIN"}
              </Text>
            </View>
            {isSeller ? (
              <TouchableOpacity
                onPress={() => {
                  hapticLight();
                  setOfferModalOpen(true);
                }}
                style={styles.actionBtn}
              >
                <Text style={styles.actionBtnText}>
                  {activeOffer?.status === "PENDING" ? "Edit Offer" : "Send Offer"}
                </Text>
              </TouchableOpacity>
            ) : activeOffer?.status === "PENDING" ? (
              <TouchableOpacity
                disabled={acceptOfferMutation.isPending}
                onPress={() => {
                  hapticLight();
                  setConfirmError(null);
                  setBuyerConfirmMode("accept_offer");
                }}
                style={styles.actionBtn}
              >
                <Text style={styles.actionBtnText}>
                  {acceptOfferMutation.isPending ? "Holding..." : "Accept & Pay"}
                </Text>
              </TouchableOpacity>
            ) : null}
          </>
        ) : (
          <View style={styles.orderWrap}>
            <View style={styles.escrowInfo}>
              <Text style={styles.escrowTitle}>
                Escrow {activeOrder.amountCoins} COIN •{" "}
                {activeOrder.status.replace(/_/g, " ")}
              </Text>
              {activeOrder.status === "DELIVERED_PENDING_CONFIRMATION" ? (
                <Text style={styles.countdownText}>
                  Auto-release in {formatCountdown(activeOrder.autoReleaseAt, nowMs)}
                </Text>
              ) : null}
            </View>

            <View style={styles.orderButtons}>
              {isSeller && activeOrder.status === "ESCROW_HELD" ? (
                <TouchableOpacity
                  onPress={() => deliverMutation.mutate()}
                  disabled={deliverMutation.isPending}
                  style={styles.actionBtn}
                >
                  <Text style={styles.actionBtnText}>Mark Delivered</Text>
                </TouchableOpacity>
              ) : null}

              {!isSeller &&
              (activeOrder.status === "ESCROW_HELD" ||
                activeOrder.status === "DELIVERED_PENDING_CONFIRMATION") ? (
                <>
                  <TouchableOpacity
                    onPress={() => {
                      hapticLight();
                      setConfirmError(null);
                      setBuyerConfirmMode("release_escrow");
                    }}
                    disabled={confirmMutation.isPending}
                    style={styles.confirmBtn}
                  >
                    <Text style={styles.confirmBtnText}>Everything OK</Text>
                  </TouchableOpacity>
                  <TouchableOpacity
                    onPress={handleConfirmDispute}
                    disabled={disputeMutation.isPending}
                    style={styles.disputeBtn}
                  >
                    <Text style={styles.disputeBtnText}>Issue</Text>
                  </TouchableOpacity>
                </>
              ) : null}

              {isSeller &&
              activeOrder.status === "DELIVERED_PENDING_CONFIRMATION" ? (
                <TouchableOpacity
                  onPress={handleConfirmDispute}
                  disabled={disputeMutation.isPending}
                  style={styles.disputeBtn}
                >
                  <Text style={styles.disputeBtnText}>Issue</Text>
                </TouchableOpacity>
              ) : null}

              {canReview && peerAuthId ? (
                <TouchableOpacity
                  onPress={() => setReviewOpen(true)}
                  style={styles.reviewBtn}
                >
                  <Star size={12} color={COLORS.brandPrimary} fill={COLORS.brandPrimary} />
                  <Text style={styles.reviewBtnText}>
                    {reviewsQ.data?.summary?.myReview ? "Edit Review" : "Review"}
                  </Text>
                </TouchableOpacity>
              ) : null}
            </View>
          </View>
        )}
      </View>

      {actionError ? (
        <View style={styles.errBar}>
          <Text style={styles.errText}>{actionError}</Text>
        </View>
      ) : null}

      <KeyboardAvoidingView style={styles.flex} behavior="padding">
        {detailQ.isLoading ? (
          <ActivityIndicator style={styles.loader} color={COLORS.brandPrimary} />
        ) : (
          <FlatList
            data={messages}
            keyExtractor={(m) => m._id}
            renderItem={renderMessage}
            contentContainerStyle={styles.msgList}
          />
        )}

        {photos.length > 0 ? (
          <View style={styles.pendingPhotos}>
            {photos.map((uri) => (
              <View key={uri} style={styles.thumbWrap}>
                <Image source={{ uri }} style={styles.pendingThumb} />
                <TouchableOpacity
                  onPress={() => setPhotos((p) => p.filter((x) => x !== uri))}
                  style={styles.removeThumb}
                >
                  <X size={11} color={COLORS.white} />
                </TouchableOpacity>
              </View>
            ))}
          </View>
        ) : null}

        {showAdminMention ? (
          <View style={styles.mentionBoxWrap}>
            <TouchableOpacity
              activeOpacity={0.82}
              onPress={handleSelectAdminMention}
              style={styles.mentionItem}
              accessibilityLabel="Mention admin"
            >
              <View style={styles.mentionIconWrap}>
                <ShieldAlert size={15} color={COLORS.brandPrimary} strokeWidth={2.2} />
              </View>
              <View style={styles.mentionTextWrap}>
                <Text style={styles.mentionHandle}>@admin</Text>
                <Text style={styles.mentionSub} numberOfLines={1}>
                  Invite admin to review this trade
                </Text>
              </View>
              <Text style={styles.mentionAction}>Select</Text>
            </TouchableOpacity>
          </View>
        ) : null}

        <View style={styles.composer}>
          <TouchableOpacity
            onPress={handlePickPhoto}
            disabled={uploading}
            style={styles.attachBtn}
          >
            {uploading ? (
              <ActivityIndicator size="small" color={COLORS.textSecondary} />
            ) : (
              <ImagePlus size={18} color={COLORS.textSecondary} />
            )}
          </TouchableOpacity>
          <TextInput
            ref={inputRef}
            style={styles.input}
            placeholder="Message (type @admin to invite admin)"
            placeholderTextColor={COLORS.textMutedSpec}
            value={text}
            onChangeText={setText}
            multiline
          />
          <TouchableOpacity
            onPress={() =>
              sendMutation.mutate({
                body: text.trim(),
                photos,
                clientTempId: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
              })
            }
            disabled={sendMutation.isPending || (!text.trim() && photos.length === 0)}
            style={[
              styles.sendBtn,
              !text.trim() && photos.length === 0 && styles.sendDisabled,
            ]}
          >
            <Send size={16} color={COLORS.white} />
          </TouchableOpacity>
        </View>
      </KeyboardAvoidingView>

      <ProtectionRulesModal visible={rulesOpen} onClose={() => setRulesOpen(false)} />
      <BuyerConfirmModal
        mode={buyerConfirmMode}
        listingTitle={thread?.listingTitle || "eFootball Account"}
        amountCoins={
          buyerConfirmMode === "accept_offer"
            ? activeOffer?.amountCoins ?? 0
            : activeOrder?.amountCoins ?? 0
        }
        offerNote={activeOffer?.note}
        loading={acceptOfferMutation.isPending || confirmMutation.isPending}
        errorText={confirmError}
        onConfirm={() => {
          if (buyerConfirmMode === "accept_offer") {
            acceptOfferMutation.mutate();
          } else if (buyerConfirmMode === "release_escrow") {
            confirmMutation.mutate();
          }
        }}
        onClose={() => {
          setConfirmError(null);
          setBuyerConfirmMode(null);
        }}
      />
      <TradeOfferModal
        visible={offerModalOpen}
        existingOffer={activeOffer?.status === "PENDING" ? activeOffer : null}
        loading={offerMutation.isPending}
        onSubmit={(p) => offerMutation.mutate(p)}
        onClose={() => setOfferModalOpen(false)}
      />
      <FullScreenImageModal
        imageUri={zoomUri}
        onClose={() => setZoomUri(null)}
      />
      {peerAuthId ? (
        <ReviewModal
          visible={reviewOpen}
          targetAuthId={peerAuthId}
          targetName={peer?.name || "Trader"}
          existingReview={reviewsQ.data?.summary?.myReview}
          onClose={() => setReviewOpen(false)}
        />
      ) : null}
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safeArea: { flex: 1, backgroundColor: COLORS.bgPrimary },
  flex: { flex: 1 },
  header: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: SPACING.base,
    paddingVertical: 10,
    gap: 8,
  },
  backBtn: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  headerMeta: { flex: 1 },
  headerTitleRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
  },
  headerTitle: {
    flexShrink: 1,
    fontSize: 15,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  headerSub: { fontSize: 11, color: COLORS.textSecondary },
  headerPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: COLORS.bgSurface,
    paddingHorizontal: 9,
    paddingVertical: 6,
    borderRadius: RADII.pill,
  },
  headerPillText: { fontSize: 11, fontWeight: "600", color: COLORS.textPrimary },
  adminPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 9,
    paddingVertical: 6,
    borderRadius: RADII.pill,
  },
  adminPillText: { fontSize: 11, fontWeight: "700", color: COLORS.brandPrimary },
  escrowBar: {
    marginHorizontal: SPACING.base,
    marginBottom: 8,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: 12,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 10,
  },
  orderWrap: { flex: 1, gap: 8 },
  escrowInfo: { flex: 1 },
  escrowTitle: {
    fontSize: 13,
    fontWeight: "700",
    color: COLORS.textPrimary,
    fontVariant: ["tabular-nums"],
  },
  escrowSub: { fontSize: 11, color: COLORS.textSecondary, marginTop: 2 },
  countdownText: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.brandPrimary,
    marginTop: 2,
    fontVariant: ["tabular-nums"],
  },
  orderButtons: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  actionBtn: {
    backgroundColor: COLORS.brandPrimary,
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderRadius: RADII.pill,
  },
  actionBtnText: { fontSize: 12, fontWeight: "700", color: COLORS.white },
  confirmBtn: {
    backgroundColor: "#0F766E",
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderRadius: RADII.pill,
  },
  confirmBtnText: { fontSize: 12, fontWeight: "700", color: COLORS.white },
  disputeBtn: {
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: RADII.pill,
  },
  disputeBtnText: { fontSize: 12, fontWeight: "700", color: COLORS.brandPrimary },
  reviewBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: COLORS.bgPrimary,
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: RADII.pill,
  },
  reviewBtnText: { fontSize: 12, fontWeight: "700", color: COLORS.textPrimary },
  errBar: {
    marginHorizontal: SPACING.base,
    marginBottom: 6,
    backgroundColor: COLORS.brandTint,
    borderRadius: RADII.sm,
    padding: 8,
  },
  errText: { fontSize: 12, color: COLORS.brandPrimary, fontWeight: "600" },
  loader: { marginTop: 40 },
  msgList: { padding: SPACING.base, gap: 10 },
  systemRow: {
    alignSelf: "center",
    backgroundColor: COLORS.bgSurface,
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: RADII.pill,
    maxWidth: "92%",
  },
  systemText: { fontSize: 11, color: COLORS.textSecondary, textAlign: "center" },
  msgRow: { maxWidth: "82%" },
  msgMine: { alignSelf: "flex-end", alignItems: "flex-end" },
  msgTheirs: { alignSelf: "flex-start", alignItems: "flex-start" },
  msgSender: { fontSize: 10, color: COLORS.textSecondary, marginBottom: 3 },
  bubble: {
    borderRadius: RADII.lg,
    paddingHorizontal: 12,
    paddingVertical: 9,
    gap: 6,
  },
  bubbleMine: { backgroundColor: COLORS.textPrimary },
  bubbleTheirs: { backgroundColor: COLORS.bgSurface },
  bubbleAdmin: { backgroundColor: COLORS.brandTint },
  msgText: { fontSize: 14, color: COLORS.textPrimary, lineHeight: 19 },
  msgTextMine: { color: COLORS.white },
  msgPhoto: { width: 170, height: 120, borderRadius: RADII.sm },
  msgTime: { fontSize: 10, color: COLORS.textMutedSpec, marginTop: 3 },
  pendingPhotos: {
    flexDirection: "row",
    gap: 8,
    paddingHorizontal: SPACING.base,
    paddingBottom: 6,
  },
  thumbWrap: { position: "relative" },
  pendingThumb: { width: 48, height: 48, borderRadius: RADII.sm },
  removeThumb: {
    position: "absolute",
    top: -5,
    right: -5,
    width: 18,
    height: 18,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.textPrimary,
    alignItems: "center",
    justifyContent: "center",
  },
  mentionBoxWrap: {
    paddingHorizontal: SPACING.base,
    paddingTop: 6,
    paddingBottom: 2,
    backgroundColor: COLORS.bgPrimary,
  },
  mentionItem: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingHorizontal: 12,
    paddingVertical: 9,
    borderRadius: RADII.sm,
    backgroundColor: COLORS.bgSurface,
    borderWidth: 1,
    borderColor: "rgba(211, 47, 63, 0.25)",
  },
  mentionIconWrap: {
    width: 28,
    height: 28,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
  },
  mentionTextWrap: {
    flex: 1,
    minWidth: 0,
  },
  mentionHandle: {
    fontSize: 13.5,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  mentionSub: {
    fontSize: 11.5,
    color: COLORS.textSecondary,
  },
  mentionAction: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  composer: {
    flexDirection: "row",
    alignItems: "flex-end",
    gap: 8,
    paddingHorizontal: SPACING.base,
    paddingVertical: 8,
    backgroundColor: COLORS.bgPrimary,
  },
  attachBtn: {
    width: 40,
    height: 40,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  input: {
    flex: 1,
    minHeight: 40,
    maxHeight: 100,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.input,
    paddingHorizontal: 14,
    paddingVertical: 10,
    fontSize: 14,
    color: COLORS.textPrimary,
  },
  sendBtn: {
    width: 40,
    height: 40,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandPrimary,
    alignItems: "center",
    justifyContent: "center",
  },
  sendDisabled: { opacity: 0.4 },
});
