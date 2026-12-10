import { useCallback, useEffect, useMemo, useRef, useState } from "react";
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
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { SafeAreaView } from "react-native-safe-area-context";
import {
  ArrowLeft,
  Check,
  CheckCheck,
  Clock,
  ImagePlus,
  Send,
  X,
} from "lucide-react-native";
import { FullScreenImageModal } from "@/components/profile/FullScreenImageModal";
import {
  ChatListItem,
  ChatMessageItem,
  ChatParticipant,
  chatService,
  MessageStatus,
} from "@/services/chatService";
import { getChatSocket } from "@/services/socketClient";
import { userService } from "@/services/userService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { formatLastSeen, formatMessageTime } from "@/utils/dateTime";
import { hapticError, hapticLight, hapticMedium, hapticSuccess } from "@/utils/haptics";

interface ChatMessagesCache {
  _id: string;
  participants: ChatParticipant[];
  messages: ChatMessageItem[];
}

function resolveMessageStatus(item: ChatMessageItem): MessageStatus {
  if (item.status === "sending") return "sending";
  if (item.isRead || item.status === "read") return "read";
  if (item.status === "delivered" || Boolean(item.deliveredAt)) {
    return "delivered";
  }
  return "sent";
}

function getStatusLabel(status: MessageStatus): string {
  switch (status) {
    case "sending":
      return "Sending...";
    case "delivered":
      return "Delivered";
    case "read":
      return "Seen";
    default:
      return "Sent";
  }
}

function MessageStatusIcon({ status }: { status: MessageStatus }) {
  if (status === "sending") {
    return <Clock size={12} color="rgba(255,255,255,0.65)" strokeWidth={2} />;
  }
  if (status === "sent") {
    return <Check size={13} color="rgba(255,255,255,0.75)" strokeWidth={2.2} />;
  }
  if (status === "delivered") {
    return (
      <CheckCheck size={13} color="rgba(255,255,255,0.78)" strokeWidth={2.2} />
    );
  }
  return <CheckCheck size={13} color="#7DD3FC" strokeWidth={2.3} />;
}

