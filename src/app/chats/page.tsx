"use client";

import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  CheckCheck,
  ImagePlus,
  MessageCircle,
  RefreshCw,
  Search,
  Send,
  X,
} from "lucide-react";
import { DashboardShell } from "@/components/DashboardShell";
import { adminAuthService, adminChatService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";
import type {
  AdminChatListItem,
  AdminChatMessageItem,
  AdminChatParticipant,
} from "@/types";
import { formatLocalDateTime, parseUtcDate } from "@/utils/dateTime";

function formatShortTime(value?: string | null): string {
  const d = parseUtcDate(value);
  if (!d) return "";
  const diffMs = Date.now() - d.getTime();
  const mins = Math.floor(diffMs / 60_000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function getPeer(
  participants: AdminChatParticipant[],
  myAdminId: string
): AdminChatParticipant | undefined {
  return (
    participants.find((p) => p._id !== myAdminId) ?? participants[0]
  );
}

function ReceiptIcon({ msg }: { msg: AdminChatMessageItem }) {
  if (msg.isRead || msg.status === "read") {
    return <CheckCheck className="w-3.5 h-3.5 text-sky-400" strokeWidth={2.2} />;
  }
  if (msg.status === "delivered" || Boolean(msg.deliveredAt)) {
    return <CheckCheck className="w-3.5 h-3.5 text-white/75" strokeWidth={2} />;
  }
  return <Check className="w-3.5 h-3.5 text-white/75" strokeWidth={2} />;
}

function AdminChatsWorkspace() {
  const searchParams = useSearchParams();
  const initialChatId = searchParams.get("chatId") || "";
  const queryClient = useQueryClient();

  const storedProfile = useAdminAuthStore((s) => s.profile);
  const accessToken = useAdminAuthStore((s) => s.accessToken);

  const profileQ = useQuery({
    queryKey: ["admin-profile-self"],
    queryFn: async () => (await adminAuthService.getAdminProfile()).data,
    enabled: Boolean(accessToken) && !storedProfile?._id,
  });

  const myAdminId = storedProfile?._id || profileQ.data?._id || "";

  const [selectedChatId, setSelectedChatId] = useState<string>(initialChatId);
  const [search, setSearch] = useState("");
  const [text, setText] = useState("");
  const [photos, setPhotos] = useState<string[]>([]);
  const [uploading, setUploading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [zoomUri, setZoomUri] = useState<string | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const lastMarkedRef = useRef<string>("");

  useEffect(() => {
    if (initialChatId) {
      setSelectedChatId(initialChatId);
    }
  }, [initialChatId]);

  const chatsQ = useQuery({
    queryKey: ["admin-chats"],
    queryFn: async () => (await adminChatService.getChats()).data ?? [],
    enabled: Boolean(accessToken),
    refetchInterval: 5_000,
  });

  const chats: AdminChatListItem[] = useMemo(
    () => (Array.isArray(chatsQ.data) ? chatsQ.data : []),
    [chatsQ.data]
  );

  useEffect(() => {
    if (!selectedChatId && chats.length > 0) {
      setSelectedChatId(chats[0]!._id);
    }
  }, [chats, selectedChatId]);

  const filteredChats = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return chats;
    return chats.filter((c) => {
      const peer = getPeer(c.participants || [], myAdminId);
      const name = (peer?.name || "").toLowerCase();
      const email = (peer?.email || "").toLowerCase();
      const last = (c.lastMessage?.message || "").toLowerCase();
      return name.includes(q) || email.includes(q) || last.includes(q);
    });
  }, [chats, myAdminId, search]);

  const messagesQ = useQuery({
    queryKey: ["admin-chat-messages", selectedChatId],
    queryFn: async () =>
      (await adminChatService.getMessages(selectedChatId, 1, 80)).data,
    enabled: Boolean(accessToken && selectedChatId),
    refetchInterval: 3_000,
  });

  const activeChatSummary = chats.find((c) => c._id === selectedChatId);
  const activeParticipants =
    messagesQ.data?.participants ?? activeChatSummary?.participants ?? [];
  const activePeer = getPeer(activeParticipants, myAdminId);

  const orderedMessages = useMemo(() => {
    const raw = messagesQ.data?.messages ?? [];
    return [...raw].reverse();
  }, [messagesQ.data?.messages]);

  useEffect(() => {
    if (!selectedChatId || !orderedMessages.length) return;
    const hasUnreadFromPeer = orderedMessages.some(
      (m) => myAdminId && String(m.receiver) === myAdminId && !m.isRead
    );
    const sig = `${selectedChatId}:${orderedMessages[orderedMessages.length - 1]?._id}`;
    if (
      (hasUnreadFromPeer || (activeChatSummary?.unreadCount ?? 0) > 0) &&
      lastMarkedRef.current !== sig
    ) {
      lastMarkedRef.current = sig;
      void adminChatService.markAsSeen(selectedChatId).then(() => {
        void queryClient.invalidateQueries({ queryKey: ["admin-chats"] });
        void queryClient.invalidateQueries({
          queryKey: ["admin-chat-unread-count"],
        });
      });
    }
  }, [
    selectedChatId,
    orderedMessages,
    myAdminId,
    activeChatSummary?.unreadCount,
    queryClient,
  ]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [selectedChatId, orderedMessages.length]);

  const sendMut = useMutation({
    mutationFn: async () => {
      if (!selectedChatId || !activePeer?._id) {
        throw new Error("Select a conversation first.");
      }
      return adminChatService.sendMessage({
        chatId: selectedChatId,
        receiverId: activePeer._id,
        message: text.trim(),
        photos,
        clientTempId: `adm_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
      });
    },
    onSuccess: () => {
      setErrorMsg(null);
      setText("");
      setPhotos([]);
      void queryClient.invalidateQueries({
        queryKey: ["admin-chat-messages", selectedChatId],
      });
      void queryClient.invalidateQueries({ queryKey: ["admin-chats"] });
    },
    onError: (err: unknown) => {
      const msg =
        (err as { response?: { data?: { message?: string } }; message?: string })
          ?.response?.data?.message ||
        (err instanceof Error ? err.message : "Failed to send message.");
      setErrorMsg(msg);
    },
  });

  const handleUploadPhoto = async (file: File) => {
    if (photos.length >= 2) return;
    setErrorMsg(null);
    setUploading(true);
    try {
      const sigRes = await adminChatService.getUploadSignature();
      const sig = sigRes.data as Record<string, unknown>;
      if (!sig?.configured) {
        throw new Error("Cloudinary upload is not configured on backend.");
      }
      const fd = new FormData();
      fd.append("file", file);
      fd.append("api_key", String(sig.apiKey));
      fd.append("timestamp", String(sig.timestamp));
      fd.append("signature", String(sig.signature));
      fd.append("folder", String(sig.folder));
      if (sig.transformation) {
        fd.append("transformation", String(sig.transformation));
      }
      const res = await fetch(String(sig.uploadUrl), {
        method: "POST",
        body: fd,
      });
      const data = await res.json();
      if (!res.ok || !data?.secure_url) {
        throw new Error(data?.error?.message || "Photo upload failed");
      }
      setPhotos((prev) => [...prev, String(data.secure_url)].slice(0, 2));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Photo upload failed");
    } finally {
      setUploading(false);
    }
  };

  const handleSend = () => {
    if ((!text.trim() && photos.length === 0) || sendMut.isPending) return;
    sendMut.mutate();
  };

  return (
    <DashboardShell>
      <div className="flex flex-wrap items-center justify-between gap-4 mb-5">
        <div>
          <h1 className="text-2xl lg:text-3xl font-extrabold tracking-tight text-ink">
            Winner Chats
          </h1>
          <p className="text-sm text-ink-secondary mt-1">
            View incoming messages from giveaway winners and reply directly in real time.
          </p>
        </div>

        <button
          type="button"
          onClick={() => {
            void chatsQ.refetch();
            if (selectedChatId) {
              void messagesQ.refetch();
            }
          }}
          className="px-4 py-2 rounded-full bg-surface text-xs font-semibold text-ink flex items-center gap-1.5 hover:bg-surface/80"
        >
          <RefreshCw
            className={`w-3.5 h-3.5 ${
              chatsQ.isFetching || messagesQ.isFetching ? "animate-spin" : ""
            }`}
            strokeWidth={1.75}
          />
          Refresh
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 h-[calc(100vh-12.5rem)] min-h-[520px]">
        {/* Left Conversation Sidebar */}
        <div className="lg:col-span-4 bg-surface rounded-2xl flex flex-col overflow-hidden">
          <div className="p-3.5 border-b border-ink/5">
            <div className="relative">
              <Search
                className="w-4 h-4 text-ink-muted absolute left-3.5 top-1/2 -translate-y-1/2"
                strokeWidth={1.75}
              />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search winner name, email, message..."
                className="w-full pl-9 pr-3.5 py-2 rounded-xl bg-canvas text-xs text-ink outline-none"
              />
            </div>
          </div>

          <div className="flex-1 overflow-y-auto divide-y divide-ink/5">
            {chatsQ.isLoading ? (
              <div className="p-8 text-center text-xs text-ink-secondary">
                Loading conversations...
              </div>
            ) : filteredChats.length === 0 ? (
              <div className="p-8 text-center space-y-2">
                <MessageCircle
                  className="w-8 h-8 text-ink-muted mx-auto"
                  strokeWidth={1.5}
                />
                <div className="text-sm font-bold text-ink">No chats yet</div>
                <div className="text-xs text-ink-secondary">
                  Chats with giveaway winners will appear here automatically.
                </div>
              </div>
            ) : (
              filteredChats.map((chat) => {
                const peer = getPeer(chat.participants || [], myAdminId);
                const name = peer?.name || "Player";
                const initial = (name[0] || "P").toUpperCase();
                const isSelected = chat._id === selectedChatId;
                const unread = chat.unreadCount ?? 0;
                const preview = chat.lastMessage?.message
                  ? chat.lastMessage.message
                  : chat.lastMessage?.photos?.length
                  ? "Sent a photo"
                  : "No messages yet";

                return (
                  <button
                    key={chat._id}
                    type="button"
                    onClick={() => setSelectedChatId(chat._id)}
                    className={`w-full text-left p-3.5 flex items-center gap-3 transition-colors ${
                      isSelected ? "bg-brand-tint/70" : "hover:bg-canvas/60"
                    }`}
                  >
                    <div className="relative shrink-0">
                      {peer?.profile_image ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img
                          src={peer.profile_image}
                          alt={name}
                          className="w-10 h-10 rounded-full object-cover bg-canvas"
                        />
                      ) : (
                        <div className="w-10 h-10 rounded-full bg-brand-tint text-brand flex items-center justify-center font-extrabold text-sm">
                          {initial}
                        </div>
                      )}
                      {peer?.isOnline ? (
                        <span className="absolute right-0 bottom-0 w-2.5 h-2.5 rounded-full bg-emerald-500 ring-2 ring-surface" />
                      ) : null}
                    </div>

                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-bold text-ink truncate">
                          {name}
                        </span>
                        <span className="text-[11px] text-ink-muted shrink-0 tabular-nums">
                          {formatShortTime(
                            chat.lastMessage?.createdAt ?? chat.updatedAt
                          )}
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-2 mt-0.5">
                        <span
                          className={`text-xs truncate ${
                            unread > 0
                              ? "font-semibold text-ink"
                              : "text-ink-secondary"
                          }`}
                        >
                          {preview}
                        </span>
                        {unread > 0 ? (
                          <span className="px-2 py-0.5 rounded-full bg-brand text-white text-[11px] font-bold shrink-0 tabular-nums">
                            {unread}
                          </span>
                        ) : null}
                      </div>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>

        {/* Right Active Chat Panel */}
        <div className="lg:col-span-8 bg-surface rounded-2xl flex flex-col overflow-hidden">
          {!selectedChatId ? (
            <div className="flex-1 flex flex-col items-center justify-center p-8 text-center">
              <MessageCircle
                className="w-10 h-10 text-ink-muted mb-3"
                strokeWidth={1.5}
              />
              <div className="text-base font-bold text-ink">
                Select a conversation
              </div>
              <p className="text-xs text-ink-secondary mt-1 max-w-sm">
                Choose a winner from the sidebar to view their messages and reply.
              </p>
            </div>
          ) : (
            <>
              {/* Chat Header */}
              <div className="px-5 py-3.5 border-b border-ink/5 flex items-center justify-between gap-3 bg-canvas/40">
                <div className="flex items-center gap-3 min-w-0">
                  {activePeer?.profile_image ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={activePeer.profile_image}
                      alt={activePeer.name || "Player"}
                      className="w-10 h-10 rounded-full object-cover bg-canvas shrink-0"
                    />
                  ) : (
                    <div className="w-10 h-10 rounded-full bg-brand-tint text-brand flex items-center justify-center font-extrabold text-sm shrink-0">
                      {(activePeer?.name?.[0] || "P").toUpperCase()}
                    </div>
                  )}
                  <div className="min-w-0">
                    <div className="text-sm font-bold text-ink truncate">
                      {activePeer?.name || "Player"}
                    </div>
                    <div className="text-xs text-ink-secondary truncate">
                      {activePeer?.isOnline
                        ? "Online now"
                        : activePeer?.lastSeenAt
                        ? `Last seen ${formatLocalDateTime(activePeer.lastSeenAt)}`
                        : activePeer?.email || "Direct message"}
                    </div>
                  </div>
                </div>
              </div>

              {/* Messages Feed */}
              <div className="flex-1 overflow-y-auto p-5 space-y-3 bg-canvas/30">
                {messagesQ.isLoading ? (
                  <div className="text-center py-10 text-xs text-ink-secondary">
                    Loading messages...
                  </div>
                ) : orderedMessages.length === 0 ? (
                  <div className="text-center py-10 text-xs text-ink-secondary">
                    No messages yet. Say hello to the winner below.
                  </div>
                ) : (
                  orderedMessages.map((msg) => {
                    const isMine =
                      Boolean(myAdminId) && String(msg.sender) === myAdminId;
                    return (
                      <div
                        key={msg._id}
                        className={`flex ${
                          isMine ? "justify-end" : "justify-start"
                        }`}
                      >
                        <div
                          className={`max-w-[78%] rounded-2xl px-4 py-2.5 space-y-1.5 ${
                            isMine
                              ? "bg-brand text-white rounded-br-sm"
                              : "bg-surface text-ink rounded-bl-sm shadow-sm"
                          }`}
                        >
                          {msg.photos && msg.photos.length > 0 ? (
                            <div className="flex flex-wrap gap-2">
                              {msg.photos.map((uri, idx) => (
                                <button
                                  key={`${uri}-${idx}`}
                                  type="button"
                                  onClick={() => setZoomUri(uri)}
                                  className="block rounded-xl overflow-hidden"
                                >
                                  {/* eslint-disable-next-line @next/next/no-img-element */}
                                  <img
                                    src={uri}
                                    alt="Chat attachment"
                                    className="max-h-52 w-auto rounded-xl object-cover"
                                  />
                                </button>
                              ))}
                            </div>
                          ) : null}

                          {msg.message ? (
                            <div className="text-sm whitespace-pre-wrap break-words leading-relaxed">
                              {msg.message}
                            </div>
                          ) : null}

                          <div
                            className={`flex items-center justify-end gap-1.5 text-[10px] tabular-nums ${
                              isMine ? "text-white/80" : "text-ink-muted"
                            }`}
                          >
                            <span>{formatLocalDateTime(msg.createdAt)}</span>
                            {isMine ? <ReceiptIcon msg={msg} /> : null}
                          </div>
                        </div>
                      </div>
                    );
                  })
                )}
                <div ref={messagesEndRef} />
              </div>

              {/* Error Banner */}
              {errorMsg ? (
                <div className="px-4 py-2 bg-brand-tint text-brand text-xs font-semibold flex items-center justify-between">
                  <span>{errorMsg}</span>
                  <button type="button" onClick={() => setErrorMsg(null)}>
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              ) : null}

              {/* Photo Attachment Preview */}
              {photos.length > 0 ? (
                <div className="px-4 pt-3 flex items-center gap-2 border-t border-ink/5 bg-canvas/40">
                  {photos.map((uri, idx) => (
                    <div key={`${uri}-${idx}`} className="relative">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={uri}
                        alt="Attachment preview"
                        className="w-16 h-16 rounded-xl object-cover"
                      />
                      <button
                        type="button"
                        onClick={() =>
                          setPhotos((prev) => prev.filter((_, i) => i !== idx))
                        }
                        className="absolute -top-1.5 -right-1.5 w-5 h-5 rounded-full bg-ink text-white flex items-center justify-center"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </div>
                  ))}
                </div>
              ) : null}

              {/* Message Composer */}
              <div className="p-3.5 border-t border-ink/5 bg-canvas/50 flex items-end gap-2.5">
                <label className="p-2.5 rounded-full bg-surface text-ink-secondary hover:text-ink cursor-pointer shrink-0">
                  <ImagePlus className="w-4 h-4" strokeWidth={1.75} />
                  <input
                    type="file"
                    accept="image/*"
                    className="hidden"
                    disabled={uploading || photos.length >= 2}
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) void handleUploadPhoto(f);
                      e.target.value = "";
                    }}
                  />
                </label>

                <textarea
                  rows={1}
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      handleSend();
                    }
                  }}
                  placeholder={
                    uploading
                      ? "Uploading photo..."
                      : "Reply to winner... (Enter to send)"
                  }
                  className="flex-1 px-4 py-2.5 rounded-2xl bg-surface text-sm text-ink outline-none resize-none max-h-32"
                />

                <button
                  type="button"
                  disabled={
                    (!text.trim() && photos.length === 0) ||
                    sendMut.isPending ||
                    uploading
                  }
                  onClick={handleSend}
                  className="px-4 py-2.5 rounded-full bg-brand text-white text-xs font-bold flex items-center gap-1.5 disabled:opacity-50 shrink-0"
                >
                  <Send className="w-3.5 h-3.5" strokeWidth={2} />
                  {sendMut.isPending ? "Sending..." : "Send"}
                </button>
              </div>
            </>
          )}
        </div>
      </div>

      {/* Image Lightbox */}
      {zoomUri ? (
        <div
          className="fixed inset-0 z-50 bg-ink/80 flex items-center justify-center p-4"
          onClick={() => setZoomUri(null)}
        >
          <button
            type="button"
            onClick={() => setZoomUri(null)}
            className="absolute top-4 right-4 p-2 rounded-full bg-canvas text-ink"
          >
            <X className="w-5 h-5" />
          </button>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={zoomUri}
            alt="Full size attachment"
            className="max-w-full max-h-[88vh] rounded-2xl object-contain"
            onClick={(e) => e.stopPropagation()}
          />
        </div>
      ) : null}
    </DashboardShell>
  );
}

export default function AdminChatsPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-canvas" />}>
      <AdminChatsWorkspace />
    </Suspense>
  );
}
