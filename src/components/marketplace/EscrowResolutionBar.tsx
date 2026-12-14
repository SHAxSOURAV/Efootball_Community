"use client";

import { useState } from "react";
import { ChevronDown, ChevronUp, Scale } from "lucide-react";
import type {
  AdminMarketplaceOrder,
  AdminResolveOrderPayload,
} from "@/types";

interface Props {
  order: AdminMarketplaceOrder | null;
  resolving: boolean;
  onResolve: (payload: AdminResolveOrderPayload) => void;
}

const STATUS_LABELS: Record<AdminMarketplaceOrder["status"], string> = {
  ESCROW_HELD: "Escrow Held",
  DELIVERED_PENDING_CONFIRMATION: "Pending Confirm",
  DISPUTED: "Disputed",
  COMPLETED: "Completed",
  AUTO_RELEASED: "Auto Released",
  REFUNDED: "Refunded",
  SPLIT_RESOLVED: "Split Resolved",
};

export function formatOrderStatus(
  status: AdminMarketplaceOrder["status"]
): string {
  return STATUS_LABELS[status] || status.replace(/_/g, " ");
}

export function EscrowResolutionBar({ order, resolving, onResolve }: Props) {
  const [expanded, setExpanded] = useState(order?.status === "DISPUTED");
  const [mode, setMode] = useState<"FULL_SELLER" | "FULL_BUYER" | "RATIO_SPLIT">(
    "RATIO_SPLIT"
  );
  const [buyerPercent, setBuyerPercent] = useState("50");
  const [buyerComp, setBuyerComp] = useState("0");
  const [sellerComp, setSellerComp] = useState("0");
  const [compCurrency, setCompCurrency] = useState<"COIN" | "SPARKS">("COIN");
  const [resolutionNote, setResolutionNote] = useState("");
  const [relistListing, setRelistListing] = useState(false);

  if (!order) return null;

  const canResolve = [
    "ESCROW_HELD",
    "DELIVERED_PENDING_CONFIRMATION",
    "DISPUTED",
  ].includes(order.status);

  const pct = Math.max(0, Math.min(100, Number(buyerPercent) || 0));
  const previewBuyerCoins =
    mode === "FULL_BUYER"
      ? order.amountCoins
      : mode === "FULL_SELLER"
        ? 0
        : Math.floor((order.amountCoins * pct) / 100);
  const previewSellerCoins = order.amountCoins - previewBuyerCoins;

  const handleSubmit = () => {
    if (resolutionNote.trim().length < 4) return;
    onResolve({
      mode,
      buyerPercent: mode === "RATIO_SPLIT" ? pct : undefined,
      buyerCompensation: Math.max(0, Number(buyerComp) || 0),
      sellerCompensation: Math.max(0, Number(sellerComp) || 0),
      compensationCurrency: compCurrency,
      resolutionNote: resolutionNote.trim(),
      relistListing,
    });
    setResolutionNote("");
  };

  return (
    <div className="bg-canvas/70 border-b border-ink/5 px-4 py-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 text-xs min-w-0">
          <Scale className="w-3.5 h-3.5 text-brand shrink-0" />
          <span className="font-bold text-ink tabular-nums">
            Escrow: {order.amountCoins} COIN
          </span>
          <span
            className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${
              order.status === "DISPUTED"
                ? "bg-brand-tint text-brand"
                : "bg-surface text-ink-secondary"
            }`}
          >
            {formatOrderStatus(order.status)}
          </span>
          {order.disputeReason ? (
            <span className="text-[11px] text-brand truncate max-w-md">
              Issue: {order.disputeReason}
            </span>
          ) : null}
        </div>

        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-surface text-[11px] font-semibold text-ink hover:bg-surface/80"
        >
          {canResolve ? (expanded ? "Hide Resolve" : "Resolve Escrow") : expanded ? "Hide Details" : "Details"}
          {expanded ? (
            <ChevronUp className="w-3.5 h-3.5" />
          ) : (
            <ChevronDown className="w-3.5 h-3.5" />
          )}
        </button>
      </div>

      {expanded ? (
        canResolve ? (
          <div className="mt-3 pt-3 border-t border-ink/5 grid grid-cols-1 md:grid-cols-12 gap-2.5 items-end">
            <div className="md:col-span-5 space-y-2">
              <div className="flex flex-wrap gap-1.5">
                {(
                  [
                    { id: "RATIO_SPLIT", label: "Ratio Split" },
                    { id: "FULL_BUYER", label: "Refund Buyer" },
                    { id: "FULL_SELLER", label: "Pay Seller" },
                  ] as const
                ).map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => setMode(m.id)}
                    className={`px-2.5 py-1 rounded-full text-[11px] font-semibold ${
                      mode === m.id
                        ? "bg-ink text-white"
                        : "bg-surface text-ink-secondary"
                    }`}
                  >
                    {m.label}
                  </button>
                ))}
              </div>

              {mode === "RATIO_SPLIT" ? (
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    type="number"
                    min={0}
                    max={100}
                    value={buyerPercent}
                    onChange={(e) => setBuyerPercent(e.target.value)}
                    aria-label="Buyer split percent"
                    className="w-16 bg-surface rounded-lg px-2 py-1 text-xs text-ink tabular-nums outline-none"
                  />
                  {[0, 25, 50, 75, 100].map((preset) => (
                    <button
                      key={preset}
                      type="button"
                      onClick={() => setBuyerPercent(String(preset))}
                      className={`px-2 py-0.5 rounded-full text-[10px] font-semibold tabular-nums ${
                        pct === preset
                          ? "bg-brand-tint text-brand"
                          : "bg-surface text-ink-secondary"
                      }`}
                    >
                      {preset}%
                    </button>
                  ))}
                  <span className="text-[11px] text-ink-secondary tabular-nums">
                    B: {previewBuyerCoins} / S: {previewSellerCoins}
                  </span>
                </div>
              ) : (
                <div className="text-[11px] text-ink-secondary tabular-nums">
                  Payout: Buyer {previewBuyerCoins} COIN | Seller {previewSellerCoins} COIN
                </div>
              )}
            </div>

            <div className="md:col-span-4 grid grid-cols-3 gap-1.5">
              <div>
                <label className="block text-[10px] text-ink-secondary">
                  Buyer +
                </label>
                <input
                  type="number"
                  min={0}
                  value={buyerComp}
                  onChange={(e) => setBuyerComp(e.target.value)}
                  className="mt-0.5 w-full bg-surface rounded-lg px-2 py-1 text-xs text-ink tabular-nums outline-none"
                />
              </div>
              <div>
                <label className="block text-[10px] text-ink-secondary">
                  Seller +
                </label>
                <input
                  type="number"
                  min={0}
                  value={sellerComp}
                  onChange={(e) => setSellerComp(e.target.value)}
                  className="mt-0.5 w-full bg-surface rounded-lg px-2 py-1 text-xs text-ink tabular-nums outline-none"
                />
              </div>
              <div>
                <label className="block text-[10px] text-ink-secondary">
                  Bonus
                </label>
                <button
                  type="button"
                  onClick={() =>
                    setCompCurrency((c) => (c === "COIN" ? "SPARKS" : "COIN"))
                  }
                  className="mt-0.5 w-full bg-surface rounded-lg px-2 py-1 text-xs font-semibold text-ink"
                >
                  {compCurrency}
                </button>
              </div>
            </div>

            <div className="md:col-span-3 space-y-1.5">
              <input
                value={resolutionNote}
                onChange={(e) => setResolutionNote(e.target.value)}
                placeholder="Resolution note (min 4 chars)"
                className="w-full bg-surface rounded-lg px-2.5 py-1.5 text-xs text-ink outline-none"
              />
              <div className="flex items-center justify-between gap-2">
                <label className="flex items-center gap-1.5 text-[11px] text-ink-secondary cursor-pointer">
                  <input
                    type="checkbox"
                    checked={relistListing}
                    onChange={(e) => setRelistListing(e.target.checked)}
                    className="accent-brand"
                  />
                  Relist
                </label>
                <button
                  type="button"
                  disabled={resolving || resolutionNote.trim().length < 4}
                  onClick={handleSubmit}
                  className="px-3.5 py-1.5 rounded-full bg-brand text-white text-xs font-bold disabled:opacity-40"
                >
                  {resolving ? "Resolving..." : "Resolve"}
                </button>
              </div>
            </div>
          </div>
        ) : (
          <div className="mt-2 pt-2 border-t border-ink/5 text-xs text-ink-secondary flex flex-wrap gap-3 tabular-nums">
            <span>Buyer Payout: {order.buyerPayoutCoins} COIN</span>
            <span>Seller Payout: {order.sellerPayoutCoins} COIN</span>
            {order.resolutionNote ? <span>Note: {order.resolutionNote}</span> : null}
          </div>
        )
      ) : null}
    </div>
  );
}
