import { useCallback, useEffect } from "react";
import {
  ActivityIndicator,
  FlatList,
  Image,
  RefreshControl,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { SafeAreaView } from "react-native-safe-area-context";
import { ArrowLeft, Check, CheckCheck, Handshake, MessageSquare } from "lucide-react-native";
import { chatService, ChatListItem, ChatMessageItem } from "@/services/chatService";
import { marketplaceService } from "@/services/marketplaceService";
import { userService } from "@/services/userService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { MarketplaceThread } from "@/types";
import { formatLastSeen, formatRelativeTime } from "@/utils/dateTime";
import { hapticLight } from "@/utils/haptics";

function InboxReceiptIcon({ msg }: { msg: ChatMessageItem }) {
  if (msg.isRead || msg.status === "read") {
    return <CheckCheck size={13} color="#0284C7" strokeWidth={2.2} />;
  }
  if (msg.status === "delivered" || Boolean(msg.deliveredAt)) {
    return <CheckCheck size={13} color={COLORS.textSecondary} strokeWidth={2} />;
  }
  return <Check size={13} color={COLORS.textSecondary} strokeWidth={2} />;
}

export default function ChatInboxScreen() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { peerAuthId } = useLocalSearchParams<{ peerAuthId?: string }>();

  const profileQuery = useQuery({
    queryKey: ["user-profile"],
    queryFn: async () => (await userService.getProfile()).data,
  });

  const chatsQuery = useQuery({
    queryKey: ["chats-list"],
    queryFn: async () => (await chatService.getChats()).data,
    staleTime: 0,
  });

  const tradeThreadsQuery = useQuery({
    queryKey: ["marketplace-threads"],
    queryFn: async () => marketplaceService.listThreads({ limit: 40 }),
    staleTime: 15_000,
  });

  useFocusEffect(
    useCallback(() => {
      void queryClient.invalidateQueries({ queryKey: ["chats-list"] });
      void queryClient.invalidateQueries({ queryKey: ["chat-unread-count"] });
      void queryClient.invalidateQueries({ queryKey: ["marketplace-threads"] });
    }, [queryClient])
  );

  // If opened from PostCard / PlayerPreviewModal with peerAuthId, open/create room directly
  useEffect(() => {
    if (!peerAuthId) return;
    let cancelled = false;
    chatService
      .startOrGetChat(peerAuthId)
      .then((res) => {
        if (!cancelled && res.data?._id) {
          router.replace({
            pathname: "/chat/[id]",
            params: { id: res.data._id },
          });
        }
      })
      .catch(() => {
        // Blocked or unavailable; stay on inbox
      });
    return () => {
      cancelled = true;
    };
  }, [peerAuthId, router]);

  const myUserId = profileQuery.data?._id ?? "";
  const rawAuth = profileQuery.data?.authId as string | { _id?: string } | undefined;
  const myAuthId =
    typeof rawAuth === "string"
      ? rawAuth
      : rawAuth?._id
        ? String(rawAuth._id)
        : "";
  const chats: ChatListItem[] = Array.isArray(chatsQuery.data)
    ? chatsQuery.data
    : [];
  const tradeThreads: MarketplaceThread[] = tradeThreadsQuery.data?.data ?? [];
  const unreadTradeCount = tradeThreads.reduce((acc, t) => {
    if (!myAuthId) return acc;
    return acc + (myAuthId === t.sellerAuthId ? t.unreadBySeller : t.unreadByBuyer);
  }, 0);

  return (
    <SafeAreaView style={styles.safe} edges={["top", "bottom"]}>
      <View style={styles.header}>
        <TouchableOpacity
          onPress={() => {
            hapticLight();
            router.canGoBack() ? router.back() : router.replace("/(tabs)");
          }}
          style={styles.backBtn}
          hitSlop={10}
        >
          <ArrowLeft size={18} color={COLORS.textPrimary} strokeWidth={2} />
        </TouchableOpacity>
        <Text style={styles.title}>Messages</Text>
        <TouchableOpacity
          activeOpacity={0.8}
          onPress={() => {
            hapticLight();
            router.push({
              pathname: "/(tabs)/market",
              params: { mode: "chats", ts: String(Date.now()) },
            });
          }}
          style={styles.tradeBtn}
          accessibilityLabel="Trade Chats"
          hitSlop={8}
        >
          <Handshake size={19} color={COLORS.textPrimary} strokeWidth={2} />
          {unreadTradeCount > 0 ? (
            <View style={styles.tradeUnreadBadge}>
              <Text style={styles.tradeUnreadText}>
                {unreadTradeCount > 99 ? "99+" : unreadTradeCount}
              </Text>
            </View>
          ) : null}
        </TouchableOpacity>
      </View>

      <FlatList
        data={chats}
        keyExtractor={(item) => item._id}
        contentContainerStyle={styles.list}
        refreshControl={
          <RefreshControl
            refreshing={chatsQuery.isRefetching}
            onRefresh={() => {
              hapticLight();
              void chatsQuery.refetch();
            }}
            tintColor={COLORS.brandPrimary}
          />
        }
        renderItem={({ item }) => {
          const peer =
            item.participants.find((p) => p._id !== myUserId) ??
            item.participants[0];
          const name = peer?.name || "Player";
          const initial = (name[0] || "P").toUpperCase();
          const lastText = item.lastMessage?.message
            ? item.lastMessage.message
            : item.lastMessage?.photos?.length
              ? "Sent a photo"
              : "Tap to chat";
          const time = formatRelativeTime(
            item.lastMessage?.createdAt ?? item.updatedAt
          );
          const unread = item.unreadCount ?? 0;

          return (
            <TouchableOpacity
              activeOpacity={0.8}
              onPress={() => {
                hapticLight();
                router.push({
                  pathname: "/chat/[id]",
                  params: { id: item._id },
                });
              }}
              style={styles.chatRow}
            >
              <View style={styles.avatarWrap}>
                {peer?.profile_image ? (
                  <Image
                    source={{ uri: peer.profile_image }}
                    style={styles.avatar}
                  />
                ) : (
                  <View style={styles.avatarFallback}>
                    <Text style={styles.avatarText}>{initial}</Text>
                  </View>
                )}
                {peer?.isOnline ? <View style={styles.onlineDot} /> : null}
              </View>

              <View style={styles.rowCenter}>
                <View style={styles.rowTop}>
                  <View style={styles.nameStatusWrap}>
                    <Text style={styles.peerName} numberOfLines={1}>
                      {name}
                    </Text>
                    <Text
                      style={[
                        styles.presenceSub,
                        peer?.isOnline && styles.presenceSubOnline,
                      ]}
                      numberOfLines={1}
                    >
                      {formatLastSeen(peer?.isOnline, peer?.lastSeenAt)}
                    </Text>
                  </View>
                  <Text style={styles.timeText}>{time}</Text>
                </View>
                <View style={styles.rowBottom}>
                  <View style={styles.lastMsgWrap}>
                    {item.lastMessage &&
                    String(item.lastMessage.sender) === myUserId ? (
                      <InboxReceiptIcon msg={item.lastMessage} />
                    ) : null}
                    <Text
                      style={[
                        styles.lastMsg,
                        unread > 0 && styles.lastMsgUnread,
                      ]}
                      numberOfLines={1}
                    >
                      {lastText}
                    </Text>
                  </View>
                  {unread > 0 ? (
                    <View style={styles.unreadBadge}>
                      <Text style={styles.unreadText}>{unread}</Text>
                    </View>
                  ) : null}
                </View>
              </View>
            </TouchableOpacity>
          );
        }}
        ListEmptyComponent={
          chatsQuery.isLoading ? (
            <View style={styles.emptyBox}>
              <ActivityIndicator size="small" color={COLORS.brandPrimary} />
            </View>
          ) : (
            <View style={styles.emptyBox}>
              <MessageSquare size={40} color={COLORS.textMutedSpec} />
              <Text style={styles.emptyTitle}>No Conversations Yet</Text>
              <Text style={styles.emptySub}>
                Tap any player on the Home feed to start chatting.
              </Text>
            </View>
          )
        }
      />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: COLORS.bgPrimary },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: SPACING.xl,
    paddingVertical: SPACING.md,
  },
  backBtn: {
    width: 38,
    height: 38,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  title: { fontSize: 18, fontWeight: "700", color: COLORS.textPrimary },
  tradeBtn: {
    position: "relative",
    width: 38,
    height: 38,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  tradeUnreadBadge: {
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
  tradeUnreadText: {
    fontSize: 10,
    fontWeight: "800",
    color: COLORS.white,
    includeFontPadding: false,
  },
  list: { paddingHorizontal: SPACING.lg, paddingBottom: SPACING.xl, flexGrow: 1 },
  chatRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.lg,
    padding: 14,
    marginBottom: 10,
  },
  avatarWrap: { position: "relative" },
  avatar: { width: 48, height: 48, borderRadius: RADII.pill },
  avatarFallback: {
    width: 48,
    height: 48,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
  },
  avatarText: { fontSize: 18, fontWeight: "800", color: COLORS.brandPrimary },
  onlineDot: {
    position: "absolute",
    right: 0,
    bottom: 0,
    width: 12,
    height: 12,
    borderRadius: RADII.pill,
    backgroundColor: "#16A34A",
    borderWidth: 2,
    borderColor: COLORS.bgSurface,
  },
  rowCenter: { flex: 1 },
  rowTop: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "flex-start",
    marginBottom: 4,
  },
  nameStatusWrap: {
    flex: 1,
    marginRight: 8,
  },
  peerName: {
    fontSize: 15,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  presenceSub: {
    fontSize: 11,
    color: COLORS.textSecondary,
    marginTop: 1,
  },
  presenceSubOnline: {
    color: "#16A34A",
    fontWeight: "600",
  },
  timeText: { fontSize: 12, color: COLORS.textSecondary },
  rowBottom: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  lastMsgWrap: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    flex: 1,
  },
  lastMsg: { fontSize: 13, color: COLORS.textSecondary, flex: 1 },
  lastMsgUnread: { color: COLORS.textPrimary, fontWeight: "700" },
  unreadBadge: {
    minWidth: 20,
    height: 20,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandPrimary,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 6,
  },
  unreadText: { fontSize: 11, fontWeight: "700", color: COLORS.white },
  emptyBox: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    paddingVertical: 64,
    paddingHorizontal: 32,
  },
  emptyTitle: {
    fontSize: 16,
    fontWeight: "700",
    color: COLORS.textPrimary,
    marginTop: 12,
  },
  emptySub: {
    fontSize: 13,
    color: COLORS.textSecondary,
    textAlign: "center",
    marginTop: 4,
  },
});
