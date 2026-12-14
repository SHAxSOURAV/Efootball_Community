"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Ban,
  Handshake,
  RefreshCw,
  Search,
  Send,
  ShieldAlert,
  X,
} from "lucide-react";
import { DashboardShell } from "@/components/DashboardShell";
import {
  EscrowResolutionBar,
  formatOrderStatus,
} from "@/components/marketplace/EscrowResolutionBar";
import { adminMarketplaceService, adminUserService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";
import type {
  AdminMarketplaceMessage,
  AdminMarketplaceThread,
  AdminResolveOrderPayload,
} from "@/types";
import { formatLocalDateTime } from "@/utils/dateTime";

export default function AdminMarketplacePage() {
  const queryClient = useQueryClient();
  const accessToken = useAdminAuthStore((s) => s.accessToken);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  const [tab, setTab] = useState<"escalated" | "escrow">("escalated");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState<string>("");
  const [replyText, setReplyText] = useState("");
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const threadsQ = useQuery({
    queryKey: ["admin-marketplace-threads", tab, search, page],
    queryFn: () =>
      adminMarketplaceService.listThreads({
        tab,
        search: search.trim() || undefined,
        page,
        limit: 20,
      }),
    enabled: Boolean(accessToken),
    refetchInterval: 6_000,
  });

  const threads: AdminMarketplaceThread[] = useMemo(
    () => threadsQ.data?.data ?? [],
    [threadsQ.data]
  );

  useEffect(() => {
    if (threads.length === 0) return;
    if (!selectedId || !threads.some((t) => t._id === selectedId)) {
      setSelectedId(threads[0]!._id);
    }
  }, [threads, selectedId]);

  const detailQ = useQuery({
    queryKey: ["admin-marketplace-thread", selectedId],
    queryFn: async () =>
      (await adminMarketplaceService.getThreadMessages(selectedId)).data,
    enabled: Boolean(accessToken && selectedId),
    refetchInterval: 4_000,
  });

  const activeThread = detailQ.data?.thread;
  const activeOrder = detailQ.data?.activeOrder ?? null;
  const messages: AdminMarketplaceMessage[] = useMemo(
    () => detailQ.data?.messages ?? [],
    [detailQ.data]
  );

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [selectedId, messages.length]);

  const refreshAll = () => {
    void queryClient.invalidateQueries({ queryKey: ["admin-marketplace-threads"] });
    void queryClient.invalidateQueries({
      queryKey: ["admin-marketplace-thread", selectedId],
    });
  };

  const sendMutation = useMutation({
    mutationFn: (body: string) =>
      adminMarketplaceService.sendMessage(selectedId, body),
    onSuccess: () => {
      setReplyText("");
      setActionMsg(null);
      refreshAll();
    },
    onError: (err: { message?: string }) => {
      setActionMsg(err?.message || "Failed to send message");
    },
  });

  const resolveMutation = useMutation({
    mutationFn: (payload: AdminResolveOrderPayload) =>
      adminMarketplaceService.resolveOrder(activeOrder!._id, payload),
    onSuccess: () => {
      setActionMsg("Escrow resolved and ledger updated.");
      refreshAll();
    },
    onError: (err: { message?: string }) => {
      setActionMsg(err?.message || "Failed to resolve order");
    },
  });

  const banMutation = useMutation({
    mutationFn: (targetAuthId: string) =>
      adminUserService.manageUserStatus(targetAuthId, {
        action: "BAN",
        reason: "Marketplace trade fraud detected during admin review",
        revoke_sessions: true,
        notify_user: true,
      }),
    onSuccess: (res) => {
      setActionMsg(res.message || "User banned and active trades frozen.");
      refreshAll();
    },
    onError: (err: { message?: string }) => {
      setActionMsg(err?.message || "Failed to ban user");
    },
  });

  const handleBan = (authId: string, roleLabel: string, name?: string) => {
    const label = `${roleLabel} (${name || roleLabel})`;
    if (!window.confirm(`Ban ${label} and freeze their active trades?`)) {
      return;
    }
    banMutation.mutate(authId);
  };

  return (
    <DashboardShell>
      {/* Compact Header + Tab Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <div>
          <h1 className="text-2xl font-extrabold tracking-tight text-ink">
            Trade Chats
          </h1>
          <p className="text-xs text-ink-secondary mt-0.5">
            Escalated disputes and active escrow conversations.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-full bg-surface p-1 gap-1">
            {(["escalated", "escrow"] as const).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => {
                  setTab(t);
                  setPage(1);
                }}
                className={`px-3.5 py-1.5 rounded-full text-xs font-semibold transition-colors ${
                  tab === t
                    ? "bg-brand text-white"
                    : "text-ink-secondary hover:text-ink"
                }`}
              >
                {t === "escalated" ? "Escalated" : "In Escrow"}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={refreshAll}
            className="w-9 h-9 rounded-full bg-surface flex items-center justify-center text-ink-secondary hover:text-ink"
            title="Refresh"
            aria-label="Refresh trade chats"
          >
            <RefreshCw
              className={`w-4 h-4 ${
                threadsQ.isFetching || detailQ.isFetching ? "animate-spin" : ""
              }`}
              strokeWidth={1.75}
            />
          </button>
        </div>
      </div>

      {/* 2-Pane Split */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 h-[calc(100vh-11rem)] min-h-[540px]">
        {/* Left: Thread Sidebar */}
        <div className="lg:col-span-4 bg-surface rounded-2xl flex flex-col overflow-hidden">
          <div className="p-3 border-b border-ink/5">
            <div className="flex items-center gap-2 bg-canvas rounded-xl px-3 h-9">
              <Search className="w-3.5 h-3.5 text-ink-muted shrink-0" />
              <input
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="Search..."
                className="w-full text-xs bg-transparent outline-none text-ink"
              />
              {search ? (
                <button
                  type="button"
                  onClick={() => {
                    setSearch("");
                    setPage(1);
                  }}
                  className="text-ink-muted hover:text-ink"
                  aria-label="Clear search"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              ) : null}
            </div>
          </div>

          <div className="flex-1 overflow-y-auto divide-y divide-ink/5">
            {threadsQ.isLoading ? (
              <div className="p-6 text-center text-xs text-ink-secondary">
                Loading trade chats...
              </div>
            ) : threads.length === 0 ? (
              <div className="p-8 text-center space-y-1.5">
                <Handshake
                  className="w-7 h-7 text-ink-muted mx-auto"
                  strokeWidth={1.5}
                />
                <div className="text-sm font-bold text-ink">
                  {tab === "escalated" ? "No escalated chats" : "No active escrow chats"}
                </div>
                <p className="text-xs text-ink-secondary">
                  Threads appear here when @admin is mentioned or escrow is active.
                </p>
              </div>
            ) : (
              threads.map((item) => {
                const isSelected = selectedId === item._id;
                return (
                  <button
                    key={item._id}
                    type="button"
                    onClick={() => {
                      setSelectedId(item._id);
                      setActionMsg(null);
                    }}
                    className={`w-full text-left p-3 flex items-start gap-2.5 transition-colors ${
                      isSelected ? "bg-brand-tint/70" : "hover:bg-canvas/60"
                    }`}
                  >
                    {item.listingImage ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={item.listingImage}
                        alt={item.listingTitle}
                        className="w-10 h-10 rounded-lg object-cover bg-canvas shrink-0"
                      />
                    ) : (
                      <div className="w-10 h-10 rounded-lg bg-canvas flex items-center justify-center shrink-0">
                        <Handshake className="w-4 h-4 text-ink-muted" />
                      </div>
                    )}

                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-bold text-ink truncate">
                          {item.listingTitle}
                        </span>
                        {item.unreadByAdmin > 0 ? (
                          <span className="px-1.5 py-0.5 rounded-full bg-brand text-white text-[10px] font-bold shrink-0 tabular-nums">
                            {item.unreadByAdmin}
                          </span>
                        ) : null}
                      </div>

                      <div className="text-[11px] text-ink-secondary truncate mt-0.5">
                        {item.buyer?.name || "Buyer"} &middot;{" "}
                        {item.seller?.name || "Seller"}
                      </div>

                      <div className="flex items-center justify-between gap-2 mt-1">
                        <span className="text-[11px] text-ink-muted truncate">
                          {item.lastMessageText || "No messages"}
                        </span>
                        {item.activeOrder ? (
                          <span className="px-2 py-0.5 rounded-full bg-canvas text-[10px] font-semibold text-ink shrink-0">
                            {formatOrderStatus(item.activeOrder.status)}
                          </span>
                        ) : null}
                      </div>
                    </div>
                  </button>
                );
              })
            )}
          </div>

          {(threadsQ.data?.meta?.totalPage ?? 1) > 1 ? (
            <div className="px-3 py-2 border-t border-ink/5 flex items-center justify-between text-xs text-ink-secondary">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="px-3 py-1 rounded-full bg-canvas disabled:opacity-40"
              >
                Prev
              </button>
              <span className="tabular-nums">
                {page} / {threadsQ.data?.meta?.totalPage ?? 1}
              </span>
              <button
                type="button"
                disabled={page >= (threadsQ.data?.meta?.totalPage ?? 1)}
                onClick={() => setPage((p) => p + 1)}
                className="px-3 py-1 rounded-full bg-canvas disabled:opacity-40"
              >
                Next
              </button>
            </div>
          ) : null}
        </div>

        {/* Right: Chat & Moderation Workspace */}
        <div className="lg:col-span-8 bg-surface rounded-2xl flex flex-col overflow-hidden">
          {!activeThread ? (
            <div className="flex-1 flex flex-col items-center justify-center text-ink-secondary gap-2 p-8">
              <Handshake className="w-8 h-8 text-ink-muted" strokeWidth={1.5} />
              <p className="text-sm font-semibold text-ink">
                Select a trade chat
              </p>
              <p className="text-xs text-ink-secondary">
                Choose a conversation from the left to inspect messages and manage escrow.
              </p>
            </div>
          ) : (
            <>
              {/* Compact Thread Header */}
              <div className="px-4 py-3 border-b border-ink/5 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2.5 min-w-0">
                  {activeThread.listingImage ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={activeThread.listingImage}
                      alt={activeThread.listingTitle}
                      className="w-9 h-9 rounded-lg object-cover bg-canvas shrink-0"
                    />
                  ) : null}
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <h3 className="text-sm font-bold text-ink truncate">
                        {activeThread.listingTitle}
                      </h3>
                      <span className="px-2 py-0.5 rounded-full bg-canvas text-[11px] font-bold text-ink tabular-nums shrink-0">
                        {activeThread.listingPriceCoins} COIN
                      </span>
                    </div>
                    <p className="text-[11px] text-ink-secondary truncate">
                      Seller: {activeThread.seller?.name || "Seller"} &middot; Buyer:{" "}
                      {activeThread.buyer?.name || "Buyer"}
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-canvas text-ink-secondary text-[11px] font-semibold">
                    <ShieldAlert className="w-3 h-3 text-brand" />
                    Immutable
                  </span>
                  <button
                    type="button"
                    disabled={banMutation.isPending}
                    onClick={() =>
                      handleBan(
                        activeThread.buyerAuthId,
                        "Buyer",
                        activeThread.buyer?.name
                      )
                    }
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-brand-tint text-brand text-[11px] font-bold hover:opacity-85 disabled:opacity-40"
                  >
                    <Ban className="w-3 h-3" />
                    Ban Buyer
                  </button>
                  <button
                    type="button"
                    disabled={banMutation.isPending}
                    onClick={() =>
                      handleBan(
                        activeThread.sellerAuthId,
                        "Seller",
                        activeThread.seller?.name
                      )
                    }
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-brand-tint text-brand text-[11px] font-bold hover:opacity-85 disabled:opacity-40"
                  >
                    <Ban className="w-3 h-3" />
                    Ban Seller
                  </button>
                </div>
              </div>

              {actionMsg ? (
                <div className="px-4 py-2 bg-brand-tint text-brand text-xs font-semibold flex items-center justify-between">
                  <span>{actionMsg}</span>
                  <button
                    type="button"
                    onClick={() => setActionMsg(null)}
                    aria-label="Dismiss notice"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              ) : null}

              {/* Collapsible Compact Escrow Controls */}
              <EscrowResolutionBar
                key={activeOrder?._id ?? activeThread._id}
                order={activeOrder}
                resolving={resolveMutation.isPending}
                onResolve={(payload) => resolveMutation.mutate(payload)}
              />

              {/* Message Feed */}
              <div className="flex-1 overflow-y-auto px-4 py-3 space-y-2 bg-canvas/35">
                {messages.map((m) => {
                  if (m.senderRole === "SYSTEM") {
                    return (
                      <div key={m._id} className="flex justify-center">
                        <div className="px-3 py-1 rounded-full bg-canvas text-[11px] text-ink-secondary max-w-md text-center">
                          {m.body}
                        </div>
                      </div>
                    );
                  }
                  const isAdmin = m.senderRole === "ADMIN";
                  return (
                    <div
                      key={m._id}
                      className={`flex flex-col ${
                        isAdmin ? "items-end" : "items-start"
                      }`}
                    >
                      <div
                        className={`max-w-[78%] rounded-2xl px-3.5 py-2 text-xs ${
                          isAdmin
                            ? "bg-brand-tint text-ink rounded-br-sm"
                            : "bg-surface text-ink rounded-bl-sm shadow-sm"
                        }`}
                      >
                        <div className="flex items-center gap-2 text-[10px] text-ink-secondary mb-0.5">
                          <span className="font-bold text-ink">
                            {m.senderName}
                          </span>
                          <span className="px-1.5 py-0.2 rounded bg-canvas font-semibold">
                            {m.senderRole}
                          </span>
                          <span className="tabular-nums">
                            {formatLocalDateTime(m.createdAt)}
                          </span>
                        </div>
                        {m.body ? (
                          <p className="whitespace-pre-wrap leading-relaxed">
                            {m.body}
                          </p>
                        ) : null}
                        {m.photos?.length ? (
                          <div className="flex flex-wrap gap-1.5 mt-1.5">
                            {m.photos.map((url) => (
                              <a
                                key={url}
                                href={url}
                                target="_blank"
                                rel="noreferrer"
                              >
                                {/* eslint-disable-next-line @next/next/no-img-element */}
                                <img
                                  src={url}
                                  alt="Attachment"
                                  className="w-20 h-16 object-cover rounded-lg"
                                />
                              </a>
                            ))}
                          </div>
                        ) : null}
                      </div>
                    </div>
                  );
                })}
                <div ref={messagesEndRef} />
              </div>

              {/* Compact Reply Bar */}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!replyText.trim()) return;
                  sendMutation.mutate(replyText.trim());
                }}
                className="px-4 py-3 border-t border-ink/5 flex items-center gap-2 bg-surface"
              >
                <input
                  value={replyText}
                  onChange={(e) => setReplyText(e.target.value)}
                  placeholder="Reply to Buyer and Seller as Admin..."
                  className="flex-1 bg-canvas rounded-full px-4 py-2 text-xs text-ink outline-none"
                />
                <button
                  type="submit"
                  disabled={sendMutation.isPending || !replyText.trim()}
                  className="px-4 py-2 rounded-full bg-brand hover:bg-brand-hover text-white text-xs font-bold inline-flex items-center gap-1.5 disabled:opacity-40"
                >
                  <Send className="w-3.5 h-3.5" />
                  Send
                </button>
              </form>
            </>
          )}
        </div>
      </div>
    </DashboardShell>
  );
}
