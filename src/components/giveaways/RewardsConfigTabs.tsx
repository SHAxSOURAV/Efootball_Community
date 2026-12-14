"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Loader2, Trash2 } from "lucide-react";
import { UserSearchPicker } from "@/components/UserSearchPicker";
import { adminRewardsService } from "@/services/admin_api";
import type { AdminUserRecord } from "@/types";

export function DailyBonusConfigPanel() {
  const queryClient = useQueryClient();
  const cfgQ = useQuery({
    queryKey: ["admin-daily-bonus-cfg"],
    queryFn: () => adminRewardsService.getDailyBonusConfig(),
  });

  const [isEnabled, setIsEnabled] = useState(true);
  const [timezone, setTimezone] = useState("Asia/Dhaka");
  const [maxStreakDay, setMaxStreakDay] = useState(7);
  const [capBehavior, setCapBehavior] = useState<"stay_at_max" | "cycle">(
    "stay_at_max"
  );
  const [dayRewards, setDayRewards] = useState<number[]>([1, 2, 3, 4, 5, 6, 7]);
  const [restoreAuthId, setRestoreAuthId] = useState("");
  const [restoreSelectedUser, setRestoreSelectedUser] =
    useState<AdminUserRecord | null>(null);
  const [restoreStreak, setRestoreStreak] = useState("");
  const [restoreFreeze, setRestoreFreeze] = useState("1");
  const [restoreNote, setRestoreNote] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    const c = cfgQ.data?.data;
    if (!c) return;
    setIsEnabled(c.isEnabled);
    setTimezone(c.timezone || "Asia/Dhaka");
    setMaxStreakDay(c.maxStreakDay || 7);
    setCapBehavior(c.capBehavior || "stay_at_max");
    setDayRewards(c.dayRewards?.length ? c.dayRewards : [1, 2, 3, 4, 5, 6, 7]);
  }, [cfgQ.data]);

  const saveMut = useMutation({
    mutationFn: () =>
      adminRewardsService.updateDailyBonusConfig({
        isEnabled,
        timezone,
        maxStreakDay,
        capBehavior,
        dayRewards: dayRewards.slice(0, maxStreakDay),
      }),
    onSuccess: () => {
      setMsg("Daily bonus settings saved.");
      queryClient.invalidateQueries({ queryKey: ["admin-daily-bonus-cfg"] });
    },
  });

  const restoreMut = useMutation({
    mutationFn: () =>
      adminRewardsService.restoreStreak({
        targetAuthId: restoreAuthId.trim(),
        currentStreak: restoreStreak ? Number(restoreStreak) : null,
        addFreezeCredits: Number(restoreFreeze || 0),
        note: restoreNote.trim(),
      }),
    onSuccess: () => {
      setMsg("User streak updated.");
      setRestoreAuthId("");
      setRestoreSelectedUser(null);
      setRestoreStreak("");
      setRestoreNote("");
    },
  });

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <div className="p-6 rounded-2xl bg-surface/70 space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-base font-bold text-ink">Daily Streak Rewards</h3>
          <label className="flex items-center gap-2 text-xs font-semibold text-ink">
            <input
              type="checkbox"
              checked={isEnabled}
              onChange={(e) => setIsEnabled(e.target.checked)}
              className="accent-brand"
            />
            Enabled
          </label>
        </div>

        {msg ? (
          <div className="px-3.5 py-2 rounded-xl bg-canvas text-xs font-semibold text-ink">
            {msg}
          </div>
        ) : null}

        <div className="grid grid-cols-3 gap-3">
          <div>
            <label className="block text-xs font-semibold text-ink-secondary mb-1">
              Timezone
            </label>
            <input
              value={timezone}
              onChange={(e) => setTimezone(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-canvas text-xs text-ink outline-none"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-ink-secondary mb-1">
              Max Streak Day
            </label>
            <input
              type="number"
              min={1}
              max={30}
              value={maxStreakDay}
              onChange={(e) => {
                const n = Math.max(1, Math.min(30, Number(e.target.value || 7)));
                setMaxStreakDay(n);
                setDayRewards((prev) =>
                  Array.from({ length: n }, (_, i) => prev[i] ?? i + 1)
                );
              }}
              className="w-full px-3 py-2 rounded-xl bg-canvas text-xs text-ink tabular-nums outline-none"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-ink-secondary mb-1">
              After Max Day
            </label>
            <select
              value={capBehavior}
              onChange={(e) =>
                setCapBehavior(e.target.value as "stay_at_max" | "cycle")
              }
              className="w-full px-3 py-2 rounded-xl bg-canvas text-xs text-ink outline-none"
            >
              <option value="stay_at_max">Stay at max</option>
              <option value="cycle">Cycle to Day 1</option>
            </select>
          </div>
        </div>

        <div>
          <div className="text-xs font-semibold text-ink-secondary mb-2">
            Sparks Per Day
          </div>
          <div className="grid grid-cols-4 sm:grid-cols-7 gap-2">
            {Array.from({ length: maxStreakDay }).map((_, idx) => (
              <div key={idx} className="p-2 rounded-xl bg-canvas text-center">
                <div className="text-[11px] text-ink-secondary">D{idx + 1}</div>
                <input
                  type="number"
                  min={0}
                  max={1000}
                  value={dayRewards[idx] ?? 1}
                  onChange={(e) => {
                    const val = Number(e.target.value || 0);
                    setDayRewards((prev) => {
                      const next = [...prev];
                      next[idx] = val;
                      return next;
                    });
                  }}
                  className="w-full text-center text-sm font-bold text-ink tabular-nums bg-transparent outline-none mt-0.5"
                />
              </div>
            ))}
          </div>
        </div>

        <button
          type="button"
          onClick={() => saveMut.mutate()}
          disabled={saveMut.isPending}
          className="px-5 py-2.5 rounded-full bg-brand text-xs font-semibold text-white"
        >
          {saveMut.isPending ? "Saving..." : "Save Daily Bonus"}
        </button>
      </div>

      <div className="p-6 rounded-2xl bg-surface/70 space-y-4">
        <h3 className="text-base font-bold text-ink">Restore Streak / Grant Freeze</h3>
        <UserSearchPicker
          value={restoreAuthId}
          selectedUser={restoreSelectedUser}
          onSelect={(user, idValue) => {
            setRestoreSelectedUser(user);
            setRestoreAuthId(user?.authId || idValue);
          }}
          placeholder="Search player by full name or email..."
          required={false}
        />
        <div className="grid grid-cols-2 gap-3">
          <input
            type="number"
            min={0}
            value={restoreStreak}
            onChange={(e) => setRestoreStreak(e.target.value)}
            placeholder="Set streak (optional)"
            className="w-full px-3.5 py-2.5 rounded-xl bg-canvas text-xs text-ink tabular-nums outline-none"
          />
          <input
            type="number"
            min={0}
            value={restoreFreeze}
            onChange={(e) => setRestoreFreeze(e.target.value)}
            placeholder="Add freeze credits"
            className="w-full px-3.5 py-2.5 rounded-xl bg-canvas text-xs text-ink tabular-nums outline-none"
          />
        </div>
        <input
          value={restoreNote}
          onChange={(e) => setRestoreNote(e.target.value)}
          placeholder="Audit note (required)"
          className="w-full px-3.5 py-2.5 rounded-xl bg-canvas text-xs text-ink outline-none"
        />
        <button
          type="button"
          disabled={
            !restoreAuthId.trim() || restoreNote.trim().length < 3 || restoreMut.isPending
          }
          onClick={() => restoreMut.mutate()}
          className="px-5 py-2.5 rounded-full bg-canvas text-xs font-semibold text-ink disabled:opacity-50"
        >
          Apply Streak Update
        </button>
      </div>
    </div>
  );
}

