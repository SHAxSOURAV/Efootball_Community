"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, Pencil, Plus } from "lucide-react";
import { DashboardShell } from "@/components/DashboardShell";
import { GiveawayDetailModal } from "@/components/giveaways/GiveawayDetailModal";
import { GiveawayFormModal } from "@/components/giveaways/GiveawayFormModal";
import { PromoSparksConfigPanel } from "@/components/giveaways/PromoSparksConfigPanel";
import {
  DailyBonusConfigPanel,
  ReferralConfigPanel,
} from "@/components/giveaways/RewardsConfigTabs";
import { adminGiveawayService } from "@/services/admin_api";
import type { GiveawayRecord } from "@/types";
import { formatLocalDateTime } from "@/utils/dateTime";

type WorkspaceTab = "giveaways" | "daily_bonus" | "referrals" | "home_promo";

export default function GiveawaysPage() {
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<WorkspaceTab>("giveaways");
  const [statusFilter, setStatusFilter] = useState("all");
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<GiveawayRecord | null>(null);
  const [detailId, setDetailId] = useState<string | null>(null);

  const listQ = useQuery({
    queryKey: ["admin-giveaways", statusFilter],
    queryFn: () =>
      adminGiveawayService.list({ status: statusFilter, page: 1, limit: 30 }),
    enabled: tab === "giveaways",
  });

  const giveaways = listQ.data?.data ?? [];

  return (
    <DashboardShell>
      <div className="flex flex-wrap items-center justify-between gap-4 mb-6">
        <div>
          <h1 className="text-2xl lg:text-3xl font-extrabold tracking-tight text-ink">
            Giveaway &amp; Rewards
          </h1>
          <p className="text-sm text-ink-secondary mt-1">
            Manage Sparks giveaways, daily login streaks, and referral campaigns.
          </p>
        </div>

        {tab === "giveaways" ? (
          <button
            type="button"
            onClick={() => {
              setEditing(null);
              setFormOpen(true);
            }}
            className="px-4 py-2.5 rounded-full bg-brand text-xs font-semibold text-white flex items-center gap-1.5"
          >
            <Plus className="w-4 h-4" strokeWidth={2} />
            New Giveaway
          </button>
        ) : null}
      </div>

      <div className="flex items-center gap-2 mb-6">
        {(
          [
            { id: "giveaways", label: "Giveaways" },
            { id: "daily_bonus", label: "Daily Bonus" },
            { id: "referrals", label: "Referrals" },
            { id: "home_promo", label: "Home Promo" },
          ] as const
        ).map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id)}
            className={`px-4 py-2 rounded-full text-xs font-semibold transition-colors ${
              tab === t.id
                ? "bg-brand-tint text-brand"
                : "bg-surface text-ink-secondary hover:text-ink"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "giveaways" ? (
        <div className="p-6 rounded-2xl bg-surface/60 space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            {[
              "all",
              "active",
              "scheduled",
              "draft",
              "ended",
              "drawn",
              "prize_delivered",
              "cancelled",
            ].map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => setStatusFilter(s)}
                className={`px-3 py-1.5 rounded-full text-xs font-semibold capitalize ${
                  statusFilter === s
                    ? "bg-canvas text-ink"
                    : "text-ink-secondary hover:text-ink"
                }`}
              >
                {s.replace("_", " ")}
              </button>
            ))}
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="text-ink-secondary">
                  <th className="py-2.5 pr-4 font-semibold">Title</th>
                  <th className="py-2.5 pr-4 font-semibold">Price / Cap</th>
                  <th className="py-2.5 pr-4 font-semibold">Entries / Users</th>
                  <th className="py-2.5 pr-4 font-semibold">Spent</th>
                  <th className="py-2.5 pr-4 font-semibold">Status</th>
                  <th className="py-2.5 pr-4 font-semibold">Ends</th>
                  <th className="py-2.5 font-semibold text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-canvas">
                {giveaways.map((g) => (
                  <tr key={g._id} className="text-ink">
                    <td className="py-3 pr-4">
                      <div className="font-semibold text-sm">{g.title}</div>
                      <div className="text-ink-secondary">{g.prizeSummary}</div>
                    </td>
                    <td className="py-3 pr-4 tabular-nums">
                      <div>
                        {g.currencyMode === "coin_only"
                          ? `${g.entryPriceCoins ?? 0} COIN only`
                          : g.entryPriceSparks === 0
                          ? "Free"
                          : `${g.entryPriceSparks} Sparks / ${g.entryPriceCoins ?? g.entryPriceSparks / 10} COIN`}
                      </div>
                      <div className="text-ink-secondary">
                        {g.maxEntriesPerUser === 1
                          ? "Single entry"
                          : g.maxEntriesPerUser
                          ? `Max ${g.maxEntriesPerUser}`
                          : "Unlimited"}
                      </div>
                    </td>
                    <td className="py-3 pr-4 tabular-nums">
                      {g.totalEntries} / {g.uniqueParticipants}
                    </td>
                    <td className="py-3 pr-4 tabular-nums font-semibold">
                      {g.totalSparksSpent}S · {g.totalCoinsSpent ?? 0}C
                    </td>
                    <td className="py-3 pr-4">
                      <span className="px-2.5 py-1 rounded-full bg-canvas text-[11px] font-semibold uppercase text-ink">
                        {g.status}
                      </span>
                    </td>
                    <td className="py-3 pr-4 text-ink-secondary tabular-nums">
                      {formatLocalDateTime(g.endAt)}
                    </td>
                    <td className="py-3 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        {!["drawn", "prize_delivered", "cancelled"].includes(
                          g.status
                        ) ? (
                          <button
                            type="button"
                            onClick={() => {
                              setEditing(g);
                              setFormOpen(true);
                            }}
                            className="p-2 rounded-full bg-canvas text-ink-secondary hover:text-ink"
                            title="Edit"
                          >
                            <Pencil className="w-3.5 h-3.5" strokeWidth={1.75} />
                          </button>
                        ) : null}
                        <button
                          type="button"
                          onClick={() => setDetailId(g._id)}
                          className="p-2 rounded-full bg-canvas text-ink-secondary hover:text-ink"
                          title="Inspect"
                        >
                          <Eye className="w-3.5 h-3.5" strokeWidth={1.75} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
                {giveaways.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="py-8 text-center text-ink-secondary">
                      {listQ.isLoading ? "Loading giveaways..." : "No giveaways found."}
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {tab === "daily_bonus" ? <DailyBonusConfigPanel /> : null}
      {tab === "referrals" ? <ReferralConfigPanel /> : null}
      {tab === "home_promo" ? <PromoSparksConfigPanel /> : null}

      {formOpen ? (
        <GiveawayFormModal
          initial={editing}
          onClose={() => setFormOpen(false)}
          onSaved={() => {
            setFormOpen(false);
            queryClient.invalidateQueries({ queryKey: ["admin-giveaways"] });
          }}
        />
      ) : null}

      {detailId ? (
        <GiveawayDetailModal
          giveawayId={detailId}
          onClose={() => setDetailId(null)}
        />
      ) : null}
    </DashboardShell>
  );
}
