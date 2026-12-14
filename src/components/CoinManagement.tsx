"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeftRight,
  ArrowUpRight,
  Ban,
  CheckCircle2,
  Coins,
  PlusCircle,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldCheck,
  ShieldOff,
  SlidersHorizontal,
  X,
  XCircle,
} from "lucide-react";
import { BkashConfigBar } from "@/components/BkashConfigBar";
import { UserSearchPicker } from "@/components/UserSearchPicker";
import { adminCoinService } from "@/services/admin_api";
import type {
  AdminUserRecord,
  CoinBanRecord,
  ReconciliationReport,
  TopUpRequestRecord,
  TopUpStatus,
  WithdrawRequestRecord,
  WithdrawStatus,
} from "@/types";
import { formatLocalDateTime } from "@/utils/dateTime";

type ActiveTab = "topups" | "withdraws" | "bans";

function generateIdempotencyKey() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `adm-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function getApiErrorMessage(error: unknown, fallback: string): string {
  const err = error as { response?: { data?: { message?: string } }; message?: string };
  return err?.response?.data?.message || err?.message || fallback;
}

const STATUS_STYLE: Record<TopUpStatus, string> = {
  PENDING: "bg-amber-50 text-amber-800 border border-amber-200",
  APPROVED: "bg-emerald-50 text-emerald-800 border border-emerald-200",
  REJECTED: "bg-brand-tint text-brand border border-brand/20",
  EXPIRED: "bg-surface text-ink-secondary border border-ink/10",
};

const WITHDRAW_STATUS_STYLE: Record<WithdrawStatus, string> = {
  PENDING: "bg-amber-50 text-amber-800 border border-amber-200",
  APPROVED: "bg-emerald-50 text-emerald-800 border border-emerald-200",
  REJECTED: "bg-brand-tint text-brand border border-brand/20",
  CANCELLED: "bg-surface text-ink-secondary border border-ink/10",
};

export function CoinManagement() {
  const queryClient = useQueryClient();
  const [activeTab, setActiveTab] = useState<ActiveTab>("topups");
  const [statusFilter, setStatusFilter] = useState<string>("PENDING");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [banPage, setBanPage] = useState(1);
  const [activeBansOnly, setActiveBansOnly] = useState(true);
  const [reconcileReport, setReconcileReport] = useState<ReconciliationReport | null>(null);
  const [toastMsg, setToastMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  // Approve modal state
  const [approveTarget, setApproveTarget] = useState<TopUpRequestRecord | null>(null);
  const [approveCoinsInput, setApproveCoinsInput] = useState("");
  const [approveNoteInput, setApproveNoteInput] = useState("");

  // Reject modal state
  const [rejectTarget, setRejectTarget] = useState<TopUpRequestRecord | null>(null);
  const [rejectNoteInput, setRejectNoteInput] = useState("");

  // Reopen / Reverse / Reassign modal state
  const [reverseTarget, setReverseTarget] = useState<TopUpRequestRecord | null>(null);
  const [reverseNote, setReverseNote] = useState("");
  const [freezeOnShortfall, setFreezeOnShortfall] = useState(true);

  const [reassignTarget, setReassignTarget] = useState<TopUpRequestRecord | null>(null);
  const [reassignUserId, setReassignUserId] = useState("");
  const [reassignSelectedUser, setReassignSelectedUser] =
    useState<AdminUserRecord | null>(null);
  const [reassignNote, setReassignNote] = useState("");

  // Time-Based Fraud Ban modal state
  const [banTarget, setBanTarget] = useState<{
    authId: string;
    userName?: string | null;
    deviceId?: string | null;
  } | null>(null);
  const [banDuration, setBanDuration] = useState<string>("24");
  const [banDeviceChecked, setBanDeviceChecked] = useState(true);
  const [autoRejectPending, setAutoRejectPending] = useState(true);
  const [banReason, setBanReason] = useState("");

  // Withdraw queue & modals state
  const [withdrawStatusFilter, setWithdrawStatusFilter] = useState<string>("PENDING");
  const [withdrawSearch, setWithdrawSearch] = useState("");
  const [withdrawPage, setWithdrawPage] = useState(1);
  const [approveWithdrawTarget, setApproveWithdrawTarget] =
    useState<WithdrawRequestRecord | null>(null);
  const [payoutTrxIdInput, setPayoutTrxIdInput] = useState("");
  const [approveWithdrawNote, setApproveWithdrawNote] = useState("");
  const [rejectWithdrawTarget, setRejectWithdrawTarget] =
    useState<WithdrawRequestRecord | null>(null);
  const [rejectWithdrawNote, setRejectWithdrawNote] = useState("");

  // Manual adjustment modal state
  const [adjustOpen, setAdjustOpen] = useState(false);
  const [adjustAuthId, setAdjustAuthId] = useState("");
  const [adjustSelectedUser, setAdjustSelectedUser] =
    useState<AdminUserRecord | null>(null);
  const [adjustAmount, setAdjustAmount] = useState("");
  const [adjustCurrency, setAdjustCurrency] = useState<"COIN" | "SPARKS">("COIN");
  const [adjustUnfreeze, setAdjustUnfreeze] = useState(false);
  const [adjustNote, setAdjustNote] = useState("");

  const notify = (kind: "ok" | "err", text: string) => {
    setToastMsg({ kind, text });
  };

  const topupsQuery = useQuery({
    queryKey: ["admin-coin-topups", statusFilter, search, page],
    queryFn: () =>
      adminCoinService.getTopUps({
        status: statusFilter,
        search: search.trim() || undefined,
        page,
        limit: 15,
      }),
    placeholderData: (prev) => prev,
  });

  const withdrawsQuery = useQuery({
    queryKey: ["admin-coin-withdraws", withdrawStatusFilter, withdrawSearch, withdrawPage],
    queryFn: () =>
      adminCoinService.getWithdraws({
        status: withdrawStatusFilter,
        search: withdrawSearch.trim() || undefined,
        page: withdrawPage,
        limit: 15,
      }),
    placeholderData: (prev) => prev,
  });

  const bansQuery = useQuery({
    queryKey: ["admin-coin-bans", activeBansOnly, banPage],
    queryFn: () =>
      adminCoinService.getBans({
        activeOnly: activeBansOnly,
        page: banPage,
        limit: 15,
      }),
    enabled: activeTab === "bans",
    placeholderData: (prev) => prev,
  });

  const invalidateCoinQueries = () => {
    queryClient.invalidateQueries({ queryKey: ["admin-coin-topups"] });
    queryClient.invalidateQueries({ queryKey: ["admin-coin-withdraws"] });
    queryClient.invalidateQueries({ queryKey: ["admin-coin-bans"] });
  };

  const approveMutation = useMutation({
    mutationFn: ({
      id,
      approvedCoins,
      adminNote,
    }: {
      id: string;
      approvedCoins: number;
      adminNote?: string;
    }) => adminCoinService.approveTopUp(id, { approvedCoins, adminNote: adminNote || null }),
    onSuccess: () => {
      setApproveTarget(null);
      notify("ok", "Top-up approved and wallet ledger credited atomically.");
      invalidateCoinQueries();
    },
    onError: (err) => notify("err", getApiErrorMessage(err, "Failed to approve request.")),
  });

  const rejectMutation = useMutation({
    mutationFn: ({ id, adminNote }: { id: string; adminNote?: string }) =>
      adminCoinService.rejectTopUp(id, { adminNote: adminNote || null }),
    onSuccess: () => {
      setRejectTarget(null);
      notify("ok", "Top-up request rejected.");
      invalidateCoinQueries();
    },
    onError: (err) => notify("err", getApiErrorMessage(err, "Failed to reject request.")),
  });

  const reopenMutation = useMutation({
    mutationFn: (id: string) =>
      adminCoinService.reopenTopUp(id, { adminNote: "Reopened by admin for re-review" }),
    onSuccess: () => {
      notify("ok", "Request reopened to PENDING.");
      invalidateCoinQueries();
    },
    onError: (err) => notify("err", getApiErrorMessage(err, "Failed to reopen request.")),
  });

  const reverseMutation = useMutation({
    mutationFn: ({
      id,
      adminNote,
      freezeWalletOnShortfall,
    }: {
      id: string;
      adminNote: string;
      freezeWalletOnShortfall: boolean;
    }) => adminCoinService.reverseTopUp(id, { adminNote, freezeWalletOnShortfall }),
    onSuccess: () => {
      setReverseTarget(null);
      notify("ok", "Approved top-up reversed via immutable REVERSAL ledger entry.");
      invalidateCoinQueries();
    },
    onError: (err) => notify("err", getApiErrorMessage(err, "Failed to reverse top-up.")),
  });

  const reassignMutation = useMutation({
    mutationFn: ({
      id,
      targetUserId,
      adminNote,
    }: {
      id: string;
      targetUserId: string;
      adminNote: string;
    }) => adminCoinService.reassignTopUp(id, { targetUserId, adminNote }),
    onSuccess: () => {
      setReassignTarget(null);
      setReassignUserId("");
      setReassignSelectedUser(null);
      notify("ok", "Pending TrxID claim reassigned.");
      invalidateCoinQueries();
    },
    onError: (err) => notify("err", getApiErrorMessage(err, "Failed to reassign claim.")),
  });

  const banMutation = useMutation({
    mutationFn: (payload: {
      targetAuthId: string;
      deviceId?: string | null;
      banDevice: boolean;
      durationHours: number | null;
      reason: string;
      autoRejectPending: boolean;
    }) => adminCoinService.createBan(payload),
    onSuccess: () => {
      setBanTarget(null);
      notify("ok", "Fraud ban applied.");
      invalidateCoinQueries();
    },
    onError: (err) => notify("err", getApiErrorMessage(err, "Failed to apply fraud ban.")),
  });

  const revokeBanMutation = useMutation({
    mutationFn: (id: string) =>
      adminCoinService.revokeBan(id, { revokeNote: "Unbanned early by admin" }),
    onSuccess: () => {
      notify("ok", "Fraud ban revoked cleanly (audit record preserved).");
      invalidateCoinQueries();
    },
    onError: (err) => notify("err", getApiErrorMessage(err, "Failed to revoke ban.")),
  });

  const adjustMutation = useMutation({
    mutationFn: (payload: {
      targetAuthId: string;
      amount: number;
      currency: "COIN" | "SPARKS";
      unfreezeWallet?: boolean;
      note: string;
      idempotencyKey: string;
    }) => adminCoinService.adjustBalance(payload),
    onSuccess: () => {
      setAdjustOpen(false);
      setAdjustAuthId("");
      setAdjustSelectedUser(null);
      setAdjustAmount("");
      setAdjustCurrency("COIN");
      setAdjustUnfreeze(false);
      setAdjustNote("");
      notify("ok", "Wallet balance adjusted with immutable ledger entry.");
      invalidateCoinQueries();
    },
    onError: (err) => notify("err", getApiErrorMessage(err, "Failed to adjust wallet balance.")),
  });

  const approveWithdrawMutation = useMutation({
    mutationFn: ({
      id,
      payoutTrxId,
      adminNote,
    }: {
      id: string;
      payoutTrxId: string;
      adminNote?: string;
    }) =>
      adminCoinService.approveWithdraw(id, {
        payoutTrxId,
        adminNote: adminNote || null,
      }),
    onSuccess: () => {
      setApproveWithdrawTarget(null);
      setPayoutTrxIdInput("");
      setApproveWithdrawNote("");
      notify("ok", "Withdrawal approved and payout TrxID recorded.");
      invalidateCoinQueries();
    },
    onError: (err) => notify("err", getApiErrorMessage(err, "Failed to approve withdrawal.")),
  });

  const rejectWithdrawMutation = useMutation({
    mutationFn: ({ id, adminNote }: { id: string; adminNote: string }) =>
      adminCoinService.rejectWithdraw(id, { adminNote }),
    onSuccess: () => {
      setRejectWithdrawTarget(null);
      setRejectWithdrawNote("");
      notify("ok", "Withdrawal rejected and COIN refunded.");
      invalidateCoinQueries();
    },
    onError: (err) => notify("err", getApiErrorMessage(err, "Failed to reject withdrawal.")),
  });

  const reconcileMutation = useMutation({
    mutationFn: () => adminCoinService.reconcile(),
    onSuccess: (res) => {
      setReconcileReport(res.data || null);
      if ((res.data?.mismatchCount ?? 0) === 0) {
        notify("ok", `All ${res.data?.walletsChecked ?? 0} wallets match SUM(CoinLedger).`);
      } else {
        notify("err", `${res.data?.mismatchCount} wallet mismatch(es) detected!`);
      }
    },
    onError: (err) => notify("err", getApiErrorMessage(err, "Reconciliation failed.")),
  });

  const topups = topupsQuery.data?.data ?? [];
  const meta = topupsQuery.data?.meta;
  const coinName = meta?.coinName || "COIN";
  const sparksName = meta?.sparksName || "Sparks";
  const pendingTotal = meta?.pendingTotal ?? 0;

  const withdraws = withdrawsQuery.data?.data ?? [];
  const withdrawMeta = withdrawsQuery.data?.meta;
  const pendingWithdrawTotal = withdrawMeta?.pendingTotal ?? 0;

  const bans: CoinBanRecord[] = bansQuery.data?.data ?? [];
  const banMeta = bansQuery.data?.meta as { page?: number; totalPage?: number; total?: number } | undefined;

  const openApproveModal = (req: TopUpRequestRecord) => {
    setApproveTarget(req);
    setApproveCoinsInput(String(req.requestedCoins));
    setApproveNoteInput("");
  };

  const openRejectModal = (req: TopUpRequestRecord) => {
    setRejectTarget(req);
    setRejectNoteInput("");
  };

  const openBanModal = (req: {
    authId: string;
    userName?: string | null;
    deviceId?: string | null;
  }) => {
    setBanTarget(req);
    setBanDuration("24");
    setBanDeviceChecked(Boolean(req.deviceId));
    setAutoRejectPending(true);
    setBanReason("");
  };

  return (
    <div className="space-y-5">
      {/* Header action bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 bg-surface p-1.5 rounded-full">
          <button
            type="button"
            onClick={() => setActiveTab("topups")}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-full text-sm font-bold transition ${
              activeTab === "topups"
                ? "bg-canvas text-ink shadow-sm"
                : "text-ink-secondary hover:text-ink"
            }`}
          >
            <Coins className="w-4 h-4" />
            Top-Up Requests
            <span className="px-2 py-0.5 rounded-full text-xs bg-brand-tint text-brand tabular-nums">
              {pendingTotal}
            </span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("withdraws")}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-full text-sm font-bold transition ${
              activeTab === "withdraws"
                ? "bg-canvas text-ink shadow-sm"
                : "text-ink-secondary hover:text-ink"
            }`}
          >
            <ArrowUpRight className="w-4 h-4" />
            Withdrawals
            <span className="px-2 py-0.5 rounded-full text-xs bg-brand-tint text-brand tabular-nums">
              {pendingWithdrawTotal}
            </span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("bans")}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-full text-sm font-bold transition ${
              activeTab === "bans"
                ? "bg-canvas text-ink shadow-sm"
                : "text-ink-secondary hover:text-ink"
            }`}
          >
            <Ban className="w-4 h-4" />
            Fraud Bans
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setAdjustOpen(true)}
            className="inline-flex items-center gap-2 h-10 px-4 rounded-full bg-surface hover:bg-surface/80 text-xs font-bold text-ink transition"
          >
            <PlusCircle className="w-4 h-4" />
            Manual Adjust
          </button>
          <button
            type="button"
            onClick={() => reconcileMutation.mutate()}
            disabled={reconcileMutation.isPending}
            className="inline-flex items-center gap-2 h-10 px-4 rounded-full bg-surface hover:bg-surface/80 text-xs font-bold text-ink transition disabled:opacity-60"
          >
            <ShieldCheck className="w-4 h-4" />
            {reconcileMutation.isPending ? "Checking..." : "Reconcile Ledgers"}
          </button>
          <button
            type="button"
            onClick={() => invalidateCoinQueries()}
            className="inline-flex items-center justify-center w-10 h-10 rounded-full bg-surface hover:bg-surface/80 text-ink"
            aria-label="Refresh coins data"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Feedback Banner */}
      {toastMsg ? (
        <div
          className={`flex items-center justify-between gap-3 rounded-2xl px-4 py-3 text-sm font-semibold ${
            toastMsg.kind === "ok"
              ? "bg-emerald-50 text-emerald-900 border border-emerald-200"
              : "bg-brand-tint text-brand border border-brand/20"
          }`}
        >
          <span>{toastMsg.text}</span>
          <button type="button" onClick={() => setToastMsg(null)} className="p-1">
            <X className="w-4 h-4" />
          </button>
        </div>
      ) : null}

      {/* Receiving bKash Top-Up Number */}
      <BkashConfigBar onNotify={notify} />

      {/* Ledger Reconciliation Report */}
      {reconcileReport ? (
        <div className="rounded-3xl bg-surface p-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            {reconcileReport.mismatchCount === 0 ? (
              <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0" />
            ) : (
              <AlertTriangle className="w-5 h-5 text-brand shrink-0" />
            )}
            <div>
              <p className="text-sm font-bold text-ink">
                Ledger Reconciliation: {reconcileReport.walletsChecked} wallets checked,{" "}
                {reconcileReport.mismatchCount} mismatch(es)
              </p>
              <p className="text-xs text-ink-secondary">
                Checked at {formatLocalDateTime(reconcileReport.checkedAt)}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setReconcileReport(null)}
            className="text-xs font-semibold text-ink-secondary hover:text-ink"
          >
            Dismiss
          </button>
        </div>
      ) : null}

      {activeTab === "topups" ? (
        <div className="rounded-3xl bg-surface p-5 lg:p-6 space-y-4">
          {/* Search & Status Filters */}
          <div className="flex flex-col md:flex-row gap-3">
            <div className="flex-1 flex items-center gap-2.5 bg-canvas rounded-2xl px-4 h-11">
              <Search className="w-4 h-4 text-ink-muted shrink-0" />
              <input
                type="text"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="Search..."
                className="bg-transparent text-sm text-ink placeholder:text-ink-muted outline-none w-full"
              />
            </div>
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
              className="h-11 px-4 rounded-2xl bg-canvas text-sm font-semibold text-ink outline-none"
            >
              <option value="PENDING">Pending ({pendingTotal})</option>
              <option value="APPROVED">Approved</option>
              <option value="REJECTED">Rejected</option>
              <option value="EXPIRED">Expired</option>
              <option value="ALL">All Requests</option>
            </select>
          </div>

          {topupsQuery.isLoading ? (
            <div className="rounded-2xl bg-canvas p-10 text-center text-sm text-ink-secondary">
              Loading {coinName} top-up requests...
            </div>
          ) : topups.length === 0 ? (
            <div className="rounded-2xl bg-canvas p-10 text-center text-sm text-ink-secondary">
              No top-up requests match your filters.
            </div>
          ) : (
            <div className="space-y-3">
              {topups.map((req) => (
                <div key={req._id} className="rounded-2xl bg-canvas p-4 sm:p-5 space-y-3">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-extrabold text-ink">
                          {req.userName || "Player"}
                        </span>
                        <span
                          className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold ${STATUS_STYLE[req.status]}`}
                        >
                          {req.status}
                        </span>
                        {req.isCoinBanned ? (
                          <span className="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-brand text-white">
                            COIN BANNED
                          </span>
                        ) : null}
                      </div>
                      <p className="text-xs text-ink-secondary mt-0.5">
                        {req.userEmail || req.authId} · Auth ID: <code className="text-[11px]">{req.authId}</code>
                      </p>
                    </div>

                    <div className="text-right">
                      <p className="text-base font-extrabold text-ink tabular-nums">
                        {req.approvedCoins ?? req.requestedCoins} {coinName}
                      </p>
                      <p className="text-xs text-ink-secondary tabular-nums">
                        {req.amountBdt} BDT ({req.bdtPerCoin ?? 1} BDT/{coinName} · Req {req.requestedCoins})
                      </p>
                    </div>
                  </div>

                  {/* Fraud Detection Telemetry */}
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 rounded-2xl bg-surface/70 p-3 text-xs">
                    <div>
                      <span className="text-ink-muted block">bKash TrxID</span>
                      <span className="font-mono font-bold text-ink select-all">{req.trxId}</span>
                    </div>
                    <div>
                      <span className="text-ink-muted block">Sender Number</span>
                      <span className="font-mono font-semibold text-ink select-all">{req.senderNumber}</span>
                    </div>
                    <div>
                      <span className="text-ink-muted block">Android Device ID</span>
                      <span className="font-mono font-semibold text-ink break-all select-all">
                        {req.deviceId}
                      </span>
                    </div>
                    <div>
                      <span className="text-ink-muted block">Server IP Address</span>
                      <span className="font-mono font-semibold text-ink select-all">{req.ipAddress}</span>
                    </div>
                  </div>

                  {req.adminNote ? (
                    <p className="text-xs text-ink-secondary bg-surface/60 rounded-xl px-3 py-2">
                      <span className="font-bold text-ink">Admin Note:</span> {req.adminNote}
                    </p>
                  ) : null}

                  <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                    <span className="text-xs text-ink-muted">
                      Submitted {formatLocalDateTime(req.createdAt)}
                      {req.reviewedAt ? ` · Reviewed ${formatLocalDateTime(req.reviewedAt)}` : ""}
                    </span>

                    <div className="flex flex-wrap items-center gap-2">
                      {req.status === "PENDING" ? (
                        <>
                          <button
                            type="button"
                            onClick={() => openApproveModal(req)}
                            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold transition"
                          >
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            Approve
                          </button>
                          <button
                            type="button"
                            onClick={() => openRejectModal(req)}
                            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-brand-tint hover:bg-brand/15 text-brand text-xs font-bold transition"
                          >
                            <XCircle className="w-3.5 h-3.5" />
                            Reject
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setReassignTarget(req);
                              setReassignUserId("");
                              setReassignNote("");
                            }}
                            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-full bg-surface hover:bg-surface/80 text-ink text-xs font-semibold transition"
                          >
                            <ArrowLeftRight className="w-3.5 h-3.5" />
                            Reassign
                          </button>
                        </>
                      ) : null}

                      {req.status === "APPROVED" ? (
                        <button
                          type="button"
                          onClick={() => {
                            setReverseTarget(req);
                            setReverseNote("");
                            setFreezeOnShortfall(true);
                          }}
                          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-brand-tint text-brand text-xs font-bold transition"
                        >
                          <RotateCcw className="w-3.5 h-3.5" />
                          Reverse Credit
                        </button>
                      ) : null}

                      {req.status === "REJECTED" || req.status === "EXPIRED" ? (
                        <button
                          type="button"
                          onClick={() => reopenMutation.mutate(req._id)}
                          disabled={reopenMutation.isPending}
                          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-surface text-ink text-xs font-bold transition"
                        >
                          <RotateCcw className="w-3.5 h-3.5" />
                          Reopen
                        </button>
                      ) : null}

                      <button
                        type="button"
                        onClick={() => openBanModal(req)}
                        className="inline-flex items-center gap-1.5 px-3 py-2 rounded-full bg-ink text-white text-xs font-bold hover:opacity-90 transition"
                      >
                        <Ban className="w-3.5 h-3.5" />
                        Fraud Ban
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Pagination */}
          {meta && meta.totalPage > 1 ? (
            <div className="flex items-center justify-between pt-2">
              <span className="text-xs text-ink-secondary">
                Page {meta.page} of {meta.totalPage} ({meta.total} total)
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="px-4 py-2 rounded-full bg-canvas text-xs font-bold text-ink disabled:opacity-40"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={page >= meta.totalPage}
                  onClick={() => setPage((p) => p + 1)}
                  className="px-4 py-2 rounded-full bg-canvas text-xs font-bold text-ink disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>
          ) : null}
        </div>
      ) : activeTab === "withdraws" ? (
        <div className="rounded-3xl bg-surface p-5 lg:p-6 space-y-4">
          <div className="flex flex-col md:flex-row gap-3">
            <div className="flex-1 flex items-center gap-2.5 bg-canvas rounded-2xl px-4 h-11">
              <Search className="w-4 h-4 text-ink-muted shrink-0" />
              <input
                type="text"
                value={withdrawSearch}
                onChange={(e) => {
                  setWithdrawSearch(e.target.value);
                  setWithdrawPage(1);
                }}
                placeholder="Search..."
                className="bg-transparent text-sm text-ink placeholder:text-ink-muted outline-none w-full"
              />
            </div>
            <select
              value={withdrawStatusFilter}
              onChange={(e) => {
                setWithdrawStatusFilter(e.target.value);
                setWithdrawPage(1);
              }}
              className="h-11 px-4 rounded-2xl bg-canvas text-sm font-semibold text-ink outline-none"
            >
              <option value="PENDING">Pending ({pendingWithdrawTotal})</option>
              <option value="APPROVED">Approved</option>
              <option value="REJECTED">Rejected</option>
              <option value="CANCELLED">Cancelled</option>
              <option value="ALL">All Withdraws</option>
            </select>
          </div>

          {withdrawsQuery.isLoading ? (
            <div className="rounded-2xl bg-canvas p-10 text-center text-sm text-ink-secondary">
              Loading {coinName} withdrawal requests...
            </div>
          ) : withdraws.length === 0 ? (
            <div className="rounded-2xl bg-canvas p-10 text-center text-sm text-ink-secondary">
              No withdrawal requests match your filters.
            </div>
          ) : (
            <div className="space-y-3">
              {withdraws.map((req) => (
                <div key={req._id} className="rounded-2xl bg-canvas p-4 sm:p-5 space-y-3">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-extrabold text-ink">
                          {req.userName || "Player"}
                        </span>
                        <span
                          className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold ${WITHDRAW_STATUS_STYLE[req.status]}`}
                        >
                          {req.status}
                        </span>
                        {req.isCoinBanned ? (
                          <span className="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-brand text-white">
                            COIN BANNED
                          </span>
                        ) : null}
                        {req.walletFrozen ? (
                          <span className="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-amber-600 text-white">
                            FROZEN
                          </span>
                        ) : null}
                      </div>
                      <p className="text-xs text-ink-secondary mt-0.5">
                        {req.userEmail || req.authId} · Auth ID: <code className="text-[11px]">{req.authId}</code>
                      </p>
                    </div>

                    <div className="text-right">
                      <p className="text-base font-extrabold text-emerald-700 tabular-nums">
                        Pay {req.netPayoutBdt} BDT
                      </p>
                      <p className="text-xs text-ink-secondary tabular-nums">
                        {req.requestedCoins} {coinName} − {req.feeBdt} BDT fee ({req.feePercent}%)
                      </p>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 rounded-2xl bg-surface/70 p-3 text-xs">
                    <div>
                      <span className="text-ink-muted block">Receiver bKash</span>
                      <span className="font-mono font-bold text-ink select-all">{req.receiverNumber}</span>
                    </div>
                    <div>
                      <span className="text-ink-muted block">Payout TrxID</span>
                      <span className="font-mono font-bold text-ink select-all">
                        {req.payoutTrxId || "—"}
                      </span>
                    </div>
                    <div>
                      <span className="text-ink-muted block">Current Balances</span>
                      <span className="font-semibold text-ink tabular-nums">
                        {req.coinBalance ?? 0} {coinName} · {req.sparksBalance ?? 0} {sparksName}
                      </span>
                    </div>
                    <div>
                      <span className="text-ink-muted block">Device / IP</span>
                      <span className="font-mono font-semibold text-ink break-all select-all">
                        {req.deviceId} · {req.ipAddress}
                      </span>
                    </div>
                  </div>

                  {req.adminNote ? (
                    <p className="text-xs text-ink-secondary bg-surface/60 rounded-xl px-3 py-2">
                      <span className="font-bold text-ink">Note:</span> {req.adminNote}
                    </p>
                  ) : null}

                  <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                    <span className="text-xs text-ink-muted">
                      Submitted {formatLocalDateTime(req.createdAt)}
                      {req.reviewedAt ? ` · Reviewed ${formatLocalDateTime(req.reviewedAt)}` : ""}
                    </span>

                    <div className="flex flex-wrap items-center gap-2">
                      {req.status === "PENDING" ? (
                        <>
                          <button
                            type="button"
                            onClick={() => {
                              setApproveWithdrawTarget(req);
                              setPayoutTrxIdInput("");
                              setApproveWithdrawNote("");
                            }}
                            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold transition"
                          >
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            Send &amp; Approve
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setRejectWithdrawTarget(req);
                              setRejectWithdrawNote("");
                            }}
                            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-brand-tint hover:bg-brand/15 text-brand text-xs font-bold transition"
                          >
                            <XCircle className="w-3.5 h-3.5" />
                            Reject &amp; Refund
                          </button>
                        </>
                      ) : null}

                      <button
                        type="button"
                        onClick={() => openBanModal(req)}
                        className="inline-flex items-center gap-1.5 px-3 py-2 rounded-full bg-ink text-white text-xs font-bold hover:opacity-90 transition"
                      >
                        <Ban className="w-3.5 h-3.5" />
                        Fraud Ban
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}

          {withdrawMeta && withdrawMeta.totalPage > 1 ? (
            <div className="flex items-center justify-between pt-2">
              <span className="text-xs text-ink-secondary">
                Page {withdrawMeta.page} of {withdrawMeta.totalPage} ({withdrawMeta.total} total)
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={withdrawPage <= 1}
                  onClick={() => setWithdrawPage((p) => Math.max(1, p - 1))}
                  className="px-4 py-2 rounded-full bg-canvas text-xs font-bold text-ink disabled:opacity-40"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={withdrawPage >= withdrawMeta.totalPage}
                  onClick={() => setWithdrawPage((p) => p + 1)}
                  className="px-4 py-2 rounded-full bg-canvas text-xs font-bold text-ink disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>
          ) : null}
        </div>
      ) : (
        <div className="rounded-3xl bg-surface p-5 lg:p-6 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-extrabold text-ink">Time-Based & Permanent Coin Bans</h2>
            <label className="inline-flex items-center gap-2 text-xs font-semibold text-ink cursor-pointer">
              <input
                type="checkbox"
                checked={activeBansOnly}
                onChange={(e) => {
                  setActiveBansOnly(e.target.checked);
                  setBanPage(1);
                }}
              />
              Active Bans Only
            </label>
          </div>

          {bansQuery.isLoading ? (
            <div className="rounded-2xl bg-canvas p-10 text-center text-sm text-ink-secondary">
              Loading fraud bans...
            </div>
          ) : bans.length === 0 ? (
            <div className="rounded-2xl bg-canvas p-10 text-center text-sm text-ink-secondary">
              No coin fraud bans recorded.
            </div>
          ) : (
            <div className="space-y-3">
              {bans.map((b) => (
                <div
                  key={b._id}
                  className="rounded-2xl bg-canvas p-4 flex flex-wrap items-center justify-between gap-4"
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-extrabold text-ink">
                        {b.userName || "Player"}
                      </span>
                      <span
                        className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold ${
                          b.revokedAt
                            ? "bg-surface text-ink-secondary"
                            : "bg-brand-tint text-brand"
                        }`}
                      >
                        {b.revokedAt
                          ? "REVOKED"
                          : b.bannedUntil
                          ? `Until ${formatLocalDateTime(b.bannedUntil)}`
                          : "PERMANENT"}
                      </span>
                    </div>
                    <p className="text-xs text-ink-secondary">
                      Auth: <code>{b.authId}</code>
                      {b.deviceId ? (
                        <>
                          {" "}
                          · Device: <code>{b.deviceId}</code>
                        </>
                      ) : (
                        " · User-level ban only"
                      )}
                    </p>
                    <p className="text-xs text-ink">
                      <span className="font-semibold">Reason:</span> {b.reason}
                    </p>
                  </div>

                  {!b.revokedAt ? (
                    <button
                      type="button"
                      onClick={() => revokeBanMutation.mutate(b._id)}
                      disabled={revokeBanMutation.isPending}
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-surface hover:bg-brand-tint hover:text-brand text-xs font-bold text-ink transition"
                    >
                      <ShieldOff className="w-3.5 h-3.5" />
                      Unban Early
                    </button>
                  ) : (
                    <span className="text-xs text-ink-muted">
                      Revoked {formatLocalDateTime(b.revokedAt)}
                    </span>
                  )}
                </div>
              ))}
            </div>
          )}

          {banMeta && (banMeta.totalPage ?? 1) > 1 ? (
            <div className="flex items-center justify-end gap-2 pt-2">
              <button
                type="button"
                disabled={banPage <= 1}
                onClick={() => setBanPage((p) => Math.max(1, p - 1))}
                className="px-4 py-2 rounded-full bg-canvas text-xs font-bold text-ink disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={banPage >= (banMeta.totalPage ?? 1)}
                onClick={() => setBanPage((p) => p + 1)}
                className="px-4 py-2 rounded-full bg-canvas text-xs font-bold text-ink disabled:opacity-40"
              >
                Next
              </button>
            </div>
          ) : null}
        </div>
      )}

      {/* Approve Modal (Inline Editable Coin Amount) */}
      {approveTarget ? (
        <div className="fixed inset-0 z-50 bg-ink/40 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const parsed = Number(approveCoinsInput);
              if (!Number.isInteger(parsed) || parsed < 1) {
                notify("err", "Approved coins must be a whole integer >= 1.");
                return;
              }
              approveMutation.mutate({
                id: approveTarget._id,
                approvedCoins: parsed,
                adminNote: approveNoteInput.trim() || undefined,
              });
            }}
            className="w-full max-w-md rounded-3xl bg-canvas p-6 shadow-2xl space-y-4"
          >
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-lg font-extrabold text-ink">Approve {coinName} Top-Up</h2>
                <p className="text-xs text-ink-secondary">
                  TrxID {approveTarget.trxId} · Sent by {approveTarget.senderNumber}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setApproveTarget(null)}
                className="w-9 h-9 rounded-full bg-surface flex items-center justify-center text-ink-secondary"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="rounded-2xl bg-surface p-3 text-xs space-y-1">
              <div className="flex justify-between">
                <span className="text-ink-muted">Claimed Amount</span>
                <span className="font-bold text-ink">{approveTarget.amountBdt} BDT</span>
              </div>
              <div className="flex justify-between">
                <span className="text-ink-muted">Calculated ({approveTarget.coinsPerBdt}/BDT)</span>
                <span className="font-bold text-ink">
                  {approveTarget.requestedCoins} {coinName}
                </span>
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-ink mb-1.5">
                Final Approved {coinName} (Editable)
              </label>
              <input
                type="number"
                min={1}
                step={1}
                value={approveCoinsInput}
                onChange={(e) => setApproveCoinsInput(e.target.value)}
                className="w-full h-11 px-4 rounded-2xl bg-surface text-sm font-bold text-ink outline-none tabular-nums"
                required
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-ink mb-1.5">
                Admin Note{" "}
                {Number(approveCoinsInput) !== approveTarget.requestedCoins
                  ? "(Required because amount was modified)"
                  : "(Optional)"}
              </label>
              <input
                type="text"
                value={approveNoteInput}
                onChange={(e) => setApproveNoteInput(e.target.value)}
                placeholder="e.g., Received 300 BDT in bKash instead of 500 BDT"
                className="w-full h-11 px-4 rounded-2xl bg-surface text-sm text-ink outline-none"
                required={Number(approveCoinsInput) !== approveTarget.requestedCoins}
              />
            </div>

            <div className="flex gap-3 pt-1">
              <button
                type="button"
                onClick={() => setApproveTarget(null)}
                className="flex-1 h-11 rounded-full bg-surface text-sm font-semibold text-ink"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={approveMutation.isPending}
                className="flex-1 h-11 rounded-full bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-bold disabled:opacity-60"
              >
                {approveMutation.isPending ? "Crediting..." : "Confirm & Credit"}
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {/* Reject Modal */}
      {rejectTarget ? (
        <div className="fixed inset-0 z-50 bg-ink/40 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              rejectMutation.mutate({
                id: rejectTarget._id,
                adminNote: rejectNoteInput.trim() || undefined,
              });
            }}
            className="w-full max-w-md rounded-3xl bg-canvas p-6 shadow-2xl space-y-4"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-extrabold text-ink">Reject Top-Up</h2>
              <button
                type="button"
                onClick={() => setRejectTarget(null)}
                className="w-9 h-9 rounded-full bg-surface flex items-center justify-center"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-ink-secondary">
              Rejecting TrxID <strong>{rejectTarget.trxId}</strong> ({rejectTarget.amountBdt} BDT).
            </p>
            <input
              type="text"
              value={rejectNoteInput}
              onChange={(e) => setRejectNoteInput(e.target.value)}
              placeholder="Reason / admin note (optional)..."
              className="w-full h-11 px-4 rounded-2xl bg-surface text-sm text-ink outline-none"
            />
            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => setRejectTarget(null)}
                className="flex-1 h-11 rounded-full bg-surface text-sm font-semibold text-ink"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={rejectMutation.isPending}
                className="flex-1 h-11 rounded-full bg-brand text-white text-sm font-bold disabled:opacity-60"
              >
                {rejectMutation.isPending ? "Rejecting..." : "Reject"}
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {/* Reverse Approved Modal */}
      {reverseTarget ? (
        <div className="fixed inset-0 z-50 bg-ink/40 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              reverseMutation.mutate({
                id: reverseTarget._id,
                adminNote: reverseNote.trim(),
                freezeWalletOnShortfall: freezeOnShortfall,
              });
            }}
            className="w-full max-w-md rounded-3xl bg-canvas p-6 shadow-2xl space-y-4"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-extrabold text-ink">Reverse Approved Top-Up</h2>
              <button
                type="button"
                onClick={() => setReverseTarget(null)}
                className="w-9 h-9 rounded-full bg-surface flex items-center justify-center"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-ink-secondary">
              Inserts an immutable REVERSAL debit for {reverseTarget.approvedCoins ?? reverseTarget.requestedCoins} {coinName}.
            </p>
            <input
              type="text"
              value={reverseNote}
              onChange={(e) => setReverseNote(e.target.value)}
              placeholder="Reason for reversal (required)..."
              className="w-full h-11 px-4 rounded-2xl bg-surface text-sm text-ink outline-none"
              minLength={3}
              required
            />
            <label className="flex items-center gap-2 text-xs font-semibold text-ink cursor-pointer">
              <input
                type="checkbox"
                checked={freezeOnShortfall}
                onChange={(e) => setFreezeOnShortfall(e.target.checked)}
              />
              Freeze wallet if user already spent the coins
            </label>
            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => setReverseTarget(null)}
                className="flex-1 h-11 rounded-full bg-surface text-sm font-semibold text-ink"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={reverseMutation.isPending}
                className="flex-1 h-11 rounded-full bg-brand text-white text-sm font-bold"
              >
                {reverseMutation.isPending ? "Reversing..." : "Reverse Now"}
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {/* Reassign Pending TrxID Modal */}
      {reassignTarget ? (
        <div className="fixed inset-0 z-50 bg-ink/40 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              reassignMutation.mutate({
                id: reassignTarget._id,
                targetUserId: reassignUserId.trim(),
                adminNote: reassignNote.trim(),
              });
            }}
            className="w-full max-w-md rounded-3xl bg-canvas p-6 shadow-2xl space-y-4"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-extrabold text-ink">Reassign Pending TrxID</h2>
              <button
                type="button"
                onClick={() => {
                  setReassignTarget(null);
                  setReassignUserId("");
                  setReassignSelectedUser(null);
                }}
                className="w-9 h-9 rounded-full bg-surface flex items-center justify-center"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <UserSearchPicker
              value={reassignUserId}
              selectedUser={reassignSelectedUser}
              onSelect={(user, idValue) => {
                setReassignSelectedUser(user);
                setReassignUserId(user?.profileId || user?.authId || idValue);
              }}
              placeholder="Search owner by full name, email, or paste ID..."
            />
            <input
              type="text"
              value={reassignNote}
              onChange={(e) => setReassignNote(e.target.value)}
              placeholder="Verification note..."
              className="w-full h-11 px-4 rounded-2xl bg-surface text-sm text-ink outline-none"
              required
            />
            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => setReassignTarget(null)}
                className="flex-1 h-11 rounded-full bg-surface text-sm font-semibold text-ink"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={reassignMutation.isPending}
                className="flex-1 h-11 rounded-full bg-brand text-white text-sm font-bold"
              >
                Reassign
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {/* Time-Based Fraud Ban Modal */}
      {banTarget ? (
        <div className="fixed inset-0 z-50 bg-ink/40 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const durationHours =
                banDuration === "permanent" ? null : Number(banDuration);
              banMutation.mutate({
                targetAuthId: banTarget.authId,
                deviceId: banDeviceChecked ? banTarget.deviceId : null,
                banDevice: banDeviceChecked,
                durationHours,
                reason: banReason.trim(),
                autoRejectPending,
              });
            }}
            className="w-full max-w-md rounded-3xl bg-canvas p-6 shadow-2xl space-y-4"
          >
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-lg font-extrabold text-ink">Apply Fraud Ban</h2>
                <p className="text-xs text-ink-secondary">
                  {banTarget.userName || "Player"} · Never bans CGNAT IP
                </p>
              </div>
              <button
                type="button"
                onClick={() => setBanTarget(null)}
                className="w-9 h-9 rounded-full bg-surface flex items-center justify-center"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div>
              <label className="block text-xs font-semibold text-ink mb-1.5">
                Ban Duration
              </label>
              <select
                value={banDuration}
                onChange={(e) => setBanDuration(e.target.value)}
                className="w-full h-11 px-4 rounded-2xl bg-surface text-sm font-semibold text-ink outline-none"
              >
                <option value="24">24 Hours</option>
                <option value="168">7 Days (168h)</option>
                <option value="720">30 Days (720h)</option>
                <option value="permanent">Permanent Ban</option>
              </select>
            </div>

            {banTarget.deviceId ? (
              <label className="flex items-start gap-2.5 text-xs font-semibold text-ink cursor-pointer rounded-2xl bg-surface p-3">
                <input
                  type="checkbox"
                  checked={banDeviceChecked}
                  onChange={(e) => setBanDeviceChecked(e.target.checked)}
                  className="mt-0.5"
                />
                <span>
                  Also block Android Device ID:{" "}
                  <code className="block text-[11px] text-ink-secondary break-all">
                    {banTarget.deviceId}
                  </code>
                </span>
              </label>
            ) : null}

            <label className="flex items-center gap-2 text-xs font-semibold text-ink cursor-pointer">
              <input
                type="checkbox"
                checked={autoRejectPending}
                onChange={(e) => setAutoRejectPending(e.target.checked)}
              />
              Auto-reject all open pending top-ups for this user
            </label>

            <div>
              <label className="block text-xs font-semibold text-ink mb-1.5">
                Ban Reason
              </label>
              <input
                type="text"
                value={banReason}
                onChange={(e) => setBanReason(e.target.value)}
                placeholder="e.g., Fake bKash TrxID spam"
                className="w-full h-11 px-4 rounded-2xl bg-surface text-sm text-ink outline-none"
                minLength={3}
                required
              />
            </div>

            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => setBanTarget(null)}
                className="flex-1 h-11 rounded-full bg-surface text-sm font-semibold text-ink"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={banMutation.isPending}
                className="flex-1 h-11 rounded-full bg-brand text-white text-sm font-bold"
              >
                {banMutation.isPending ? "Banning..." : "Confirm Fraud Ban"}
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {/* Approve Withdraw Modal (Requires Payout TrxID) */}
      {approveWithdrawTarget ? (
        <div className="fixed inset-0 z-50 bg-ink/40 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              approveWithdrawMutation.mutate({
                id: approveWithdrawTarget._id,
                payoutTrxId: payoutTrxIdInput.trim(),
                adminNote: approveWithdrawNote.trim() || undefined,
              });
            }}
            className="w-full max-w-md rounded-3xl bg-canvas p-6 shadow-2xl space-y-4"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-extrabold text-ink">Approve Withdrawal</h2>
              <button
                type="button"
                onClick={() => setApproveWithdrawTarget(null)}
                className="w-9 h-9 rounded-full bg-surface flex items-center justify-center"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-ink-secondary">
              Send <strong className="text-emerald-700">{approveWithdrawTarget.netPayoutBdt} BDT</strong>{" "}
              to bKash <strong className="font-mono text-ink">{approveWithdrawTarget.receiverNumber}</strong>,
              then enter the bKash payout TrxID below.
            </p>
            <div>
              <label className="block text-xs font-semibold text-ink mb-1.5">
                Payout bKash TrxID
              </label>
              <input
                type="text"
                value={payoutTrxIdInput}
                onChange={(e) => setPayoutTrxIdInput(e.target.value)}
                placeholder="e.g. BK98XYZ123"
                minLength={8}
                maxLength={14}
                className="w-full h-11 px-4 rounded-2xl bg-surface text-sm font-mono font-bold text-ink uppercase outline-none"
                required
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-ink mb-1.5">
                Admin Note (optional)
              </label>
              <input
                type="text"
                value={approveWithdrawNote}
                onChange={(e) => setApproveWithdrawNote(e.target.value)}
                placeholder="Optional payout note"
                className="w-full h-11 px-4 rounded-2xl bg-surface text-sm text-ink outline-none"
              />
            </div>
            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => setApproveWithdrawTarget(null)}
                className="flex-1 h-11 rounded-full bg-surface text-sm font-semibold text-ink"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={approveWithdrawMutation.isPending}
                className="flex-1 h-11 rounded-full bg-emerald-600 text-white text-sm font-bold"
              >
                {approveWithdrawMutation.isPending ? "Saving..." : "Confirm Payout"}
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {/* Reject Withdraw Modal (Auto-refunds withdrawableBalance) */}
      {rejectWithdrawTarget ? (
        <div className="fixed inset-0 z-50 bg-ink/40 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              rejectWithdrawMutation.mutate({
                id: rejectWithdrawTarget._id,
                adminNote: rejectWithdrawNote.trim(),
              });
            }}
            className="w-full max-w-md rounded-3xl bg-canvas p-6 shadow-2xl space-y-4"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-extrabold text-ink">Reject &amp; Refund Withdrawal</h2>
              <button
                type="button"
                onClick={() => setRejectWithdrawTarget(null)}
                className="w-9 h-9 rounded-full bg-surface flex items-center justify-center"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-ink-secondary">
              Rejecting refunds{" "}
              <strong className="text-ink">
                {rejectWithdrawTarget.requestedCoins} {coinName}
              </strong>{" "}
              back to the user&apos;s {coinName} balance via{" "}
              <code className="text-[11px]">WITHDRAW_REFUND</code>.
            </p>
            <div>
              <label className="block text-xs font-semibold text-ink mb-1.5">
                Rejection Reason
              </label>
              <input
                type="text"
                value={rejectWithdrawNote}
                onChange={(e) => setRejectWithdrawNote(e.target.value)}
                placeholder="e.g. Invalid bKash personal account"
                minLength={3}
                className="w-full h-11 px-4 rounded-2xl bg-surface text-sm text-ink outline-none"
                required
              />
            </div>
            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => setRejectWithdrawTarget(null)}
                className="flex-1 h-11 rounded-full bg-surface text-sm font-semibold text-ink"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={rejectWithdrawMutation.isPending}
                className="flex-1 h-11 rounded-full bg-brand text-white text-sm font-bold"
              >
                {rejectWithdrawMutation.isPending ? "Refunding..." : "Reject & Refund"}
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {/* Manual Balance Adjust Modal */}
      {adjustOpen ? (
        <div className="fixed inset-0 z-50 bg-ink/40 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!adjustAuthId.trim()) {
                notify("err", "Please search and select a target user first.");
                return;
              }
              const parsed = Number(adjustAmount);
              if (!Number.isInteger(parsed) || parsed === 0) {
                notify("err", "Amount must be a non-zero integer.");
                return;
              }
              adjustMutation.mutate({
                targetAuthId: adjustAuthId.trim(),
                amount: parsed,
                currency: adjustCurrency,
                unfreezeWallet: adjustUnfreeze,
                note: adjustNote.trim(),
                idempotencyKey: generateIdempotencyKey(),
              });
            }}
            className="w-full max-w-md rounded-3xl bg-canvas p-6 shadow-2xl space-y-4"
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <SlidersHorizontal className="w-4 h-4 text-ink" />
                <h2 className="text-lg font-extrabold text-ink">Manual Wallet Adjustment</h2>
              </div>
              <button
                type="button"
                onClick={() => {
                  setAdjustOpen(false);
                  setAdjustAuthId("");
                  setAdjustSelectedUser(null);
                }}
                className="w-9 h-9 rounded-full bg-surface flex items-center justify-center"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <UserSearchPicker
              value={adjustAuthId}
              selectedUser={adjustSelectedUser}
              onSelect={(user, idValue) => {
                setAdjustSelectedUser(user);
                setAdjustAuthId(user?.authId || idValue);
              }}
              placeholder="Search user by full name or email..."
            />
            <div className="grid grid-cols-2 gap-3">
              <input
                type="number"
                step={1}
                value={adjustAmount}
                onChange={(e) => setAdjustAmount(e.target.value)}
                placeholder="Delta (e.g. 10 or -5)"
                className="w-full h-11 px-4 rounded-2xl bg-surface text-sm text-ink outline-none"
                required
              />
              <select
                value={adjustCurrency}
                onChange={(e) => setAdjustCurrency(e.target.value as "COIN" | "SPARKS")}
                className="w-full h-11 px-3 rounded-2xl bg-surface text-sm font-semibold text-ink outline-none"
              >
                <option value="COIN">{coinName} (Withdrawable)</option>
                <option value="SPARKS">{sparksName} (Free / Non-withdrawable)</option>
              </select>
            </div>
            <label className="flex items-center gap-2 text-xs font-semibold text-ink cursor-pointer">
              <input
                type="checkbox"
                checked={adjustUnfreeze}
                onChange={(e) => setAdjustUnfreeze(e.target.checked)}
              />
              Unfreeze wallet if balances are non-negative after adjustment
            </label>
            <input
              type="text"
              value={adjustNote}
              onChange={(e) => setAdjustNote(e.target.value)}
              placeholder="Audit note (e.g., Tournament prize bonus)"
              className="w-full h-11 px-4 rounded-2xl bg-surface text-sm text-ink outline-none"
              minLength={3}
              required
            />
            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => setAdjustOpen(false)}
                className="flex-1 h-11 rounded-full bg-surface text-sm font-semibold text-ink"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={adjustMutation.isPending}
                className="flex-1 h-11 rounded-full bg-brand text-white text-sm font-bold"
              >
                {adjustMutation.isPending ? "Saving..." : "Apply Adjustment"}
              </button>
            </div>
          </form>
        </div>
      ) : null}
    </div>
  );
}
