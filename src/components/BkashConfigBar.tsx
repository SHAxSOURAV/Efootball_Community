"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CalendarClock,
  Eye,
  EyeOff,
  Lock,
  Pencil,
  ShieldCheck,
  Smartphone,
} from "lucide-react";
import { adminCoinService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";
import type { WithdrawMode } from "@/types";
import { formatLocalDateTime } from "@/utils/dateTime";

interface BkashConfigBarProps {
  onNotify: (kind: "ok" | "err", text: string) => void;
}

function normalizeBdPhone(raw: string): string {
  let digits = raw.replace(/[\s\-()]+/g, "").trim();
  if (digits.startsWith("+880")) {
    digits = `0${digits.slice(4)}`;
  } else if (digits.startsWith("880")) {
    digits = `0${digits.slice(3)}`;
  }
  return digits;
}

export function BkashConfigBar({ onNotify }: BkashConfigBarProps) {
  const queryClient = useQueryClient();
  const role = useAdminAuthStore((s) => s.role);
  const isSuperAdmin = role === "SUPER_ADMIN";

  const [editing, setEditing] = useState(false);
  const [inputNumber, setInputNumber] = useState("");
  const [currentPassword, setCurrentPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [inlineError, setInlineError] = useState<string | null>(null);

  // Withdraw mode control state
  const [editingWithdrawMode, setEditingWithdrawMode] = useState(false);
  const [selectedWithdrawMode, setSelectedWithdrawMode] = useState<WithdrawMode>("auto");
  const [modePassword, setModePassword] = useState("");
  const [modeError, setModeError] = useState<string | null>(null);

  const configQuery = useQuery({
    queryKey: ["admin-coin-config"],
    queryFn: adminCoinService.getConfig,
  });

  const cfg = configQuery.data?.data;
  const currentNumber = cfg?.bkashNumber || "";
  const withdrawMode = cfg?.withdrawMode || "auto";
  const isWithdrawOpen = Boolean(cfg?.isWithdrawOpen);
  const withdrawLaunchAt = cfg?.withdrawLaunchAt;

  useEffect(() => {
    if (!editingWithdrawMode && cfg?.withdrawMode) {
      setSelectedWithdrawMode(cfg.withdrawMode);
    }
  }, [cfg?.withdrawMode, editingWithdrawMode]);

  useEffect(() => {
    if (!editing) {
      setInputNumber(currentNumber);
      setCurrentPassword("");
      setShowPassword(false);
      setInlineError(null);
    }
  }, [currentNumber, editing]);

  useEffect(() => {
    if (!isSuperAdmin && editing) {
      setEditing(false);
      setCurrentPassword("");
    }
  }, [isSuperAdmin, editing]);

  const updateMutation = useMutation({
    mutationFn: (payload: {
      bkashNumber?: string;
      withdrawMode?: WithdrawMode;
      currentPassword: string;
    }) => adminCoinService.updateConfig(payload),
    onSuccess: (res, vars) => {
      if (vars.bkashNumber) {
        const saved = res.data?.bkashNumber || inputNumber;
        setEditing(false);
        setCurrentPassword("");
        setShowPassword(false);
        setInlineError(null);
        onNotify("ok", `Top-up bKash number updated to ${saved}.`);
      }
      if (vars.withdrawMode) {
        setEditingWithdrawMode(false);
        setModePassword("");
        setModeError(null);
        onNotify("ok", `Withdraw mode updated to "${vars.withdrawMode}".`);
      }
      queryClient.invalidateQueries({ queryKey: ["admin-coin-config"] });
      queryClient.invalidateQueries({ queryKey: ["admin-coin-topups"] });
      queryClient.invalidateQueries({ queryKey: ["admin-coin-withdraws"] });
    },
    onError: (err: unknown, vars) => {
      const e = err as {
        response?: { data?: { message?: string } };
        message?: string;
      };
      const msg =
        e?.response?.data?.message ||
        e?.message ||
        "Failed to update wallet configuration.";
      if (vars.bkashNumber) {
        setCurrentPassword("");
        setInlineError(msg);
      }
      if (vars.withdrawMode) {
        setModePassword("");
        setModeError(msg);
      }
      onNotify("err", msg);
    },
  });

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    if (!isSuperAdmin) {
      setInlineError("Only Super Admin can change the receiving bKash number.");
      return;
    }
    const normalized = normalizeBdPhone(inputNumber);
    if (!/^01[3-9]\d{8}$/.test(normalized)) {
      setInlineError("Enter a valid Bangladeshi mobile number (01XXXXXXXXX).");
      return;
    }
    if (!currentPassword) {
      setInlineError("Enter your Super Admin password to confirm.");
      return;
    }
    setInlineError(null);
    updateMutation.mutate({
      bkashNumber: normalized,
      currentPassword,
    });
  };

  return (
    <div className="space-y-3">
      <div className="rounded-3xl bg-surface px-5 py-3.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-full bg-brand-tint flex items-center justify-center shrink-0">
            <Smartphone className="w-4 h-4 text-brand" />
          </div>
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wide text-ink-secondary">
              Receiving bKash Number
            </p>
            <p className="text-base font-extrabold text-ink tabular-nums">
              {configQuery.isLoading && !configQuery.data
                ? "Loading..."
                : currentNumber || "Not configured"}
            </p>
          </div>
        </div>

        {!isSuperAdmin ? (
          <div
            className="inline-flex items-center gap-1.5 h-9 px-4 rounded-full bg-canvas text-xs font-semibold text-ink-secondary"
            title="Only Super Admin can modify the receiving bKash number"
          >
            <Lock className="w-3.5 h-3.5" />
            Super Admin Only
          </div>
        ) : editing ? (
          <form onSubmit={handleSave} className="flex flex-col items-end gap-2">
            <div className="flex flex-wrap items-center justify-end gap-2">
              <input
                type="tel"
                value={inputNumber}
                onChange={(e) => {
                  setInputNumber(e.target.value);
                  setInlineError(null);
                }}
                placeholder="01XXXXXXXXX"
                maxLength={15}
                aria-label="New bKash number"
                className="h-9 w-40 px-3.5 rounded-full bg-canvas text-sm font-bold text-ink tabular-nums outline-none border border-ink/10 focus:border-ink"
              />
              <div className="relative">
                <input
                  type={showPassword ? "text" : "password"}
                  value={currentPassword}
                  onChange={(e) => {
                    setCurrentPassword(e.target.value);
                    setInlineError(null);
                  }}
                  placeholder="Super Admin password"
                  autoComplete="current-password"
                  maxLength={128}
                  aria-label="Super Admin password"
                  className="h-9 w-48 pl-3.5 pr-9 rounded-full bg-canvas text-xs font-semibold text-ink outline-none border border-ink/10 focus:border-ink"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-ink-secondary hover:text-ink"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? (
                    <EyeOff className="w-3.5 h-3.5" />
                  ) : (
                    <Eye className="w-3.5 h-3.5" />
                  )}
                </button>
              </div>
              <button
                type="submit"
                disabled={updateMutation.isPending}
                className="h-9 px-4 rounded-full bg-brand hover:bg-brand-hover text-white text-xs font-bold disabled:opacity-60 transition"
              >
                {updateMutation.isPending ? "Verifying..." : "Verify & Save"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setEditing(false);
                  setInputNumber(currentNumber);
                  setCurrentPassword("");
                  setShowPassword(false);
                  setInlineError(null);
                }}
                disabled={updateMutation.isPending}
                className="h-9 px-3.5 rounded-full bg-canvas text-xs font-semibold text-ink-secondary hover:text-ink transition"
              >
                Cancel
              </button>
            </div>
            {inlineError ? (
              <p className="text-xs font-semibold text-brand">{inlineError}</p>
            ) : (
              <p className="text-[11px] text-ink-secondary flex items-center gap-1">
                <ShieldCheck className="w-3 h-3 text-emerald-600" />
                Protected: requires Super Admin password confirmation
              </p>
            )}
          </form>
        ) : (
          <button
            type="button"
            onClick={() => {
              setInputNumber(currentNumber);
              setCurrentPassword("");
              setShowPassword(false);
              setInlineError(null);
              setEditing(true);
            }}
            className="inline-flex items-center gap-1.5 h-9 px-4 rounded-full bg-canvas hover:bg-canvas/80 text-xs font-bold text-ink transition"
          >
            <Pencil className="w-3.5 h-3.5" />
            Change Number
          </button>
        )}
      </div>

      {/* Withdraw Launch Gate Bar */}
      <div className="rounded-3xl bg-surface px-5 py-3.5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-4">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-full bg-canvas flex items-center justify-center shrink-0">
              <CalendarClock className="w-4 h-4 text-ink" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <p className="text-[11px] font-semibold uppercase tracking-wide text-ink-secondary">
                  Withdrawals (COIN only · {cfg?.withdrawFeePercent ?? 2}% Fee · {cfg?.minWithdrawBdt ?? 100}–{cfg?.maxWithdrawBdt ?? 25000} BDT)
                </p>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                    isWithdrawOpen
                      ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
                      : withdrawMode === "paused"
                      ? "bg-brand-tint text-brand border border-brand/20"
                      : "bg-amber-50 text-amber-800 border border-amber-200"
                  }`}
                >
                  {isWithdrawOpen
                    ? `OPEN (${withdrawMode.toUpperCase()})`
                    : withdrawMode === "paused"
                    ? "PAUSED"
                    : "SCHEDULED"}
                </span>
              </div>
              <p className="text-xs text-ink-secondary">
                {withdrawLaunchAt
                  ? `Auto-launch: ${formatLocalDateTime(withdrawLaunchAt)}`
                  : "Auto-launch: Jan 1, 2027 00:00 (Asia/Dhaka)"}
              </p>
            </div>
          </div>
        </div>

        {isSuperAdmin ? (
          <div className="flex flex-wrap items-center gap-2">
            {editingWithdrawMode ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!modePassword) {
                    setModeError("Super Admin password required.");
                    return;
                  }
                  setModeError(null);
                  updateMutation.mutate({
                    withdrawMode: selectedWithdrawMode,
                    currentPassword: modePassword,
                  });
                }}
                className="flex flex-wrap items-center gap-2"
              >
                <select
                  value={selectedWithdrawMode}
                  onChange={(e) => setSelectedWithdrawMode(e.target.value as WithdrawMode)}
                  className="h-9 px-3 rounded-full bg-canvas text-xs font-bold text-ink outline-none"
                >
                  <option value="auto">Auto (Jan 1)</option>
                  <option value="enabled">Force Enable</option>
                  <option value="paused">Pause Withdraws</option>
                </select>
                <input
                  type="password"
                  value={modePassword}
                  onChange={(e) => {
                    setModePassword(e.target.value);
                    setModeError(null);
                  }}
                  placeholder="Super Admin password"
                  className="h-9 w-40 px-3 rounded-full bg-canvas text-xs font-semibold text-ink outline-none"
                />
                <button
                  type="submit"
                  disabled={updateMutation.isPending}
                  className="h-9 px-3.5 rounded-full bg-brand text-white text-xs font-bold disabled:opacity-60"
                >
                  Save
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setEditingWithdrawMode(false);
                    setModePassword("");
                    setModeError(null);
                  }}
                  className="h-9 px-3 rounded-full bg-canvas text-xs font-semibold text-ink-secondary"
                >
                  Cancel
                </button>
                {modeError ? (
                  <span className="text-xs font-semibold text-brand">{modeError}</span>
                ) : null}
              </form>
            ) : (
              <button
                type="button"
                onClick={() => {
                  setSelectedWithdrawMode(withdrawMode);
                  setModePassword("");
                  setModeError(null);
                  setEditingWithdrawMode(true);
                }}
                className="inline-flex items-center gap-1.5 h-9 px-3.5 rounded-full bg-canvas hover:bg-canvas/80 text-xs font-bold text-ink transition"
              >
                <Pencil className="w-3.5 h-3.5" />
                Withdraw Gate
              </button>
            )}
          </div>
        ) : null}
      </div>
    </div>
  );
}
