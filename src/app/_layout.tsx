import { Stack, usePathname, useRouter, useSegments } from "expo-router";
import { requireOptionalNativeModule } from "expo-modules-core";
import * as SplashScreen from "expo-splash-screen";
import { StatusBar } from "expo-status-bar";
import {
  QueryClientProvider,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { AppState } from "react-native";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { ReconsentModal } from "@/components/auth/ReconsentModal";
import { AnimatedSplashOverlay } from "@/components/common/AnimatedSplashOverlay";
import { AppUpdateModal } from "@/components/common/AppUpdateModal";
import { BlockingAnnouncementModal } from "@/components/common/BlockingAnnouncementModal";
import {
  InAppNotificationBanner,
  navigateFromNotificationData,
} from "@/components/common/InAppNotificationBanner";
import { WalletModalHost } from "@/components/wallet/WalletTopAction";
import {
  ChatListItem,
  ChatMessageItem,
  ChatParticipant,
} from "@/services/chatService";
import {
  initOneSignal,
  loginOneSignal,
  logoutOneSignal,
} from "@/services/oneSignalClient";
import { appQueryClient, clearQueryCache } from "@/services/queryClient";
import {
  disconnectChatSocket,
  getChatSocket,
  handleSocketAppState,
} from "@/services/socketClient";
import { userService } from "@/services/userService";
import { useAuthStore } from "@/store/authStore";
import { useInAppAlertStore } from "@/store/inAppAlertStore";
import {
  MatchRoomItem,
  PublicPlayerProfile,
  UserProfileData,
} from "@/types";

if (requireOptionalNativeModule("ExpoSplashScreen")) {
  void SplashScreen.preventAutoHideAsync().catch(() => {});
}

interface ChatMessagesCache {
  _id: string;
  participants: ChatParticipant[];
  messages: ChatMessageItem[];
}

function AuthGuard() {
  const hydrated = useAuthStore((s) => s.hydrated);
  const accessToken = useAuthStore((s) => s.accessToken);
  const segments = useSegments();
  const router = useRouter();

  useEffect(() => {
    if (!hydrated) return;
    const inAuthGroup = segments[0] === "(auth)";
    const isOnboarding = inAuthGroup && segments[1] === "complete-profile";
    if (!accessToken && !inAuthGroup) {
      router.replace("/(auth)/login");
    } else if (accessToken && inAuthGroup && !isOnboarding) {
      router.replace("/(tabs)");
    }
  }, [hydrated, accessToken, segments, router]);

  return null;
}

function ChatSocketSync() {
  const hydrated = useAuthStore((s) => s.hydrated);
  const hasSession = useAuthStore((s) => Boolean(s.accessToken));
  const queryClient = useQueryClient();
  const router = useRouter();
  const pathname = usePathname();
  const pathnameRef = useRef(pathname);
  pathnameRef.current = pathname;

  useEffect(() => {
    initOneSignal((data) => {
      navigateFromNotificationData(data, router);
    });
  }, [router]);

  const profileQuery = useQuery({
    queryKey: ["user-profile"],
    queryFn: async () => (await userService.getProfile()).data,
    enabled: hydrated && hasSession,
  });

  useEffect(() => {
    if (!hydrated) return;
    if (!hasSession) {
      logoutOneSignal();
      return;
    }
    const uid = profileQuery.data?._id;
    if (uid) {
      loginOneSignal(String(uid));
    }
  }, [hydrated, hasSession, profileQuery.data?._id]);

  useEffect(() => {
    if (!hydrated) return;
    if (!hasSession) {
      disconnectChatSocket();
      useInAppAlertStore.getState().dismissAlert();
      void clearQueryCache();
      return;
    }

    const socket = getChatSocket();
    if (!socket) return;

    const refreshChatQueries = () => {
      void queryClient.invalidateQueries({ queryKey: ["chat-unread-count"] });
      void queryClient.invalidateQueries({ queryKey: ["chats-list"] });
    };

    const onConnect = () => {
      refreshChatQueries();
      void queryClient.invalidateQueries({ queryKey: ["chat-messages"] });
      void queryClient.invalidateQueries({ queryKey: ["active-rooms"] });
    };

    const onRoomCreated = (room: MatchRoomItem) => {
      if (!room?._id) return;
      queryClient.setQueryData<MatchRoomItem[]>(["active-rooms"], (prev) => {
        const list = Array.isArray(prev) ? prev : [];
        const filtered = list.filter((r) => r._id !== room._id);
        return [{ ...room, isCopiedByMe: false }, ...filtered];
      });
    };

    const onRoomCopied = (payload: { _id?: string; copyCount?: number }) => {
      const id = String(payload?._id || "");
      if (!id || typeof payload?.copyCount !== "number") return;
      queryClient.setQueryData<MatchRoomItem[]>(["active-rooms"], (prev) => {
        if (!Array.isArray(prev)) return prev;
        return prev.map((r) =>
          r._id === id ? { ...r, copyCount: payload.copyCount! } : r
        );
      });
    };

    const onRoomDeleted = (payload: { _id?: string }) => {
      const id = String(payload?._id || "");
      if (!id) return;
      queryClient.setQueryData<MatchRoomItem[]>(["active-rooms"], (prev) => {
        if (!Array.isArray(prev)) return prev;
        return prev.filter((r) => r._id !== id);
      });
    };

    const onSendMessage = (envelope: { data?: ChatMessageItem }) => {
      const msg = envelope?.data;
      if (msg?.chatId) {
        const cid = String(msg.chatId);
        queryClient.setQueryData<ChatMessagesCache>(
          ["chat-messages", cid],
          (prev) => {
            if (!prev) return prev;
            const existsById = prev.messages.some((m) => m._id === msg._id);
            if (existsById) {
              return {
                ...prev,
                messages: prev.messages.map((m) =>
                  m._id === msg._id ? { ...m, ...msg } : m
                ),
              };
            }
            if (msg.clientTempId) {
              const hasTemp = prev.messages.some(
                (m) =>
                  m.clientTempId === msg.clientTempId ||
                  m._id === msg.clientTempId
              );
              if (hasTemp) {
                return {
                  ...prev,
                  messages: prev.messages.map((m) =>
                    m.clientTempId === msg.clientTempId ||
                    m._id === msg.clientTempId
                      ? msg
                      : m
                  ),
                };
              }
            }
            return { ...prev, messages: [msg, ...prev.messages] };
          }
        );
      }
      refreshChatQueries();
    };

    const onPresenceUpdate = (payload: {
      userId?: string;
      authId?: string;
      isOnline?: boolean;
      lastSeenAt?: string | null;
    }) => {
      const uid = String(payload?.userId || "");
      if (!uid) return;
      const isOnline = Boolean(payload.isOnline);
      const nextLastSeen = isOnline
        ? undefined
        : (payload.lastSeenAt ?? new Date().toISOString());

      queryClient.setQueryData<ChatListItem[]>(["chats-list"], (prev) => {
        if (!Array.isArray(prev)) return prev;
        return prev.map((chat) => ({
          ...chat,
          participants: chat.participants.map((p) =>
            String(p._id) === uid
              ? {
                  ...p,
                  isOnline,
                  lastSeenAt: isOnline ? p.lastSeenAt : nextLastSeen,
                }
              : p
          ),
        }));
      });

      queryClient.setQueriesData<ChatMessagesCache>(
        { queryKey: ["chat-messages"] },
        (prev) => {
          if (!prev) return prev;
          return {
            ...prev,
            participants: prev.participants.map((p) =>
              String(p._id) === uid
                ? {
                    ...p,
                    isOnline,
                    lastSeenAt: isOnline ? p.lastSeenAt : nextLastSeen,
                  }
                : p
            ),
          };
        }
      );

      if (payload.authId) {
        queryClient.setQueryData<PublicPlayerProfile>(
          ["public-player-profile", String(payload.authId)],
          (prev) =>
            prev
              ? {
                  ...prev,
                  isOnline,
                  lastSeenAt: isOnline ? prev.lastSeenAt : nextLastSeen,
                }
              : prev
        );
      }
    };

    const onMessagesDelivered = (payload: {
      chatId?: string;
      deliveredTo?: string;
      deliveredAt?: string;
    }) => {
      const cid = String(payload?.chatId || "");
      const deliveredTo = String(payload?.deliveredTo || "");
      if (!cid || !deliveredTo) return;
      const deliveredAt = payload.deliveredAt ?? new Date().toISOString();

      queryClient.setQueryData<ChatMessagesCache>(
        ["chat-messages", cid],
        (prev) => {
          if (!prev) return prev;
          return {
            ...prev,
            messages: prev.messages.map((m) =>
              String(m.receiver) === deliveredTo &&
              !m.isRead &&
              (m.status === undefined ||
                m.status === "sent" ||
                m.status === "sending")
                ? {
                    ...m,
                    status: "delivered",
                    deliveredAt: m.deliveredAt ?? deliveredAt,
                  }
                : m
            ),
          };
        }
      );

      queryClient.setQueryData<ChatListItem[]>(["chats-list"], (prev) => {
        if (!Array.isArray(prev)) return prev;
        return prev.map((chat) => {
          if (String(chat._id) !== cid) return chat;
          const lm = chat.lastMessage;
          if (
            lm &&
            String(lm.receiver) === deliveredTo &&
            !lm.isRead &&
            (lm.status === undefined || lm.status === "sent")
          ) {
            return {
              ...chat,
              lastMessage: {
                ...lm,
                status: "delivered",
                deliveredAt: lm.deliveredAt ?? deliveredAt,
              },
            };
          }
          return chat;
        });
      });
    };

    const onMessagesSeen = (payload: {
      chatId?: string;
      seenBy?: string;
      readAt?: string;
    }) => {
      const cid = String(payload?.chatId || "");
      const seenBy = String(payload?.seenBy || "");
      if (!cid || !seenBy) return;
      const readAt = payload.readAt ?? new Date().toISOString();

      queryClient.setQueryData<ChatMessagesCache>(
        ["chat-messages", cid],
        (prev) => {
          if (!prev) return prev;
          return {
            ...prev,
            messages: prev.messages.map((m) =>
              String(m.receiver) === seenBy
                ? {
                    ...m,
                    isRead: true,
                    status: "read",
                    readAt: m.readAt ?? readAt,
                    deliveredAt: m.deliveredAt ?? readAt,
                  }
                : m
            ),
          };
        }
      );

      const myProfile = queryClient.getQueryData<UserProfileData>([
        "user-profile",
      ]);
      const myUserId = myProfile?._id ? String(myProfile._id) : "";

      queryClient.setQueryData<ChatListItem[]>(["chats-list"], (prev) => {
        if (!Array.isArray(prev)) return prev;
        return prev.map((chat) => {
          if (String(chat._id) !== cid) return chat;
          const lm = chat.lastMessage;
          const nextLastMessage =
            lm && String(lm.receiver) === seenBy
              ? {
                  ...lm,
                  isRead: true,
                  status: "read" as const,
                  readAt: lm.readAt ?? readAt,
                  deliveredAt: lm.deliveredAt ?? readAt,
                }
              : lm;
          return {
            ...chat,
            unreadCount:
              myUserId && seenBy === myUserId ? 0 : chat.unreadCount,
            lastMessage: nextLastMessage,
          };
        });
      });

      void queryClient.invalidateQueries({ queryKey: ["chat-unread-count"] });
    };

    const onNotification = (payload: {
      id?: string;
      title?: string;
      message?: string;
      type?: string;
      data?: Record<string, unknown>;
    }) => {
      const title = String(payload?.title || "").trim();
      const message = String(payload?.message || "").trim();
      if (!title || !message) return;

      const notifType = String(payload?.type || payload?.data?.type || "system");
      void queryClient.invalidateQueries({ queryKey: ["my-notifications"] });
      void queryClient.invalidateQueries({ queryKey: ["my-notifications-unread"] });
      if (
        notifType === "wallet" ||
        notifType === "coin_topup" ||
        notifType === "coin_withdraw" ||
        notifType === "referral_reward" ||
        notifType === "daily_bonus" ||
        notifType === "payment" ||
        notifType === "reward"
      ) {
        void queryClient.invalidateQueries({ queryKey: ["my-wallet"] });
      }
      if (notifType === "announcement") {
        void queryClient.invalidateQueries({ queryKey: ["announcements-list"] });
        void queryClient.invalidateQueries({ queryKey: ["announcement-summary"] });
        void queryClient.invalidateQueries({ queryKey: ["announcements-blocking"] });
      }
      const chatId = payload?.data?.chatId ? String(payload.data.chatId) : "";
      if (
        notifType === "chat" &&
        chatId &&
        pathnameRef.current === `/chat/${chatId}`
      ) {
        return;
      }
      const threadId = payload?.data?.threadId ? String(payload.data.threadId) : "";
      if (
        (notifType === "marketplace_chat" ||
          notifType === "marketplace_escalation" ||
          notifType === "marketplace_dispute" ||
          notifType === "marketplace") &&
        threadId &&
        pathnameRef.current === `/marketplace/chat/${threadId}`
      ) {
        return;
      }

      useInAppAlertStore.getState().showAlert({
        id: String(payload?.id || `${Date.now()}-${Math.random()}`),
        title,
        message,
        type: notifType,
        data: payload?.data,
      });
    };

    const onAnnouncementUpdated = () => {
      void queryClient.invalidateQueries({ queryKey: ["announcements-list"] });
      void queryClient.invalidateQueries({ queryKey: ["announcement-summary"] });
      void queryClient.invalidateQueries({ queryKey: ["announcements-blocking"] });
    };

    const onGiveawayUpdated = () => {
      void queryClient.invalidateQueries({ queryKey: ["giveaways"] });
      void queryClient.invalidateQueries({ queryKey: ["my-wallet"] });
    };

    const onMarketplaceUpdated = (payload: { threadId?: string }) => {
      void queryClient.invalidateQueries({ queryKey: ["marketplace-threads"] });
      void queryClient.invalidateQueries({ queryKey: ["my-wallet"] });
      void queryClient.invalidateQueries({ queryKey: ["marketplace-listings"] });
      if (payload?.threadId) {
        void queryClient.invalidateQueries({
          queryKey: ["marketplace-thread", payload.threadId],
        });
      }
    };

    const onMarketplaceListingUnavailable = () => {
      void queryClient.invalidateQueries({ queryKey: ["marketplace-listings"] });
      void queryClient.invalidateQueries({ queryKey: ["marketplace-listing-detail"] });
      void queryClient.invalidateQueries({ queryKey: ["my-marketplace-listings"] });
    };

    const appStateSub = AppState.addEventListener("change", (nextState) => {
      handleSocketAppState(nextState);
      if (nextState === "active") {
        refreshChatQueries();
        void queryClient.invalidateQueries({ queryKey: ["chat-messages"] });
        void queryClient.invalidateQueries({ queryKey: ["active-rooms"] });
        void queryClient.invalidateQueries({ queryKey: ["my-wallet"] });
        void queryClient.invalidateQueries({ queryKey: ["giveaways"] });
        void queryClient.invalidateQueries({ queryKey: ["announcement-summary"] });
        void queryClient.invalidateQueries({ queryKey: ["announcements-blocking"] });
      }
    });

    socket.on("connect", onConnect);
    socket.on("send_message", onSendMessage);
    socket.on("presence-update", onPresenceUpdate);
    socket.on("messages-delivered", onMessagesDelivered);
    socket.on("messages-seen", onMessagesSeen);
    socket.on("room:created", onRoomCreated);
    socket.on("room:copied", onRoomCopied);
    socket.on("room:deleted", onRoomDeleted);
    socket.on("notification", onNotification);
    socket.on("announcement:updated", onAnnouncementUpdated);
    socket.on("giveaway:updated", onGiveawayUpdated);
    socket.on("marketplace:message", onMarketplaceUpdated);
    socket.on("marketplace:order_updated", onMarketplaceUpdated);
    socket.on("marketplace:listing_unavailable", onMarketplaceListingUnavailable);

    return () => {
      appStateSub.remove();
      socket.off("connect", onConnect);
      socket.off("send_message", onSendMessage);
      socket.off("presence-update", onPresenceUpdate);
      socket.off("messages-delivered", onMessagesDelivered);
      socket.off("messages-seen", onMessagesSeen);
      socket.off("room:created", onRoomCreated);
      socket.off("room:copied", onRoomCopied);
      socket.off("room:deleted", onRoomDeleted);
      socket.off("notification", onNotification);
      socket.off("announcement:updated", onAnnouncementUpdated);
      socket.off("giveaway:updated", onGiveawayUpdated);
      socket.off("marketplace:message", onMarketplaceUpdated);
      socket.off("marketplace:order_updated", onMarketplaceUpdated);
      socket.off("marketplace:listing_unavailable", onMarketplaceListingUnavailable);
    };
  }, [hydrated, hasSession, queryClient]);

  return null;
}

export default function RootLayout() {
  const hydrate = useAuthStore((s) => s.hydrate);
  const hydrated = useAuthStore((s) => s.hydrated);
  const [splashDone, setSplashDone] = useState(false);

  useEffect(() => {
    hydrate();
  }, [hydrate]);

  const handleHideNativeSplash = useCallback(async () => {
    if (requireOptionalNativeModule("ExpoSplashScreen")) {
      await SplashScreen.hideAsync();
    }
  }, []);

  return (
    <SafeAreaProvider>
      <QueryClientProvider client={appQueryClient}>
        <StatusBar style={splashDone ? "dark" : "light"} />
        <AuthGuard />
        <ChatSocketSync />
        <Stack
          screenOptions={{
            headerShown: false,
            animation: "fade",
          }}
        >
          <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
          <Stack.Screen name="(auth)" options={{ headerShown: false }} />
          <Stack.Screen name="edit-profile" options={{ headerShown: false }} />
          <Stack.Screen name="profile" options={{ headerShown: false }} />
          <Stack.Screen name="chat" options={{ headerShown: false }} />
          <Stack.Screen name="marketplace" options={{ headerShown: false }} />
          <Stack.Screen name="announcements" options={{ headerShown: false }} />
          <Stack.Screen name="notifications" options={{ headerShown: false }} />
          <Stack.Screen name="feedback" options={{ headerShown: false }} />
        </Stack>
        <ReconsentModal />
        <BlockingAnnouncementModal />
        <AppUpdateModal ready={hydrated && splashDone} />
        <InAppNotificationBanner />
        <WalletModalHost />
        {!splashDone ? (
          <AnimatedSplashOverlay
            ready={hydrated}
            onNativeSplashHide={handleHideNativeSplash}
            onFinish={() => setSplashDone(true)}
          />
        ) : null}
      </QueryClientProvider>
    </SafeAreaProvider>
  );
}