export function ReferralConfigPanel() {
  const queryClient = useQueryClient();
  const cfgQ = useQuery({
    queryKey: ["admin-referral-cfg"],
    queryFn: () => adminRewardsService.getReferralConfig(),
  });
  const referralsQ = useQuery({
    queryKey: ["admin-referrals-list"],
    queryFn: () => adminRewardsService.listReferrals({ page: 1, limit: 25 }),
  });
  const domainsQ = useQuery({
    queryKey: ["admin-blocked-domains"],
    queryFn: () => adminRewardsService.listBlockedDomains(),
  });

  const [isEnabled, setIsEnabled] = useState(true);
  const [referrerSparks, setReferrerSparks] = useState("5");
  const [inviteeSparks, setInviteeSparks] = useState("2");
    const [requireAction, setRequireAction] = useState<
    "none" | "daily_claim" | "giveaway_entry" | "post_create"
  >("daily_claim");
  const [dailyCap, setDailyCap] = useState("10");
  const [totalCap, setTotalCap] = useState("100");
  const [newDomain, setNewDomain] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [savedRecent, setSavedRecent] = useState(false);

  useEffect(() => {
    if (!savedRecent) return;
    const t = setTimeout(() => setSavedRecent(false), 1800);
    return () => clearTimeout(t);
  }, [savedRecent]);

  useEffect(() => {
    const c = cfgQ.data?.data;
    if (!c) return;
    setIsEnabled(c.isEnabled);
    setReferrerSparks(String(c.referrerRewardSparks));
    setInviteeSparks(String(c.inviteeRewardSparks));
    setRequireAction(c.requireFirstAction);
    setDailyCap(String(c.maxRewardedPerUserDaily));
    setTotalCap(String(c.maxRewardedPerUserTotal));
  }, [cfgQ.data]);

  const saveCfg = useMutation({
    mutationFn: () =>
      adminRewardsService.updateReferralConfig({
        isEnabled,
        referrerRewardSparks: Number(referrerSparks || 0),
        inviteeRewardSparks: Number(inviteeSparks || 0),
        requireFirstAction: requireAction,
        maxRewardedPerUserDaily: Number(dailyCap || 10),
        maxRewardedPerUserTotal: Number(totalCap || 100),
      }),
    onSuccess: () => {
      setMsg("Saved.");
      setSavedRecent(true);
      queryClient.invalidateQueries({ queryKey: ["admin-referral-cfg"] });
    },
    onError: (err: Error) => {
      setMsg(err.message || "Failed to save.");
    },
  });

  const referrals = referralsQ.data?.data ?? [];
  const domains = domainsQ.data?.data;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="p-6 rounded-2xl bg-surface/70 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-base font-bold text-ink">Referral Campaign</h3>
            <label className="flex items-center gap-2 text-xs font-semibold text-ink">
              <input
                type="checkbox"
                checked={isEnabled}
                onChange={(e) => setIsEnabled(e.target.checked)}
                className="accent-brand"
              />
              Enabled
            </label>
          </div>
          {msg ? (
            <div className="px-3.5 py-2 rounded-xl bg-canvas text-xs font-semibold text-ink">
              {msg}
            </div>
          ) : null}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-ink-secondary mb-1">
                Referrer Sparks
              </label>
              <input
                type="number"
                min={0}
                value={referrerSparks}
                onChange={(e) => setReferrerSparks(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-canvas text-xs text-ink tabular-nums outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-ink-secondary mb-1">
                Invitee Sparks
              </label>
              <input
                type="number"
                min={0}
                value={inviteeSparks}
                onChange={(e) => setInviteeSparks(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-canvas text-xs text-ink tabular-nums outline-none"
              />
            </div>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="block text-xs font-semibold text-ink-secondary mb-1">
                Release Trigger
              </label>
              <select
                value={requireAction}
                onChange={(e) =>
                  setRequireAction(
                    e.target.value as
                      | "none"
                      | "daily_claim"
                      | "giveaway_entry"
                      | "post_create"
                  )
                }
                className="w-full px-3 py-2 rounded-xl bg-canvas text-xs text-ink outline-none"
              >
                <option value="daily_claim">1st Daily claim</option>
                <option value="giveaway_entry">1st Giveaway entry</option>
                <option value="post_create">1st Post created</option>
                <option value="none">Email verified</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold text-ink-secondary mb-1">
                Daily Cap
              </label>
              <input
                type="number"
                min={1}
                value={dailyCap}
                onChange={(e) => setDailyCap(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-canvas text-xs text-ink tabular-nums outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-ink-secondary mb-1">
                Lifetime Cap
              </label>
              <input
                type="number"
                min={1}
                value={totalCap}
                onChange={(e) => setTotalCap(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-canvas text-xs text-ink tabular-nums outline-none"
              />
            </div>
          </div>
          <button
            type="button"
            disabled={saveCfg.isPending}
            onClick={() => saveCfg.mutate()}
            className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-full bg-brand text-xs font-semibold text-white transition-all duration-150 hover:opacity-95 active:scale-95 disabled:opacity-60"
          >
            {saveCfg.isPending ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                <span>Saving...</span>
              </>
            ) : savedRecent ? (
              <>
                <Check className="w-3.5 h-3.5" />
                <span>Saved</span>
              </>
            ) : (
              <span>Save</span>
            )}
          </button>
        </div>

        <div className="p-6 rounded-2xl bg-surface/70 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-base font-bold text-ink">
              Disposable Domain Blocklist
            </h3>
            <span className="text-xs text-ink-secondary tabular-nums">
              {domains?.builtinCount ?? 0} built-in
            </span>
          </div>
          <div className="flex items-center gap-2">
            <input
              value={newDomain}
              onChange={(e) => setNewDomain(e.target.value)}
              placeholder="badmail.xyz"
              className="flex-1 px-3.5 py-2 rounded-xl bg-canvas text-xs text-ink outline-none"
            />
            <button
              type="button"
              onClick={async () => {
                if (!newDomain.trim()) return;
                await adminRewardsService.addBlockedDomain(newDomain.trim());
                setNewDomain("");
                queryClient.invalidateQueries({ queryKey: ["admin-blocked-domains"] });
              }}
              className="px-4 py-2 rounded-full bg-canvas text-xs font-semibold text-ink"
            >
              Block
            </button>
          </div>
          <div className="max-h-40 overflow-y-auto space-y-1.5">
            {(domains?.customDomains ?? []).map((d) => (
              <div
                key={d._id}
                className="flex items-center justify-between px-3 py-1.5 rounded-xl bg-canvas text-xs"
              >
                <span className="text-ink font-medium">{d.domain}</span>
                <button
                  type="button"
                  onClick={async () => {
                    await adminRewardsService.removeBlockedDomain(d.domain);
                    queryClient.invalidateQueries({ queryKey: ["admin-blocked-domains"] });
                  }}
                  className="text-ink-secondary hover:text-brand"
                >
                  <Trash2 className="w-3.5 h-3.5" strokeWidth={1.75} />
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="p-6 rounded-2xl bg-surface/70 space-y-3">
        <h3 className="text-base font-bold text-ink">Referrals &amp; Fraud Queue</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="text-ink-secondary">
                <th className="py-2 pr-3 font-semibold">Referrer</th>
                <th className="py-2 pr-3 font-semibold">Invitee</th>
                <th className="py-2 pr-3 font-semibold">Status</th>
                <th className="py-2 pr-3 font-semibold">Flags</th>
                <th className="py-2 pr-3 font-semibold">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-canvas">
              {referrals.map((r) => (
                <tr key={r._id}>
                  <td className="py-2.5 pr-3">
                    <div className="font-semibold text-ink">{r.referrerName}</div>
                    <div className="text-ink-secondary">{r.referrerEmail}</div>
                  </td>
                  <td className="py-2.5 pr-3">
                    <div className="font-semibold text-ink">{r.inviteeName}</div>
                    <div className="text-ink-secondary">{r.canonicalEmail}</div>
                  </td>
                  <td className="py-2.5 pr-3 font-semibold uppercase text-ink">
                    {r.status}
                  </td>
                  <td className="py-2.5 pr-3 text-brand">
                    {r.fraudFlags.length > 0 ? r.fraudFlags.join(", ") : "Clean"}
                  </td>
                  <td className="py-2.5 pr-3">
                    <div className="flex items-center gap-2">
                      {r.status === "pending" ? (
                        <button
                          type="button"
                          onClick={async () => {
                            await adminRewardsService.approveReferral(r._id);
                            queryClient.invalidateQueries({
                              queryKey: ["admin-referrals-list"],
                            });
                          }}
                          className="px-3 py-1 rounded-full bg-canvas text-xs font-semibold text-ink"
                        >
                          Approve
                        </button>
                      ) : null}
                      {["pending", "confirmed"].includes(r.status) ? (
                        <button
                          type="button"
                          onClick={async () => {
                            const reason = window.prompt("Clawback reason:");
                            if (!reason || reason.trim().length < 3) return;
                            await adminRewardsService.clawbackReferral(
                              r._id,
                              reason.trim()
                            );
                            queryClient.invalidateQueries({
                              queryKey: ["admin-referrals-list"],
                            });
                          }}
                          className="px-3 py-1 rounded-full bg-canvas text-xs font-semibold text-brand"
                        >
                          Clawback
                        </button>
                      ) : null}
                    </div>
                  </td>
                </tr>
              ))}
              {referrals.length === 0 ? (
                <tr>
                  <td colSpan={5} className="py-6 text-center text-ink-secondary">
                    No referrals recorded yet.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
