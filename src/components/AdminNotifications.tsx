"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { io } from "socket.io-client";
import {
  AlertTriangle,
  Bell,
  CheckCheck,
  Coins,
  Trash2,
  X,
} from "lucide-react";
import { adminNotificationService, BACKEND_ROOT_URL } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";
import type { AdminNotificationRecord } from "@/types";
import { formatLocalDateTime } from "@/utils/dateTime";

function resolveNotificationTarget(item: AdminNotificationRecord): string | null {
  const kind = item.data?.type;
  if (kind === "coin_topup" || kind === "coin_topup_duplicate_trx") {
    return "/coins";
  }
  if (kind === "marketplace_dispute" || kind === "marketplace_escalation") {
    return "/marketplace";
  }
  if (kind === "post_report_threshold") {
    return "/posts";
  }
  if (kind === "referral_fraud" || kind === "giveaway_claim") {
    return "/giveaways";
  }
  if (kind === "feedback") {
    return "/feedback";
  }
  if (item.link && item.link.startsWith("/")) {
    return item.link;
  }
  return null;
}

export function AdminNotifications() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const accessToken = useAdminAuthStore((s) => s.accessToken);
  const panelRef = useRef<HTMLDivElement | null>(null);

  const [open, setOpen] = useState(false);
  const [liveToast, setLiveToast] = useState<AdminNotificationRecord | null>(null);

  const unreadQuery = useQuery({
    queryKey: ["admin-notifications-unread"],
    queryFn: async () => (await adminNotificationService.unreadCount()).data,
    enabled: Boolean(accessToken),
    refetchInterval: 20_000,
    staleTime: 5_000,
  });

  const listQuery = useQuery({
    queryKey: ["admin-notifications"],
    queryFn: () => adminNotificationService.list(1, 20),
    enabled: Boolean(accessToken) && open,
    staleTime: 5_000,
  });

  const markReadMutation = useMutation({
    mutationFn: (id: string) => adminNotificationService.markAsRead(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["admin-notifications"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-notifications-unread"] });
    },
  });

  const markAllMutation = useMutation({
    mutationFn: () => adminNotificationService.markAllAsRead(),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["admin-notifications"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-notifications-unread"] });
    },
  });

  const clearAllMutation = useMutation({
    mutationFn: () => adminNotificationService.clearAll(),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["admin-notifications"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-notifications-unread"] });
    },
  });

  useEffect(() => {
    if (!accessToken) return;

    const socket = io(BACKEND_ROOT_URL, {
      auth: { token: accessToken },
      transports: ["websocket", "polling"],
      reconnection: true,
    });

    const handleNotification = (payload: AdminNotificationRecord) => {
      setLiveToast(payload);
      void queryClient.invalidateQueries({ queryKey: ["admin-notifications-unread"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-notifications"] });

      const kind = payload?.data?.type;
      if (kind === "coin_topup" || kind === "coin_topup_duplicate_trx") {
        void queryClient.invalidateQueries({ queryKey: ["admin-coin-topups"] });
        void queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
      }
      if (kind === "marketplace_dispute" || kind === "marketplace_escalation") {
        void queryClient.invalidateQueries({ queryKey: ["admin-marketplace-threads"] });
        void queryClient.invalidateQueries({ queryKey: ["admin-marketplace-disputes"] });
      }
      if (kind === "post_report_threshold") {
        void queryClient.invalidateQueries({ queryKey: ["admin-posts"] });
      }
      if (kind === "referral_fraud" || kind === "giveaway_claim") {
        void queryClient.invalidateQueries({ queryKey: ["admin-referrals"] });
        void queryClient.invalidateQueries({ queryKey: ["admin-giveaways"] });
      }
      if (kind === "feedback") {
        void queryClient.invalidateQueries({ queryKey: ["admin-feedbacks"] });
      }
    };

    socket.on("notification", handleNotification);
    return () => {
      socket.off("notification", handleNotification);
      socket.disconnect();
    };
  }, [accessToken, queryClient]);

  useEffect(() => {
    if (!liveToast) return;
    const timer = setTimeout(() => setLiveToast(null), 8_000);
    return () => clearTimeout(timer);
  }, [liveToast]);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (panelRef.current && !panelRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const handleEscape = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", handleClickOutside);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
      document.removeEventListener("keydown", handleEscape);
    };
  }, []);

  const unreadCount = unreadQuery.data?.unreadCount ?? 0;
  const items = listQuery.data?.data ?? [];

  const handleOpenItem = (item: AdminNotificationRecord) => {
    const nid = item._id || item.id;
    if (nid && !item.isRead) {
      markReadMutation.mutate(nid);
    }
    const target = resolveNotificationTarget(item);
    setOpen(false);
    setLiveToast(null);
    if (target) {
      router.push(target);
    }
  };

  return (
    <>
      <div className="relative" ref={panelRef}>
        <button
          type="button"
          onClick={() => setOpen((prev) => !prev)}
          aria-expanded={open}
          aria-label="Admin notifications"
          className="relative p-2.5 rounded-full bg-surface hover:bg-surface/80 text-ink transition-colors"
        >
          <Bell className="w-4 h-4" strokeWidth={1.75} />
          {unreadCount > 0 ? (
            <span className="absolute -top-1 -right-1 min-w-[18px] h-[18px] px-1 rounded-full bg-brand text-white text-[10px] font-bold flex items-center justify-center tabular-nums">
              {unreadCount > 99 ? "99+" : unreadCount}
            </span>
          ) : null}
        </button>

        {open ? (
          <div className="absolute right-0 mt-2 w-80 sm:w-96 rounded-3xl bg-canvas shadow-xl ring-1 ring-ink/10 p-3 z-50">
            <div className="flex items-center justify-between px-2 pb-2.5 border-b border-surface">
              <div>
                <p className="text-sm font-bold text-ink">Notifications</p>
                <p className="text-[11px] text-ink-secondary">
                  {unreadCount} unread
                </p>
              </div>
              <div className="flex items-center gap-1.5">
                {unreadCount > 0 ? (
                  <button
                    type="button"
                    onClick={() => markAllMutation.mutate()}
                    disabled={markAllMutation.isPending}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-surface hover:bg-surface/80 text-[11px] font-semibold text-ink transition-colors"
                  >
                    <CheckCheck className="w-3.5 h-3.5" />
                    Read all
                  </button>
                ) : null}
                {items.length > 0 ? (
                  <button
                    type="button"
                    onClick={() => clearAllMutation.mutate()}
                    disabled={clearAllMutation.isPending}
                    className="p-1.5 rounded-full hover:bg-brand-tint text-ink-secondary hover:text-brand transition-colors"
                    aria-label="Clear all notifications"
                    title="Clear all"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                ) : null}
              </div>
            </div>

            <div className="max-h-96 overflow-y-auto mt-2 space-y-1.5">
              {listQuery.isLoading ? (
                <p className="text-xs text-ink-secondary text-center py-8">
                  Loading notifications...
                </p>
              ) : items.length === 0 ? (
                <p className="text-xs text-ink-secondary text-center py-8">
                  No admin notifications yet.
                </p>
              ) : (
                items.map((item, idx) => {
                  const nid = item._id || item.id || String(idx);
                  const isDup = item.data?.type === "coin_topup_duplicate_trx";
                  const isTopUp = item.data?.type === "coin_topup";
                  return (
                    <button
                      key={nid}
                      type="button"
                      onClick={() => handleOpenItem(item)}
                      className={`w-full text-left flex items-start gap-2.5 p-2.5 rounded-2xl transition-colors ${
                        item.isRead
                          ? "hover:bg-surface/70"
                          : "bg-surface hover:bg-surface/90"
                      }`}
                    >
                      <div
                        className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 mt-0.5 ${
                          isDup
                            ? "bg-amber-100 text-amber-800"
                            : isTopUp
                              ? "bg-brand-tint text-brand"
                              : "bg-canvas text-ink-secondary"
                        }`}
                      >
                        {isDup ? (
                          <AlertTriangle className="w-4 h-4" />
                        ) : (
                          <Coins className="w-4 h-4" />
                        )}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between gap-2">
                          <p className="text-xs font-bold text-ink truncate">
                            {item.title}
                          </p>
                          {!item.isRead ? (
                            <span className="w-2 h-2 rounded-full bg-brand shrink-0" />
                          ) : null}
                        </div>
                        <p className="text-xs text-ink-secondary mt-0.5 line-clamp-2">
                          {item.message}
                        </p>
                        <p className="text-[10px] text-ink-secondary/80 mt-1">
                          {formatLocalDateTime(item.createdAt)}
                        </p>
                      </div>
                    </button>
                  );
                })
              )}
            </div>
          </div>
        ) : null}
      </div>

      {liveToast ? (
        <div className="fixed bottom-5 right-5 z-50 max-w-sm w-[calc(100vw-2.5rem)] rounded-3xl bg-canvas shadow-2xl ring-1 ring-ink/10 p-4 flex items-start gap-3">
          <div
            className={`w-9 h-9 rounded-full flex items-center justify-center shrink-0 ${
              liveToast.data?.type === "coin_topup_duplicate_trx"
                ? "bg-amber-100 text-amber-800"
                : "bg-brand-tint text-brand"
            }`}
          >
            {liveToast.data?.type === "coin_topup_duplicate_trx" ? (
              <AlertTriangle className="w-4 h-4" />
            ) : (
              <Coins className="w-4 h-4" />
            )}
          </div>
          <div className="min-w-0 flex-1">
            <p className="text-xs font-bold text-ink">{liveToast.title}</p>
            <p className="text-xs text-ink-secondary mt-0.5 line-clamp-2">
              {liveToast.message}
            </p>
            {resolveNotificationTarget(liveToast) ? (
              <button
                type="button"
                onClick={() => handleOpenItem(liveToast)}
                className="mt-2 inline-flex items-center text-[11px] font-bold text-brand hover:underline"
              >
                Open Coins &amp; Top-Ups &rarr;
              </button>
            ) : null}
          </div>
          <button
            type="button"
            onClick={() => setLiveToast(null)}
            className="p-1 rounded-full text-ink-secondary hover:bg-surface"
            aria-label="Dismiss alert"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      ) : null}
    </>
  );
}
