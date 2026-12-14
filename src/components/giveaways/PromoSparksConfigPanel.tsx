"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Power, ShieldCheck } from "lucide-react";
import { adminRewardsService } from "@/services/admin_api";

export function PromoSparksConfigPanel() {
  const queryClient = useQueryClient();
  const cfgQ = useQuery({
    queryKey: ["admin-promo-sparks-cfg"],
    queryFn: () => adminRewardsService.getPromoConfig(),
  });

  const [isEnabled, setIsEnabled] = useState(true);
  const [postCreateRewardSparks, setPostCreateRewardSparks] = useState("2");
  const [maxPostRewardsPerDay, setMaxPostRewardsPerDay] = useState("2");
  const [commentAuthorRewardSparks, setCommentAuthorRewardSparks] = useState("1");
  const [commentPostOwnerRewardSparks, setCommentPostOwnerRewardSparks] =
    useState("1");
  const [maxCommentRewardsPerDay, setMaxCommentRewardsPerDay] = useState("3");
  const [likePostOwnerRewardSparks, setLikePostOwnerRewardSparks] = useState("1");
  const [maxLikeRewardsPerDay, setMaxLikeRewardsPerDay] = useState("5");
  const [dailyCapSparks, setDailyCapSparks] = useState("10");
  const [maxRewardsPerPostLifetime, setMaxRewardsPerPostLifetime] =
    useState("10");
  const [minPostChars, setMinPostChars] = useState("25");
  const [minCommentChars, setMinCommentChars] = useState("8");
  const [commentCooldownSeconds, setCommentCooldownSeconds] = useState("30");
  const [maxPairInteractionsDaily, setMaxPairInteractionsDaily] = useState("1");
  const [blockSameDeviceOrIp, setBlockSameDeviceOrIp] = useState(true);
  const [clawbackWindowHours, setClawbackWindowHours] = useState("24");
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    const c = cfgQ.data?.data?.config;
    if (!c) return;
    setIsEnabled(Boolean(c.isEnabled));
    setPostCreateRewardSparks(String(c.postCreateRewardSparks ?? 2));
    setMaxPostRewardsPerDay(String(c.maxPostRewardsPerDay ?? 2));
    setCommentAuthorRewardSparks(String(c.commentAuthorRewardSparks ?? 1));
    setCommentPostOwnerRewardSparks(String(c.commentPostOwnerRewardSparks ?? 1));
    setMaxCommentRewardsPerDay(String(c.maxCommentRewardsPerDay ?? 3));
    setLikePostOwnerRewardSparks(String(c.likePostOwnerRewardSparks ?? 1));
    setMaxLikeRewardsPerDay(String(c.maxLikeRewardsPerDay ?? 5));
    setDailyCapSparks(String(c.dailyCapSparks ?? 10));
    setMaxRewardsPerPostLifetime(String(c.maxRewardsPerPostLifetime ?? 10));
    setMinPostChars(String(c.minPostChars ?? 25));
    setMinCommentChars(String(c.minCommentChars ?? 8));
    setCommentCooldownSeconds(String(c.commentCooldownSeconds ?? 30));
    setMaxPairInteractionsDaily(String(c.maxPairInteractionsDaily ?? 1));
    setBlockSameDeviceOrIp(Boolean(c.blockSameDeviceOrIp ?? true));
    setClawbackWindowHours(String(c.clawbackWindowHours ?? 24));
  }, [cfgQ.data]);

  const toggleMut = useMutation({
    mutationFn: (nextEnabled: boolean) =>
      adminRewardsService.updatePromoConfig({ isEnabled: nextEnabled }),
    onSuccess: (res) => {
      const next = Boolean(res.data?.isEnabled);
      setIsEnabled(next);
      setMsg(
        next
          ? "Home promotional Sparks enabled."
          : "Home promotional Sparks turned off."
      );
      void queryClient.invalidateQueries({ queryKey: ["admin-promo-sparks-cfg"] });
    },
  });

  const saveMut = useMutation({
    mutationFn: () =>
      adminRewardsService.updatePromoConfig({
        isEnabled,
        postCreateRewardSparks: Number(postCreateRewardSparks || 0),
        maxPostRewardsPerDay: Number(maxPostRewardsPerDay || 0),
        commentAuthorRewardSparks: Number(commentAuthorRewardSparks || 0),
        commentPostOwnerRewardSparks: Number(commentPostOwnerRewardSparks || 0),
        maxCommentRewardsPerDay: Number(maxCommentRewardsPerDay || 0),
        likePostOwnerRewardSparks: Number(likePostOwnerRewardSparks || 0),
        maxLikeRewardsPerDay: Number(maxLikeRewardsPerDay || 0),
        dailyCapSparks: Number(dailyCapSparks || 0),
        maxRewardsPerPostLifetime: Number(maxRewardsPerPostLifetime || 0),
        minPostChars: Number(minPostChars || 0),
        minCommentChars: Number(minCommentChars || 1),
        commentCooldownSeconds: Number(commentCooldownSeconds || 0),
        maxPairInteractionsDaily: Number(maxPairInteractionsDaily || 1),
        blockSameDeviceOrIp,
        clawbackWindowHours: Number(clawbackWindowHours || 0),
      }),
    onSuccess: () => {
      setMsg("Promotional Sparks settings saved.");
      void queryClient.invalidateQueries({ queryKey: ["admin-promo-sparks-cfg"] });
    },
  });

  const stats = cfgQ.data?.data?.stats;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="p-5 rounded-2xl bg-surface/70 flex items-center justify-between gap-4 lg:col-span-2">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-full bg-brand-tint flex items-center justify-center shrink-0">
              <ShieldCheck className="w-5 h-5 text-brand" />
            </div>
            <div>
              <h3 className="text-base font-bold text-ink">
                Home Promotional Sparks
              </h3>
              <p className="text-xs text-ink-secondary">
                {isEnabled
                  ? "Live: users earn capped Sparks on quality posts, likes, and comments."
                  : "Paused: Home promotional Sparks rewards are currently off."}
              </p>
            </div>
          </div>

          <button
            type="button"
            disabled={toggleMut.isPending}
            onClick={() => toggleMut.mutate(!isEnabled)}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-full text-xs font-bold transition-colors ${
              isEnabled
                ? "bg-brand text-white"
                : "bg-canvas text-ink"
            }`}
          >
            <Power className="w-3.5 h-3.5" />
            {toggleMut.isPending
              ? "Updating..."
              : isEnabled
                ? "Turn Off Promo"
                : "Enable Promo"}
          </button>
        </div>

        <div className="p-5 rounded-2xl bg-surface/70 flex items-center justify-between gap-4">
          <div>
            <p className="text-xs text-ink-secondary">Today Credited</p>
            <p className="text-xl font-extrabold text-ink tabular-nums">
              {stats?.creditedSparksToday ?? 0} Sparks
            </p>
          </div>
          <div className="text-right">
            <p className="text-xs text-ink-secondary">
              {stats?.creditedEventsToday ?? 0} events
            </p>
            <p className="text-xs font-semibold text-brand tabular-nums">
              {stats?.clawedBackToday ?? 0} clawed back
            </p>
          </div>
        </div>
      </div>

      {msg ? (
        <div className="px-4 py-2.5 rounded-xl bg-surface text-xs font-semibold text-ink">
          {msg}
        </div>
      ) : null}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="p-6 rounded-2xl bg-surface/70 space-y-4">
          <h4 className="text-sm font-bold text-ink">
            Reward Amounts &amp; Daily Caps
          </h4>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
            {[
              {
                label: "Post Sparks",
                val: postCreateRewardSparks,
                set: setPostCreateRewardSparks,
              },
              {
                label: "Max Posts/Day",
                val: maxPostRewardsPerDay,
                set: setMaxPostRewardsPerDay,
              },
              {
                label: "Daily User Cap",
                val: dailyCapSparks,
                set: setDailyCapSparks,
              },
              {
                label: "Comment Giver",
                val: commentAuthorRewardSparks,
                set: setCommentAuthorRewardSparks,
              },
              {
                label: "Comment Author",
                val: commentPostOwnerRewardSparks,
                set: setCommentPostOwnerRewardSparks,
              },
              {
                label: "Max Comments/Day",
                val: maxCommentRewardsPerDay,
                set: setMaxCommentRewardsPerDay,
              },
              {
                label: "Like Author",
                val: likePostOwnerRewardSparks,
                set: setLikePostOwnerRewardSparks,
              },
              {
                label: "Max Likes/Day",
                val: maxLikeRewardsPerDay,
                set: setMaxLikeRewardsPerDay,
              },
              {
                label: "Post Max Lifetime",
                val: maxRewardsPerPostLifetime,
                set: setMaxRewardsPerPostLifetime,
              },
            ].map((f) => (
              <div key={f.label}>
                <label className="block text-[11px] font-semibold text-ink-secondary mb-1">
                  {f.label}
                </label>
                <input
                  type="number"
                  min={0}
                  value={f.val}
                  onChange={(e) => f.set(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-canvas text-xs text-ink tabular-nums outline-none"
                />
              </div>
            ))}
          </div>
        </div>

        <div className="p-6 rounded-2xl bg-surface/70 space-y-4">
          <h4 className="text-sm font-bold text-ink">
            Anti-Cheat &amp; Quality Guards
          </h4>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
            {[
              { label: "Min Post Chars", val: minPostChars, set: setMinPostChars },
              {
                label: "Min Comment Chars",
                val: minCommentChars,
                set: setMinCommentChars,
              },
              {
                label: "Comment Cooldown (s)",
                val: commentCooldownSeconds,
                set: setCommentCooldownSeconds,
              },
              {
                label: "Pair Cap/Day",
                val: maxPairInteractionsDaily,
                set: setMaxPairInteractionsDaily,
              },
              {
                label: "Clawback Window (h)",
                val: clawbackWindowHours,
                set: setClawbackWindowHours,
              },
            ].map((f) => (
              <div key={f.label}>
                <label className="block text-[11px] font-semibold text-ink-secondary mb-1">
                  {f.label}
                </label>
                <input
                  type="number"
                  min={0}
                  value={f.val}
                  onChange={(e) => f.set(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-canvas text-xs text-ink tabular-nums outline-none"
                />
              </div>
            ))}
          </div>

          <label className="flex items-center gap-2 text-xs font-semibold text-ink cursor-pointer pt-1">
            <input
              type="checkbox"
              checked={blockSameDeviceOrIp}
              onChange={(e) => setBlockSameDeviceOrIp(e.target.checked)}
              className="accent-brand"
            />
            Block rewards between accounts sharing same device or IP
          </label>

          <button
            type="button"
            disabled={saveMut.isPending}
            onClick={() => saveMut.mutate()}
            className="px-5 py-2.5 rounded-full bg-brand text-white text-xs font-bold disabled:opacity-50"
          >
            {saveMut.isPending ? "Saving..." : "Save Promo Settings"}
          </button>
        </div>
      </div>
    </div>
  );
}
