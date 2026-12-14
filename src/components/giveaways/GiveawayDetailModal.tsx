"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  Download,
  MessageCircle,
  RefreshCw,
  Send,
  ShieldAlert,
  Trophy,
  X,
} from "lucide-react";
import { adminChatService, adminGiveawayService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";
import { formatLocalDateTime } from "@/utils/dateTime";

interface Props {
  giveawayId: string;
  onClose: () => void;
}

export function GiveawayDetailModal({ giveawayId, onClose }: Props) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const role = useAdminAuthStore((s) => s.role);
  const [chatDrafts, setChatDrafts] = useState<Record<string, string>>({});
  const [cancelReason, setCancelReason] = useState("");
  const [showCancelBox, setShowCancelBox] = useState(false);
  const [banner, setBanner] = useState<string | null>(null);

  const detailQ = useQuery({
    queryKey: ["admin-giveaway-detail", giveawayId],
    queryFn: () => adminGiveawayService.getDetail(giveawayId),
  });
  const entriesQ = useQuery({
    queryKey: ["admin-giveaway-entries", giveawayId],
    queryFn: () => adminGiveawayService.getEntries(giveawayId, 1, 20),
  });
  const fraudQ = useQuery({
    queryKey: ["admin-giveaway-fraud", giveawayId],
    queryFn: () => adminGiveawayService.getFraudFlags(giveawayId),
  });

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["admin-giveaway-detail", giveawayId] });
    queryClient.invalidateQueries({ queryKey: ["admin-giveaways"] });
  };

  const drawMut = useMutation({
    mutationFn: () => adminGiveawayService.draw(giveawayId),
    onSuccess: () => {
      setBanner("Winner draw completed.");
      refresh();
    },
    onError: (err: unknown) => {
      const msg =
        (err as { response?: { data?: { message?: string } } })?.response?.data
          ?.message || "Draw failed";
      setBanner(msg);
    },
  });

  const endMut = useMutation({
    mutationFn: () => adminGiveawayService.end(giveawayId),
    onSuccess: () => {
      setBanner("Giveaway ended. Ready for winner draw.");
      refresh();
    },
  });

  const publishMut = useMutation({
    mutationFn: () => adminGiveawayService.publish(giveawayId),
    onSuccess: () => {
      setBanner("Giveaway published.");
      refresh();
    },
  });

  const cancelMut = useMutation({
    mutationFn: () => adminGiveawayService.cancel(giveawayId, cancelReason.trim()),
    onSuccess: () => {
      setShowCancelBox(false);
      setBanner("Giveaway cancelled and entries refunded.");
      refresh();
    },
  });

  const handleExportCsv = async () => {
    const csv = await adminGiveawayService.exportCsv(giveawayId);
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `giveaway-${giveawayId}-entries.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const detail = detailQ.data?.data;
  const g = detail?.giveaway;
  const winners = detail?.winners ?? [];
  const entries = entriesQ.data?.data ?? [];
  const fraud = fraudQ.data?.data;

  return (
    <div className="fixed inset-0 z-50 bg-ink/40 flex items-center justify-center p-4">
      <div className="bg-canvas rounded-2xl w-full max-w-4xl max-h-[92vh] overflow-y-auto p-6 space-y-6">
        <div className="flex items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-xl font-bold text-ink">
                {g?.title ?? "Loading..."}
              </h2>
              {g ? (
                <span className="px-2.5 py-0.5 rounded-full bg-surface text-xs font-semibold text-ink-secondary uppercase">
                  {g.status}
                </span>
              ) : null}
            </div>
            {g ? (
              <p className="text-xs text-ink-secondary mt-1">
                Prize: {g.prizeSummary}
                {g.efootballId ? ` | ID: ${g.efootballId}` : ""}
              </p>
            ) : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-2 rounded-full bg-surface text-ink-secondary hover:text-ink"
          >
            <X className="w-4 h-4" strokeWidth={1.75} />
          </button>
        </div>

        {banner ? (
          <div className="px-4 py-2.5 rounded-xl bg-surface text-xs font-semibold text-ink">
            {banner}
          </div>
        ) : null}

        {g ? (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="p-4 rounded-xl bg-surface">
              <div className="text-xs text-ink-secondary">Total Entries</div>
              <div className="text-lg font-bold text-ink tabular-nums mt-0.5">
                {g.totalEntries}
              </div>
            </div>
            <div className="p-4 rounded-xl bg-surface">
              <div className="text-xs text-ink-secondary">Participants</div>
              <div className="text-lg font-bold text-ink tabular-nums mt-0.5">
                {g.uniqueParticipants}
              </div>
            </div>
            <div className="p-4 rounded-xl bg-surface">
              <div className="text-xs text-ink-secondary">Spent</div>
              <div className="text-lg font-bold text-ink tabular-nums mt-0.5">
                {g.totalSparksSpent}S · {g.totalCoinsSpent ?? 0}C
              </div>
            </div>
            <div className="p-4 rounded-xl bg-surface">
              <div className="text-xs text-ink-secondary">Entry Rule</div>
              <div className="text-sm font-bold text-ink tabular-nums mt-1">
                {g.currencyMode === "coin_only"
                  ? `${g.entryPriceCoins ?? 0} COIN`
                  : g.entryPriceSparks === 0
                  ? "Free"
                  : `${g.entryPriceSparks}S / ${g.entryPriceCoins ?? g.entryPriceSparks / 10}C`}{" "}
                |{" "}
                {g.maxEntriesPerUser === 1
                  ? "Single entry"
                  : g.maxEntriesPerUser
                  ? `Max ${g.maxEntriesPerUser}`
                  : "Unlimited"}
              </div>
            </div>
          </div>
        ) : null}

        {g ? (
          <div className="flex flex-wrap items-center gap-2">
            {g.status === "draft" ? (
              <button
                type="button"
                onClick={() => publishMut.mutate()}
                className="px-4 py-2 rounded-full bg-brand text-xs font-semibold text-white"
              >
                Publish Giveaway
              </button>
            ) : null}
            {g.status === "active" || g.status === "scheduled" ? (
              <button
                type="button"
                onClick={() => endMut.mutate()}
                className="px-4 py-2 rounded-full bg-surface text-xs font-semibold text-ink hover:bg-surface/80"
              >
                End Entry Window
              </button>
            ) : null}
            {g.status === "ended" ? (
              <button
                type="button"
                disabled={drawMut.isPending}
                onClick={() => {
                  if (window.confirm("Run CSPRNG winner draw now?")) {
                    drawMut.mutate();
                  }
                }}
                className="px-4 py-2 rounded-full bg-brand text-xs font-semibold text-white flex items-center gap-1.5"
              >
                <Trophy className="w-3.5 h-3.5" strokeWidth={1.75} />
                {drawMut.isPending ? "Drawing..." : "Draw Winner"}
              </button>
            ) : null}
            {!["drawn", "prize_delivered", "cancelled"].includes(g.status) ? (
              <button
                type="button"
                onClick={() => setShowCancelBox((v) => !v)}
                className="px-4 py-2 rounded-full bg-surface text-xs font-semibold text-brand"
              >
                Cancel &amp; Refund
              </button>
            ) : null}
            <button
              type="button"
              onClick={handleExportCsv}
              className="px-4 py-2 rounded-full bg-surface text-xs font-semibold text-ink flex items-center gap-1.5 ml-auto"
            >
              <Download className="w-3.5 h-3.5" strokeWidth={1.75} />
              Export CSV
            </button>
          </div>
        ) : null}

        {showCancelBox ? (
          <div className="p-4 rounded-xl bg-surface flex flex-col sm:flex-row gap-2">
            <input
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
              placeholder="Cancellation reason (all COIN & Sparks will be refunded)"
              className="flex-1 px-3.5 py-2 rounded-xl bg-canvas text-xs text-ink outline-none"
            />
            <button
              type="button"
              disabled={cancelReason.trim().length < 3 || cancelMut.isPending}
              onClick={() => cancelMut.mutate()}
              className="px-4 py-2 rounded-full bg-brand text-xs font-semibold text-white disabled:opacity-50"
            >
              Confirm Refund &amp; Cancel
            </button>
          </div>
        ) : null}

        {winners.length > 0 ? (
          <div className="space-y-3">
            <h3 className="text-sm font-bold text-ink">Winners</h3>
            {winners.map((w) => (
              <div key={w._id} className="p-4 rounded-xl bg-surface space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="text-sm font-bold text-ink">
                      #{w.rank} {w.winnerName} 🏆
                    </div>
                    <div className="text-xs text-ink-secondary mt-0.5 tabular-nums">
                      Ticket #{w.winningTicket} | {w.winnerEmail} | Status: {w.status}
                    </div>
                    <div className="text-xs text-ink-secondary mt-0.5">
                      Receiving ID: {w.submittedEfootballId || "Pending claim"} | Email:{" "}
                      {w.emailStatus} | Chat: {w.chatMessageSentAt ? "sent" : "pending"}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={async () => {
                        let targetChatId = w.chatId || "";
                        if (!targetChatId && w.winnerUserId) {
                          const res = await adminChatService.startOrGetChat(
                            w.winnerUserId
                          );
                          targetChatId = res.data?._id || "";
                        }
                        onClose();
                        router.push(
                          targetChatId
                            ? `/chats?chatId=${encodeURIComponent(targetChatId)}`
                            : "/chats"
                        );
                      }}
                      className="px-3 py-1.5 rounded-full bg-canvas text-xs font-semibold text-ink flex items-center gap-1"
                    >
                      <MessageCircle className="w-3 h-3" strokeWidth={1.75} />
                      Open Chat
                    </button>
                    <button
                      type="button"
                      onClick={async () => {
                        await adminGiveawayService.retryNotify(giveawayId, w._id);
                        setBanner("Winner notifications retried.");
                        refresh();
                      }}
                      className="px-3 py-1.5 rounded-full bg-canvas text-xs font-semibold text-ink flex items-center gap-1"
                    >
                      <RefreshCw className="w-3 h-3" strokeWidth={1.75} />
                      Retry Notify
                    </button>
                    {w.status === "pending_claim" || w.status === "claimed" ? (
                      <button
                        type="button"
                        onClick={async () => {
                          await adminGiveawayService.deliverPrize(giveawayId, w._id);
                          setBanner("Prize marked delivered.");
                          refresh();
                        }}
                        className="px-3 py-1.5 rounded-full bg-brand text-xs font-semibold text-white flex items-center gap-1"
                      >
                        <CheckCircle2 className="w-3 h-3" strokeWidth={1.75} />
                        Mark Delivered
                      </button>
                    ) : null}
                    {role === "SUPER_ADMIN" &&
                    ["pending_claim", "claimed", "forfeited"].includes(w.status) ? (
                      <button
                        type="button"
                        onClick={async () => {
                          const reason = window.prompt("Reason to revoke & redraw:");
                          if (!reason || reason.trim().length < 3) return;
                          await adminGiveawayService.revokeRedraw(
                            giveawayId,
                            w._id,
                            reason.trim(),
                            true
                          );
                          setBanner("Winner revoked and replacement drawn.");
                          refresh();
                        }}
                        className="px-3 py-1.5 rounded-full bg-canvas text-xs font-semibold text-brand"
                      >
                        Revoke &amp; Redraw
                      </button>
                    ) : null}
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <input
                    value={chatDrafts[w._id] ?? ""}
                    onChange={(e) =>
                      setChatDrafts((prev) => ({ ...prev, [w._id]: e.target.value }))
                    }
                    placeholder="Send 1-to-1 chat message to winner..."
                    className="flex-1 px-3.5 py-2 rounded-xl bg-canvas text-xs text-ink outline-none"
                  />
                  <button
                    type="button"
                    onClick={async () => {
                      const text = (chatDrafts[w._id] ?? "").trim();
                      if (!text) return;
                      await adminGiveawayService.sendWinnerChat(giveawayId, w._id, text);
                      setChatDrafts((prev) => ({ ...prev, [w._id]: "" }));
                      setBanner("Direct message sent to winner.");
                      refresh();
                    }}
                    className="px-3.5 py-2 rounded-full bg-canvas text-xs font-semibold text-ink flex items-center gap-1"
                  >
                    <Send className="w-3 h-3" strokeWidth={1.75} />
                    Send
                  </button>
                </div>
              </div>
            ))}
          </div>
        ) : null}

        {fraud && (fraud.sharedIps.length > 0 || fraud.sharedDevices.length > 0) ? (
          <div className="p-4 rounded-xl bg-surface space-y-2">
            <div className="flex items-center gap-2 text-xs font-bold text-brand">
              <ShieldAlert className="w-4 h-4" strokeWidth={1.75} />
              Shared IP / Device Flags
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs text-ink-secondary tabular-nums">
              <div>
                <div className="font-semibold text-ink mb-1">Shared IPs</div>
                {fraud.sharedIps.slice(0, 5).map((r) => (
                  <div key={r._id}>
                    {r._id} ({r.userCount} users, {r.totalEntries} entries)
                  </div>
                ))}
              </div>
              <div>
                <div className="font-semibold text-ink mb-1">Shared Devices</div>
                {fraud.sharedDevices.slice(0, 5).map((r) => (
                  <div key={r._id}>
                    {r._id} ({r.userCount} users, {r.totalEntries} entries)
                  </div>
                ))}
              </div>
            </div>
          </div>
        ) : null}

        <div className="space-y-2">
          <h3 className="text-sm font-bold text-ink">Recent Entries</h3>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="text-ink-secondary">
                  <th className="py-2 pr-3 font-semibold">User</th>
                  <th className="py-2 pr-3 font-semibold">Entries</th>
                  <th className="py-2 pr-3 font-semibold">Tickets</th>
                  <th className="py-2 pr-3 font-semibold">Sparks</th>
                  <th className="py-2 pr-3 font-semibold">Time</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-surface">
                {entries.map((e) => (
                  <tr key={e._id} className="text-ink">
                    <td className="py-2.5 pr-3">
                      <div className="font-semibold">{e.userName}</div>
                      <div className="text-ink-secondary">{e.userEmail}</div>
                    </td>
                    <td className="py-2.5 pr-3 tabular-nums">{e.entryCount}</td>
                    <td className="py-2.5 pr-3 tabular-nums">
                      #{e.ticketStart}..{e.ticketEnd}
                    </td>
                    <td className="py-2.5 pr-3 tabular-nums">{e.totalCostSparks}</td>
                    <td className="py-2.5 pr-3 text-ink-secondary">
                      {formatLocalDateTime(e.createdAt)}
                    </td>
                  </tr>
                ))}
                {entries.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-6 text-center text-ink-secondary">
                      No entries yet.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
