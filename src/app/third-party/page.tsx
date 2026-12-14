"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  Bell,
  ChevronDown,
  ChevronUp,
  Cloud,
  Cpu,
  Database,
  HardDrive,
  KeyRound,
  Mail,
  MemoryStick,
  RefreshCw,
  Server,
  Zap,
} from "lucide-react";
import { DashboardShell } from "@/components/DashboardShell";
import { adminInfraService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";
import type { InfraHealthLevel, ThirdPartyQuotaProvider } from "@/types";
import { formatLocalDateTime } from "@/utils/dateTime";

function formatBytes(bytes?: number | null): string {
  const val = Number(bytes || 0);
  if (val <= 0) return "0 B";
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let idx = 0;
  let num = val;
  while (num >= 1024 && idx < units.length - 1) {
    num /= 1024;
    idx += 1;
  }
  return `${num >= 100 ? num.toFixed(0) : num.toFixed(num >= 10 ? 1 : 2)} ${units[idx]}`;
}

function formatDuration(seconds?: number | null): string {
  if (seconds == null || seconds < 0) return "—";
  const d = Math.floor(seconds / 86400);
  const h = Math.floor((seconds % 86400) / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (d > 0) return `${d}d ${h}h ${m}m`;
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}

function statusBadgeStyle(status: InfraHealthLevel): string {
  switch (status) {
    case "healthy":
      return "bg-emerald-50 text-emerald-700 border border-emerald-200";
    case "warning":
      return "bg-amber-50 text-amber-800 border border-amber-200";
    case "critical":
    case "error":
      return "bg-brand-tint text-brand border border-brand/20";
    default:
      return "bg-surface text-ink-secondary border border-ink/10";
  }
}

function barColorClass(usedPercent?: number, status?: InfraHealthLevel): string {
  if (status === "critical" || (usedPercent ?? 0) >= 90) return "bg-brand";
  if (status === "warning" || (usedPercent ?? 0) >= 75) return "bg-amber-500";
  return "bg-emerald-500";
}

function ProviderIcon({ providerKey }: { providerKey: string }) {
  const cls = "w-4 h-4 text-ink shrink-0";
  switch (providerKey) {
    case "mongodb":
      return <Database className={cls} />;
    case "redis":
      return <Zap className={cls} />;
    case "r2_s3":
    case "cloudinary":
      return <Cloud className={cls} />;
    case "onesignal":
      return <Bell className={cls} />;
    case "smtp":
      return <Mail className={cls} />;
    case "google_oauth":
      return <KeyRound className={cls} />;
    default:
      return <Server className={cls} />;
  }
}

function renderProviderSummary(provider: ThirdPartyQuotaProvider) {
  if (provider.status === "error") {
    return (
      <p className="text-xs text-brand font-medium">
        Probe error: {provider.error || "Service unavailable"}
      </p>
    );
  }

  const hasBytes =
    typeof provider.usedBytes === "number" &&
    typeof provider.limitBytes === "number" &&
    provider.limitBytes > 0;
  const hasValues =
    typeof provider.usedValue === "number" &&
    typeof provider.limitValue === "number" &&
    provider.limitValue > 0;
  const pct = provider.usedPercent ?? 0;
  const freePct = provider.freePercent ?? Math.max(0, 100 - pct);

  if (!hasBytes && !hasValues) {
    return (
      <div className="rounded-2xl bg-canvas px-3.5 py-2.5 flex items-center justify-between text-xs">
        <span className="text-ink-secondary font-medium">Quota Status</span>
        <span className="font-bold text-emerald-700">100% Free Tier Available</span>
      </div>
    );
  }

  const usedLabel = hasBytes
    ? formatBytes(provider.usedBytes)
    : `${provider.usedValue} ${provider.unit || ""}`.trim();
  const limitLabel = hasBytes
    ? formatBytes(provider.limitBytes)
    : `${provider.limitValue} ${provider.unit || ""}`.trim();
  const freeLabel = hasBytes
    ? formatBytes(provider.freeBytes)
    : `${provider.freeValue} ${provider.unit || ""}`.trim();

  return (
    <div className="space-y-2">
      <div className="flex items-baseline justify-between text-xs">
        <span className="font-bold text-ink tabular-nums">
          {usedLabel} <span className="font-normal text-ink-secondary">/ {limitLabel}</span>
        </span>
        <span className="font-extrabold text-ink tabular-nums">{pct.toFixed(1)}% used</span>
      </div>

      <div className="w-full h-2 rounded-full bg-canvas overflow-hidden">
        <div
          className={`h-full rounded-full transition-all ${barColorClass(pct, provider.status)}`}
          style={{ width: `${Math.min(100, Math.max(2, pct))}%` }}
        />
      </div>

      <div className="flex items-center justify-between text-[11px] text-ink-secondary tabular-nums">
        <span>Free left: <strong className="text-ink">{freeLabel}</strong></span>
        <span>{freePct.toFixed(1)}% free</span>
      </div>
    </div>
  );
}

function renderDetailChips(provider: ThirdPartyQuotaProvider) {
  const d = provider.details;
  if (!d) return null;

  const entries: Array<{ label: string; value: string }> = [];
  if (provider.key === "mongodb") {
    if (d.collections != null) entries.push({ label: "Collections", value: String(d.collections) });
    if (d.objects != null) entries.push({ label: "Docs", value: Number(d.objects).toLocaleString() });
    if (d.indexBytes != null) entries.push({ label: "Indexes", value: formatBytes(Number(d.indexBytes)) });
  } else if (provider.key === "redis") {
    if (d.keysCount != null) entries.push({ label: "Keys", value: Number(d.keysCount).toLocaleString() });
    if (d.hitRatePercent != null) entries.push({ label: "Hit Rate", value: `${d.hitRatePercent}%` });
    if (d.totalCommandsProcessed != null) {
      entries.push({
        label: "Cmds",
        value: `${Number(d.totalCommandsProcessed).toLocaleString()} / 500k mo`,
      });
    }
  } else if (provider.key === "r2_s3") {
    if (d.bucket) entries.push({ label: "Bucket", value: String(d.bucket) });
    if (d.objectCount != null) {
      entries.push({
        label: "Objects",
        value: `${Number(d.objectCount).toLocaleString()}${d.truncated ? "+" : ""}`,
      });
    }
  } else if (provider.key === "cloudinary") {
    if (d.storageUsedBytes != null) entries.push({ label: "Storage", value: formatBytes(Number(d.storageUsedBytes)) });
    if (d.bandwidthUsedBytes != null) entries.push({ label: "Bandwidth", value: formatBytes(Number(d.bandwidthUsedBytes)) });
    if (d.resources != null) entries.push({ label: "Assets", value: Number(d.resources).toLocaleString() });
  } else if (provider.key === "onesignal") {
    if (d.totalSubscribers != null) entries.push({ label: "Subscribers", value: Number(d.totalSubscribers).toLocaleString() });
    if (d.messageableDevices != null) entries.push({ label: "Reachable", value: Number(d.messageableDevices).toLocaleString() });
  } else if (provider.key === "smtp") {
    if (d.senderMasked) entries.push({ label: "Sender", value: String(d.senderMasked) });
    if (d.port != null) entries.push({ label: "Port", value: String(d.port) });
  } else if (d.note) {
    entries.push({ label: "Status", value: String(d.note) });
  }

  if (entries.length === 0) return null;

  return (
    <div className="flex flex-wrap gap-1.5 pt-1">
      {entries.map((entry) => (
        <span
          key={entry.label}
          className="px-2.5 py-1 rounded-full bg-canvas text-[11px] font-semibold text-ink-secondary tabular-nums"
        >
          {entry.label}: <span className="text-ink">{entry.value}</span>
        </span>
      ))}
    </div>
  );
}

export default function ThirdPartyHealthPage() {
  const accessToken = useAdminAuthStore((s) => s.accessToken);
  const [refreshingManual, setRefreshingManual] = useState(false);
  const [showInactive, setShowInactive] = useState(false);

  const healthQuery = useQuery({
    queryKey: ["admin-infra-health"],
    queryFn: () => adminInfraService.getHealth(false),
    enabled: Boolean(accessToken),
    refetchInterval: 60_000,
  });

  const handleForceRefresh = async () => {
    setRefreshingManual(true);
    try {
      await adminInfraService.getHealth(true);
      await healthQuery.refetch();
    } finally {
      setRefreshingManual(false);
    }
  };

  const data = healthQuery.data?.data;
  const ec2 = data?.ec2;
  const providers = data?.providers ?? [];
  const inactiveServices = data?.inactiveServices ?? [];

  const ec2Meters = ec2
    ? [
        {
          id: "cpu",
          label: "CPU Load",
          icon: Cpu,
          pct: ec2.cpu.usedPercent,
          freePct: ec2.cpu.freePercent,
          main: `Load ${ec2.cpu.load1m} / ${ec2.cpu.cores} vCPUs`,
          sub: `5m: ${ec2.cpu.load5m} · 15m: ${ec2.cpu.load15m}`,
        },
        {
          id: "ram",
          label: "RAM Memory",
          icon: MemoryStick,
          pct: ec2.memory.usedPercent,
          freePct: ec2.memory.freePercent,
          main:
            ec2.memory.totalBytes > 0
              ? `${formatBytes(ec2.memory.usedBytes)} / ${formatBytes(ec2.memory.totalBytes)}`
              : "N/A on local Windows",
          sub:
            ec2.memory.totalBytes > 0
              ? `Free: ${formatBytes(ec2.memory.availableBytes)} (${ec2.memory.freePercent.toFixed(1)}%)`
              : `Process RSS: ${formatBytes(ec2.process.rssBytes)}`,
        },
        {
          id: "swap",
          label: "Swap",
          icon: Activity,
          pct: ec2.swap.usedPercent,
          freePct: Math.max(0, 100 - ec2.swap.usedPercent),
          main:
            ec2.swap.totalBytes > 0
              ? `${formatBytes(ec2.swap.usedBytes)} / ${formatBytes(ec2.swap.totalBytes)}`
              : "No Swap",
          sub:
            ec2.swap.totalBytes > 0
              ? `Free: ${formatBytes(ec2.swap.freeBytes)}`
              : "Swap disabled",
        },
        {
          id: "disk",
          label: "Root EBS Disk",
          icon: HardDrive,
          pct: ec2.disk.usedPercent,
          freePct: ec2.disk.freePercent,
          main: `${formatBytes(ec2.disk.usedBytes)} / ${formatBytes(ec2.disk.totalBytes)}`,
          sub: `Free: ${formatBytes(ec2.disk.freeBytes)} (${ec2.disk.freePercent.toFixed(1)}%)`,
        },
      ]
    : [];

  return (
    <DashboardShell>
      <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
        <div>
          <h1 className="text-2xl font-extrabold tracking-tight text-ink">
            Infra &amp; APIs
          </h1>
          <p className="text-xs text-ink-secondary mt-0.5">
            Live EC2 system health and third-party service usage vs free-tier limits
          </p>
        </div>

        <button
          type="button"
          onClick={handleForceRefresh}
          disabled={refreshingManual || healthQuery.isFetching}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-surface text-xs font-bold text-ink hover:bg-surface/80 disabled:opacity-50"
        >
          <RefreshCw
            className={`w-3.5 h-3.5 ${
              refreshingManual || healthQuery.isFetching ? "animate-spin" : ""
            }`}
          />
          {refreshingManual ? "Refreshing..." : "Force Refresh"}
        </button>
      </div>
      {healthQuery.isLoading && !data ? (
        <div className="rounded-3xl bg-surface/70 p-10 text-center text-sm text-ink-secondary">
          Collecting live EC2 metrics and checking third-party quotas...
        </div>
      ) : healthQuery.isError ? (
        <div className="rounded-3xl bg-brand-tint p-6 text-sm font-semibold text-brand">
          Failed to load infrastructure health telemetry.
        </div>
      ) : (
        <div className="space-y-6">
          {/* Top Priority: Live EC2 Server Health */}
          {ec2 ? (
            <section className="rounded-3xl bg-surface/80 p-6 space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-2xl bg-canvas flex items-center justify-center">
                    <Server className="w-5 h-5 text-ink" />
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <h2 className="text-base font-extrabold text-ink">
                        EC2 Server Health
                      </h2>
                      <span
                        className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold capitalize ${statusBadgeStyle(
                          ec2.status
                        )}`}
                      >
                        {ec2.status}
                      </span>
                    </div>
                    <p className="text-xs text-ink-secondary">
                      {ec2.hostname} · {ec2.os} ({ec2.arch}) · Uptime{" "}
                      {formatDuration(ec2.uptimeSeconds)} · API RSS{" "}
                      {formatBytes(ec2.process.rssBytes)}
                    </p>
                  </div>
                </div>
                <span className="text-[11px] text-ink-secondary">
                  Host checked: {formatLocalDateTime(ec2.checkedAt)}
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                {ec2Meters.map((m) => {
                  const Icon = m.icon;
                  return (
                    <div
                      key={m.id}
                      className="rounded-2xl bg-canvas p-4 space-y-2.5 border border-ink/5"
                    >
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-2">
                          <Icon className="w-4 h-4 text-ink-secondary" />
                          <span className="text-xs font-bold text-ink">{m.label}</span>
                        </div>
                        <span className="text-xs font-extrabold text-ink tabular-nums">
                          {m.pct.toFixed(1)}%
                        </span>
                      </div>
                      <div className="w-full h-2 rounded-full bg-surface overflow-hidden">
                        <div
                          className={`h-full rounded-full ${barColorClass(m.pct)}`}
                          style={{ width: `${Math.min(100, Math.max(2, m.pct))}%` }}
                        />
                      </div>
                      <div className="space-y-0.5">
                        <p className="text-xs font-bold text-ink tabular-nums">{m.main}</p>
                        <p className="text-[11px] text-ink-secondary tabular-nums">{m.sub}</p>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          ) : null}

          {/* Active Third-Party Services */}
          <section className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-extrabold uppercase tracking-wider text-ink-secondary">
                Active Third-Party Services ({providers.length})
              </h2>
              {data?.cachedAt ? (
                <span className="text-[11px] text-ink-secondary">
                  Quotas cached 5m · Last fetched {formatLocalDateTime(data.cachedAt)}
                </span>
              ) : null}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
              {providers.map((provider) => (
                <div
                  key={provider.key}
                  className="rounded-3xl bg-surface/80 p-5 space-y-3.5 border border-ink/5 flex flex-col justify-between"
                >
                  <div className="space-y-3">
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-2.5 min-w-0">
                        <div className="w-9 h-9 rounded-2xl bg-canvas flex items-center justify-center shrink-0">
                          <ProviderIcon providerKey={provider.key} />
                        </div>
                        <div className="min-w-0">
                          <h3 className="text-sm font-extrabold text-ink truncate">
                            {provider.name}
                          </h3>
                          <p className="text-[11px] text-ink-secondary truncate">
                            {provider.category}
                            {provider.endpoint ? ` · ${provider.endpoint}` : ""}
                          </p>
                        </div>
                      </div>
                      <div className="flex flex-col items-end gap-1 shrink-0">
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-bold capitalize ${statusBadgeStyle(
                            provider.status
                          )}`}
                        >
                          {provider.status}
                        </span>
                        {provider.latencyMs != null ? (
                          <span className="text-[10px] text-ink-muted tabular-nums">
                            {provider.latencyMs} ms
                          </span>
                        ) : null}
                      </div>
                    </div>

                    <p className="text-[11px] font-semibold text-ink-secondary">
                      Plan: <span className="text-ink">{provider.plan}</span>
                    </p>

                    {renderProviderSummary(provider)}
                  </div>

                  {renderDetailChips(provider)}
                </div>
              ))}
            </div>
          </section>

          {/* Compact Collapsible Inactive Strip */}
          {inactiveServices.length > 0 ? (
            <section className="rounded-2xl bg-surface/60 px-4 py-3">
              <button
                type="button"
                onClick={() => setShowInactive((prev) => !prev)}
                className="w-full flex items-center justify-between text-xs font-bold text-ink-secondary hover:text-ink"
              >
                <span>Inactive in .env ({inactiveServices.length})</span>
                {showInactive ? (
                  <ChevronUp className="w-4 h-4" />
                ) : (
                  <ChevronDown className="w-4 h-4" />
                )}
              </button>

              {showInactive ? (
                <div className="mt-3 pt-3 border-t border-ink/5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
                  {inactiveServices.map((item) => (
                    <div
                      key={item.key}
                      className="rounded-xl bg-canvas px-3 py-2 flex items-center justify-between gap-2 text-xs"
                    >
                      <div className="min-w-0">
                        <p className="font-bold text-ink truncate">{item.name}</p>
                        <p className="text-[11px] text-ink-secondary truncate">
                          {item.reason}
                        </p>
                      </div>
                      <span className="px-2 py-0.5 rounded-full bg-surface text-[10px] font-semibold text-ink-muted shrink-0">
                        Disabled
                      </span>
                    </div>
                  ))}
                </div>
              ) : null}
            </section>
          ) : null}
        </div>
      )}
    </DashboardShell>
  );
}
