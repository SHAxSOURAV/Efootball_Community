"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  CreditCard,
  MessageSquare,
  Newspaper,
  RefreshCw,
  Users,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { DashboardShell } from "@/components/DashboardShell";
import { adminStatsService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";

export default function OverviewPage() {
  const accessToken = useAdminAuthStore((s) => s.accessToken);
  const [refreshNonce, setRefreshNonce] = useState(0);

  const overviewQuery = useQuery({
    queryKey: ["admin-overview", refreshNonce],
    queryFn: () => adminStatsService.getOverview(refreshNonce > 0),
    enabled: Boolean(accessToken),
  });

  const chartsQuery = useQuery({
    queryKey: ["admin-charts", refreshNonce],
    queryFn: () => adminStatsService.getCharts(undefined, refreshNonce > 0),
    enabled: Boolean(accessToken),
  });

  const breakdownsQuery = useQuery({
    queryKey: ["admin-breakdowns", refreshNonce],
    queryFn: () => adminStatsService.getBreakdowns(refreshNonce > 0),
    enabled: Boolean(accessToken),
  });

  const healthQuery = useQuery({
    queryKey: ["backend-health"],
    queryFn: adminStatsService.getHealth,
    enabled: Boolean(accessToken),
  });

  const overview = overviewQuery.data?.data;
  const charts = chartsQuery.data?.data;
  const breakdowns = breakdownsQuery.data?.data;
  const health = healthQuery.data;

  const isLoading = overviewQuery.isLoading || chartsQuery.isLoading;

  const kpis = [
    {
      label: "Total Users",
      value: overview?.users.total ?? 0,
      sub: `${overview?.users.active ?? 0} active • +${overview?.users.newToday ?? 0} today`,
      icon: Users,
      accent: "bg-brand-tint text-brand",
    },
    {
      label: "Active Subscriptions",
      value: overview?.subscriptions.active ?? 0,
      sub: `${overview?.subscriptions.churnRatePercent ?? 0}% churn rate`,
      icon: CreditCard,
      accent: "bg-surface text-ink",
    },
    {
      label: "Messages Today",
      value: overview?.engagement.messagesToday ?? 0,
      sub: `${overview?.engagement.totalMessages ?? 0} total messages`,
      icon: Activity,
      accent: "bg-surface text-ink",
    },
    {
      label: "Community Posts",
      value: overview?.posts?.total ?? 0,
      sub: `${overview?.posts?.today ?? 0} today • ${
        overview?.posts?.reported ?? 0
      } reported`,
      icon: Newspaper,
      accent: "bg-surface text-ink",
    },
    {
      label: "Support Queue",
      value:
        (overview?.supportAndQuality.pendingFeedbacks ?? 0) +
        (overview?.supportAndQuality.unrepliedInquiries ?? 0),
      sub: `${overview?.supportAndQuality.pendingFeedbacks ?? 0} pending feedbacks`,
      icon: MessageSquare,
      accent: "bg-surface text-ink",
    },
  ];

  return (
    <DashboardShell>
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 mb-6">
        <h1 className="text-2xl lg:text-3xl font-extrabold tracking-tight text-ink">
          Overview
        </h1>

        <button
          type="button"
          onClick={() => setRefreshNonce((n) => n + 1)}
          disabled={overviewQuery.isFetching}
          className="inline-flex items-center gap-2 px-5 h-11 rounded-full bg-surface hover:bg-brand-tint text-ink hover:text-brand text-sm font-semibold transition self-start"
        >
          <RefreshCw
            className={`w-4 h-4 ${overviewQuery.isFetching ? "animate-spin" : ""}`}
            strokeWidth={1.75}
          />
          Refresh Live Stats
        </button>
      </div>

      {overviewQuery.isError ? (
        <div className="rounded-2xl bg-brand-tint px-5 py-4 text-sm font-semibold text-brand mb-6">
          {(overviewQuery.error as Error)?.message ||
            "Failed to load overview statistics."}
        </div>
      ) : null}

      {/* Top KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-5 mb-8">
        {kpis.map((card) => {
          const Icon = card.icon;
          return (
            <div
              key={card.label}
              className="rounded-3xl bg-surface p-6 flex flex-col justify-between"
            >
              <div className="flex items-center justify-between mb-5">
                <span className="text-xs font-semibold uppercase tracking-wider text-ink-secondary">
                  {card.label}
                </span>
                <div
                  className={`w-10 h-10 rounded-full flex items-center justify-center ${card.accent}`}
                >
                  <Icon className="w-[18px] h-[18px]" strokeWidth={1.75} />
                </div>
              </div>
              <div className="text-3xl font-extrabold text-ink tabular-nums">
                {isLoading ? "—" : card.value.toLocaleString()}
              </div>
              <div className="text-xs font-medium text-ink-secondary mt-2 tabular-nums">
                {card.sub}
              </div>
            </div>
          );
        })}
      </div>

      {/* Growth Chart & Infrastructure Health */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6 mb-8">
        <div className="xl:col-span-2 rounded-3xl bg-surface p-6">
          <div className="flex items-center justify-between mb-6">
            <div>
              <h2 className="text-lg font-bold text-ink">
                Monthly Growth ({charts?.year ?? new Date().getFullYear()})
              </h2>
              <p className="text-xs text-ink-secondary mt-0.5">
                New user registrations vs subscriptions per month
              </p>
            </div>
            <div className="flex items-center gap-4 text-xs font-semibold">
              <span className="inline-flex items-center gap-1.5 text-ink">
                <span className="w-2.5 h-2.5 rounded-full bg-brand" /> Users
              </span>
              <span className="inline-flex items-center gap-1.5 text-ink-secondary">
                <span className="w-2.5 h-2.5 rounded-full bg-ink" /> Subs
              </span>
            </div>
          </div>

          <div className="h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={charts?.monthlyGrowth ?? []} barGap={4}>
                <CartesianGrid
                  strokeDasharray="3 3"
                  vertical={false}
                  stroke="#E5E7EB"
                />
                <XAxis
                  dataKey="month"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: "#63666B", fontSize: 12 }}
                />
                <YAxis
                  allowDecimals={false}
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: "#63666B", fontSize: 12 }}
                />
                <Tooltip
                  cursor={{ fill: "rgba(17, 17, 17, 0.04)" }}
                  contentStyle={{
                    borderRadius: 16,
                    border: "none",
                    boxShadow: "0 10px 25px rgba(17,17,17,0.08)",
                  }}
                />
                <Bar
                  dataKey="users"
                  name="Users"
                  fill="#D32F3F"
                  radius={[8, 8, 0, 0]}
                />
                <Bar
                  dataKey="subscriptions"
                  name="Subscriptions"
                  fill="#111111"
                  radius={[8, 8, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Health & Quality Card */}
        <div className="rounded-3xl bg-surface p-6 flex flex-col justify-between space-y-6">
          <div>
            <h2 className="text-lg font-bold text-ink mb-4">
              System &amp; Quality
            </h2>

            <div className="space-y-3">
              <div className="rounded-2xl bg-canvas p-4 flex items-center justify-between">
                <div>
                  <div className="text-xs font-semibold text-ink-secondary">
                    MongoDB Cluster
                  </div>
                  <div className="text-sm font-bold text-ink tabular-nums mt-0.5">
                    {health?.components?.database?.latency_ms ?? "—"} ms
                  </div>
                </div>
                <span className="px-3 py-1 rounded-full bg-teal-bg text-teal-text text-xs font-semibold">
                  {health?.components?.database?.status ?? "unknown"}
                </span>
              </div>

              <div className="rounded-2xl bg-canvas p-4 flex items-center justify-between">
                <div>
                  <div className="text-xs font-semibold text-ink-secondary">
                    Redis Cache
                  </div>
                  <div className="text-sm font-bold text-ink tabular-nums mt-0.5">
                    {health?.components?.redis?.latency_ms ?? "—"} ms
                  </div>
                </div>
                <span className="px-3 py-1 rounded-full bg-teal-bg text-teal-text text-xs font-semibold">
                  {health?.components?.redis?.status ?? "unknown"}
                </span>
              </div>
            </div>
          </div>

          <div className="text-xs text-ink-muted tabular-nums">
            Blocked accounts: {overview?.users.blocked ?? 0} • Verified:{" "}
            {overview?.users.verified ?? 0}
          </div>
        </div>
      </div>

      {/* Breakdowns Row */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="rounded-3xl bg-surface p-6">
          <h3 className="text-base font-bold text-ink mb-4">Users by Role</h3>
          <div className="space-y-3">
            {(breakdowns?.usersByRole ?? []).map((item) => (
              <div
                key={item.role}
                className="rounded-2xl bg-canvas px-4 py-3 flex items-center justify-between"
              >
                <span className="text-sm font-semibold text-ink">
                  {item.role}
                </span>
                <span className="px-3 py-1 rounded-full bg-surface text-xs font-bold text-ink tabular-nums">
                  {item.count.toLocaleString()}
                </span>
              </div>
            ))}
            {(breakdowns?.usersByRole ?? []).length === 0 ? (
              <p className="text-xs text-ink-secondary">No role data yet.</p>
            ) : null}
          </div>
        </div>

        <div className="rounded-3xl bg-surface p-6">
          <h3 className="text-base font-bold text-ink mb-4">
            Authentication Providers
          </h3>
          <div className="space-y-3">
            {(breakdowns?.usersByAuthProvider ?? []).map((item) => (
              <div
                key={item.provider}
                className="rounded-2xl bg-canvas px-4 py-3 flex items-center justify-between"
              >
                <span className="text-sm font-semibold text-ink">
                  {item.provider.replace("_", " ")}
                </span>
                <span className="px-3 py-1 rounded-full bg-surface text-xs font-bold text-ink tabular-nums">
                  {item.count.toLocaleString()}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </DashboardShell>
  );
}