export default function ChatRoomScreen() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { id: chatId } = useLocalSearchParams<{ id: string }>();

  const [text, setText] = useState("");
  const [photos, setPhotos] = useState<string[]>([]);
  const [uploading, setUploading] = useState(false);
  const [peerTyping, setPeerTyping] = useState(false);
  const [zoomUri, setZoomUri] = useState<string | null>(null);
  const typingTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const markingSeenRef = useRef(false);

  const profileQuery = useQuery({
    queryKey: ["user-profile"],
    queryFn: async () => (await userService.getProfile()).data,
  });

  const messagesQuery = useQuery({
    queryKey: ["chat-messages", chatId],
    queryFn: async () => (await chatService.getMessages(chatId!, 1, 50)).data,
    enabled: Boolean(chatId),
    staleTime: 0,
  });

  useFocusEffect(
    useCallback(() => {
      if (!chatId) return;
      void queryClient.invalidateQueries({
        queryKey: ["chat-messages", chatId],
      });
    }, [chatId, queryClient])
  );

  const myUserId = profileQuery.data?._id ?? "";
  const participants = messagesQuery.data?.participants ?? [];
  const peer =
    participants.find((p) => p._id !== myUserId) ?? participants[0];
  const messages: ChatMessageItem[] = messagesQuery.data?.messages ?? [];

  const hasUnreadFromPeer = useMemo(() => {
    if (!myUserId) return false;
    return messages.some(
      (m) =>
        String(m.sender) !== myUserId &&
        (!m.isRead || m.status !== "read")
    );
  }, [messages, myUserId]);

  const newestMyMessageId = useMemo(() => {
    if (!myUserId) return null;
    const found = messages.find((m) => String(m.sender) === myUserId);
    return found?._id ?? null;
  }, [messages, myUserId]);

  // Single authoritative mark-seen path whenever unread peer messages are visible
  useEffect(() => {
    if (!chatId || !myUserId || !hasUnreadFromPeer || markingSeenRef.current) {
      return;
    }

    markingSeenRef.current = true;
    void chatService
      .markSeen(chatId)
      .then((res) => {
        const readAt = res.data?.readAt ?? new Date().toISOString();
        queryClient.setQueryData<ChatMessagesCache>(
          ["chat-messages", chatId],
          (prev) => {
            if (!prev) return prev;
            return {
              ...prev,
              messages: prev.messages.map((m) =>
                String(m.receiver) === myUserId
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
        queryClient.setQueryData<ChatListItem[]>(["chats-list"], (prev) => {
          if (!Array.isArray(prev)) return prev;
          return prev.map((c) =>
            String(c._id) === String(chatId) ? { ...c, unreadCount: 0 } : c
          );
        });
        void queryClient.invalidateQueries({ queryKey: ["chat-unread-count"] });
        void queryClient.invalidateQueries({ queryKey: ["chats-list"] });
      })
      .finally(() => {
        markingSeenRef.current = false;
      });
  }, [chatId, hasUnreadFromPeer, myUserId, queryClient]);

  // Room-scoped typing & socket error listeners
  useEffect(() => {
    const socket = getChatSocket();
    if (!socket || !chatId) return;

    const onTyping = (payload: {
      chatId: string;
      senderId: string;
      isTyping: boolean;
    }) => {
      if (
        String(payload.chatId) === String(chatId) &&
        String(payload.senderId) !== myUserId
      ) {
        setPeerTyping(Boolean(payload.isTyping));
      }
    };

    const onSocketError = (payload: { message?: string }) => {
      if (payload?.message) {
        Alert.alert("Chat Error", payload.message);
      }
    };

    socket.on("typing", onTyping);
    socket.on("socket_error", onSocketError);

    return () => {
      socket.off("typing", onTyping);
      socket.off("socket_error", onSocketError);
    };
  }, [chatId, myUserId]);

  const handleTextChange = (val: string) => {
    setText(val);
    const socket = getChatSocket();
    if (!socket || !peer?._id || !chatId || !socket.connected) return;
    socket.emit("typing", { chatId, receiverId: peer._id, isTyping: true });
    if (typingTimeoutRef.current) clearTimeout(typingTimeoutRef.current);
    typingTimeoutRef.current = setTimeout(() => {
      if (socket.connected) {
        socket.emit("typing", { chatId, receiverId: peer._id, isTyping: false });
      }
    }, 1500);
  };

  const pickPhotos = async () => {
    const remaining = 2 - photos.length;
    if (remaining <= 0) return;
    try {
      const { requireOptionalNativeModule } = await import("expo-modules-core");
      if (!requireOptionalNativeModule("ExponentImagePicker")) return;
      const ImagePicker = await import("expo-image-picker");
      const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
      if (!perm.granted) return;

      const res = await ImagePicker.launchImageLibraryAsync({
        mediaTypes: ["images"],
        allowsMultipleSelection: remaining > 1,
        selectionLimit: remaining,
        quality: 0.9,
      });
      if (res.canceled || !res.assets?.length) return;

      setUploading(true);
      const urls = await Promise.all(
        res.assets.slice(0, remaining).map((a) =>
          chatService.uploadChatPhoto({
            uri: a.uri,
            fileName: a.fileName,
            mimeType: a.mimeType,
            fileSize: a.fileSize,
          })
        )
      );
      setPhotos((prev) => [...prev, ...urls].slice(0, 2));
      hapticSuccess();
    } catch (err: unknown) {
      hapticError();
      Alert.alert(
        "Upload Failed",
        err instanceof Error ? err.message : "Could not upload photo."
      );
    } finally {
      setUploading(false);
    }
  };

  const handleSend = () => {
    const cleaned = text.trim();
    if ((!cleaned && photos.length === 0) || !peer?._id || !chatId || !myUserId) {
      return;
    }
    const socket = getChatSocket();
    if (!socket) {
      hapticError();
      Alert.alert("Connection Error", "Not connected to chat server.");
      return;
    }
    hapticMedium();

    const clientTempId = `tmp_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    const optimisticMsg: ChatMessageItem = {
      _id: clientTempId,
      clientTempId,
      chatId: String(chatId),
      sender: myUserId,
      receiver: peer._id,
      message: cleaned,
      photos: [...photos],
      status: "sending",
      isRead: false,
      createdAt: new Date().toISOString(),
    };

    queryClient.setQueryData<ChatMessagesCache>(
      ["chat-messages", chatId],
      (prev) => {
        if (!prev) return prev;
        return { ...prev, messages: [optimisticMsg, ...prev.messages] };
      }
    );

    if (!socket.connected) {
      socket.connect();
    }

    socket.emit(
      "send_message",
      {
        chatId,
        receiverId: peer._id,
        message: cleaned,
        photos,
        clientTempId,
      },
      (ack?: { success?: boolean; data?: ChatMessageItem; message?: string }) => {
        if (ack?.success && ack.data) {
          const saved = ack.data;
          queryClient.setQueryData<ChatMessagesCache>(
            ["chat-messages", chatId],
            (prev) => {
              if (!prev) return prev;
              const alreadyReal = prev.messages.some(
                (m) => m._id === saved._id
              );
              if (alreadyReal) {
                return {
                  ...prev,
                  messages: prev.messages
                    .filter((m) => m._id !== clientTempId)
                    .map((m) => (m._id === saved._id ? { ...m, ...saved } : m)),
                };
              }
              return {
                ...prev,
                messages: prev.messages.map((m) =>
                  m._id === clientTempId || m.clientTempId === clientTempId
                    ? saved
                    : m
                ),
              };
            }
          );
          void queryClient.invalidateQueries({ queryKey: ["chats-list"] });
        } else if (ack && ack.success === false) {
          hapticError();
          queryClient.setQueryData<ChatMessagesCache>(
            ["chat-messages", chatId],
            (prev) => {
              if (!prev) return prev;
              return {
                ...prev,
                messages: prev.messages.filter((m) => m._id !== clientTempId),
              };
            }
          );
          Alert.alert("Send Failed", ack.message || "Could not send message.");
        }
      }
    );

    if (socket.connected) {
      socket.emit("typing", { chatId, receiverId: peer._id, isTyping: false });
    }
    setText("");
    setPhotos([]);
  };

  const peerName = peer?.name || "Player";
  const initial = (peerName[0] || "P").toUpperCase();
  const statusLabel = peerTyping
    ? "Typing..."
    : formatLastSeen(peer?.isOnline, peer?.lastSeenAt);
  const isHighlightedStatus = peerTyping || Boolean(peer?.isOnline);

  return (
    <SafeAreaView style={styles.safe} edges={["top", "bottom"]}>
      <KeyboardAvoidingView style={styles.flex} behavior="padding">
        {/* Header */}
        <View style={styles.header}>
          <TouchableOpacity
            onPress={() => {
              hapticLight();
              router.back();
            }}
            style={styles.backBtn}
            hitSlop={10}
          >
            <ArrowLeft size={18} color={COLORS.textPrimary} strokeWidth={2} />
          </TouchableOpacity>

          <View style={styles.headerAvatarWrap}>
            {peer?.profile_image ? (
              <Image
                source={{ uri: peer.profile_image }}
                style={styles.headerAvatar}
              />
            ) : (
              <View style={styles.headerAvatarFallback}>
                <Text style={styles.headerAvatarText}>{initial}</Text>
              </View>
            )}
            {peer?.isOnline ? <View style={styles.headerOnlineDot} /> : null}
          </View>

          <View style={styles.headerMeta}>
            <Text style={styles.peerName} numberOfLines={1}>
              {peerName}
            </Text>
            <Text
              style={[
                styles.statusText,
                isHighlightedStatus && styles.statusTextOnline,
              ]}
              numberOfLines={1}
            >
              {statusLabel}
            </Text>
          </View>
        </View>

        {/* Messages */}
        <FlatList
          data={messages}
          inverted
          keyExtractor={(item) => item._id}
          contentContainerStyle={styles.msgList}
          showsVerticalScrollIndicator={false}
          renderItem={({ item }) => {
            const isMine = String(item.sender) === myUserId;
            const msgStatus = resolveMessageStatus(item);
            const isLatestMine = isMine && item._id === newestMyMessageId;

            return (
              <View
                style={[
                  styles.bubbleWrap,
                  isMine ? styles.bubbleMineWrap : styles.bubblePeerWrap,
                ]}
              >
                <View style={styles.bubbleColumn}>
                  <View
                    style={[
                      styles.bubble,
                      isMine ? styles.bubbleMine : styles.bubblePeer,
                    ]}
                  >
                    {item.photos && item.photos.length > 0 ? (
                      <View style={styles.msgPhotos}>
                        {item.photos.map((uri, idx) => (
                          <TouchableOpacity
                            key={`${uri}-${idx}`}
                            activeOpacity={0.9}
                            onPress={() => {
                              hapticLight();
                              setZoomUri(uri);
                            }}
                          >
                            <Image
                              source={{ uri }}
                              style={styles.msgPhoto}
                              resizeMode="cover"
                            />
                          </TouchableOpacity>
                        ))}
                      </View>
                    ) : null}

                    {item.message ? (
                      <Text
                        style={[
                          styles.msgText,
                          isMine ? styles.msgTextMine : styles.msgTextPeer,
                        ]}
                      >
                        {item.message}
                      </Text>
                    ) : null}

                    <View style={styles.msgMeta}>
                      <Text
                        style={[
                          styles.msgTime,
                          isMine ? styles.msgTimeMine : styles.msgTimePeer,
                        ]}
                      >
                        {formatMessageTime(item.createdAt)}
                      </Text>
                      {isMine ? <MessageStatusIcon status={msgStatus} /> : null}
                    </View>
                  </View>

                  {isLatestMine ? (
                    <Text style={styles.receiptLabel}>
                      {getStatusLabel(msgStatus)}
                    </Text>
                  ) : null}
                </View>
              </View>
            );
          }}
        />

        {/* Selected Photos Preview */}
        {photos.length > 0 ? (
          <View style={styles.previewRow}>
            {photos.map((uri, idx) => (
              <View key={`${uri}-${idx}`} style={styles.previewThumbWrap}>
                <Image source={{ uri }} style={styles.previewThumb} />
                <TouchableOpacity
                  onPress={() => {
                    hapticLight();
                    setPhotos((prev) => prev.filter((_, i) => i !== idx));
                  }}
                  style={styles.removePreviewBtn}
                >
                  <X size={12} color={COLORS.white} />
                </TouchableOpacity>
              </View>
            ))}
          </View>
        ) : null}

        {/* Input Bar */}
        <View style={styles.inputBar}>
          <TouchableOpacity
            onPress={() => {
              hapticLight();
              void pickPhotos();
            }}
            disabled={uploading || photos.length >= 2}
            style={styles.photoBtn}
          >
            {uploading ? (
              <ActivityIndicator size="small" color={COLORS.brandPrimary} />
            ) : (
              <ImagePlus size={20} color={COLORS.brandPrimary} strokeWidth={1.8} />
            )}
          </TouchableOpacity>

          <TextInput
            value={text}
            onChangeText={handleTextChange}
            placeholder="Message..."
            placeholderTextColor={COLORS.textMutedSpec}
            style={styles.input}
          />

          <TouchableOpacity
            onPress={handleSend}
            disabled={!text.trim() && photos.length === 0}
            style={[
              styles.sendBtn,
              !text.trim() && photos.length === 0 && styles.sendDisabled,
            ]}
          >
            <Send size={16} color={COLORS.white} strokeWidth={2} />
          </TouchableOpacity>
        </View>
      </KeyboardAvoidingView>

      <FullScreenImageModal
        imageUri={zoomUri}
        onClose={() => setZoomUri(null)}
      />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: COLORS.bgPrimary },
  flex: { flex: 1 },
  header: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingHorizontal: SPACING.lg,
    paddingVertical: SPACING.md,
    borderBottomWidth: 1,
    borderBottomColor: COLORS.bgSurface,
  },
  backBtn: {
    width: 36,
    height: 36,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  headerAvatarWrap: { position: "relative" },
  headerAvatar: { width: 38, height: 38, borderRadius: RADII.pill },
  headerAvatarFallback: {
    width: 38,
    height: 38,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
  },
  headerAvatarText: {
    fontSize: 15,
    fontWeight: "800",
    color: COLORS.brandPrimary,
  },
  headerOnlineDot: {
    position: "absolute",
    right: -1,
    bottom: -1,
    width: 11,
    height: 11,
    borderRadius: RADII.pill,
    backgroundColor: "#16A34A",
    borderWidth: 2,
    borderColor: COLORS.bgPrimary,
  },
  headerMeta: { flex: 1 },
  peerName: { fontSize: 15, fontWeight: "700", color: COLORS.textPrimary },
  statusText: { fontSize: 12, color: COLORS.textSecondary },
  statusTextOnline: { color: "#16A34A", fontWeight: "600" },
  msgList: { paddingHorizontal: SPACING.lg, paddingVertical: SPACING.md },
  bubbleWrap: { marginBottom: 8, flexDirection: "row" },
  bubbleMineWrap: { justifyContent: "flex-end" },
  bubblePeerWrap: { justifyContent: "flex-start" },
  bubbleColumn: { maxWidth: "78%", alignItems: "flex-end" },
  bubble: {
    borderRadius: RADII.lg,
    paddingHorizontal: 14,
    paddingVertical: 10,
  },
  bubbleMine: { backgroundColor: COLORS.brandPrimary },
  bubblePeer: { backgroundColor: COLORS.bgSurface, alignSelf: "flex-start" },
  msgPhotos: { gap: 6, marginBottom: 6 },
  msgPhoto: { width: 200, height: 150, borderRadius: RADII.sm },
  msgText: { fontSize: 14, lineHeight: 20 },
  msgTextMine: { color: COLORS.white },
  msgTextPeer: { color: COLORS.textPrimary },
  msgMeta: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "flex-end",
    gap: 4,
    marginTop: 4,
  },
  msgTime: { fontSize: 10 },
  msgTimeMine: { color: "rgba(255,255,255,0.75)" },
  msgTimePeer: { color: COLORS.textSecondary },
  receiptLabel: {
    fontSize: 10,
    color: COLORS.textSecondary,
    marginTop: 2,
    marginRight: 4,
  },
  previewRow: {
    flexDirection: "row",
    gap: 8,
    paddingHorizontal: SPACING.lg,
    paddingBottom: 6,
  },
  previewThumbWrap: { position: "relative" },
  previewThumb: { width: 56, height: 56, borderRadius: RADII.sm },
  removePreviewBtn: {
    position: "absolute",
    top: -6,
    right: -6,
    width: 20,
    height: 20,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.textPrimary,
    alignItems: "center",
    justifyContent: "center",
  },
  inputBar: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    paddingHorizontal: SPACING.lg,
    paddingVertical: SPACING.sm,
  },
  photoBtn: {
    width: 42,
    height: 42,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  input: {
    flex: 1,
    height: 42,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    paddingHorizontal: 16,
    fontSize: 14,
    color: COLORS.textPrimary,
  },
  sendBtn: {
    width: 42,
    height: 42,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandPrimary,
    alignItems: "center",
    justifyContent: "center",
  },
  sendDisabled: { opacity: 0.45 },
});
