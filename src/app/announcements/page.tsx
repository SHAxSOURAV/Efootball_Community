"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Archive,
  BarChart3,
  Edit3,
  Plus,
  RotateCcw,
  Search,
  Send,
  Shield,
  Trash2,
} from "lucide-react";
import { DashboardShell } from "@/components/DashboardShell";
import { AnnouncementAnalyticsModal } from "@/components/announcements/AnnouncementAnalyticsModal";
import { AnnouncementComposerModal } from "@/components/announcements/AnnouncementComposerModal";
import { adminAnnouncementService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";
import { AnnouncementRecord } from "@/types";
import { formatLocalDateTime } from "@/utils/dateTime";

const STATUS_TABS = ["all", "published", "draft", "archived", "deleted"] as const;

export default function AnnouncementsPage() {
  const queryClient = useQueryClient();
  const accessToken = useAdminAuthStore((s) => s.accessToken);
  const [statusTab, setStatusTab] = useState<string>("all");
  const [search, setSearch] = useState("");
  const [composerOpen, setComposerOpen] = useState(false);
  const [editing, setEditing] = useState<AnnouncementRecord | null>(null);
  const [analyticsId, setAnalyticsId] = useState<string | null>(null);
  const [actionErr, setActionErr] = useState<string | null>(null);

  const listQuery = useQuery({
    queryKey: ["admin-announcements", statusTab, search],
    queryFn: () =>
      adminAnnouncementService.list({
        status: statusTab,
        search: search.trim() || undefined,
        page: 1,
        limit: 30,
      }),
    enabled: Boolean(accessToken),
  });

  const killSwitchQuery = useQuery({
    queryKey: ["admin-announcement-kill-switch"],
    queryFn: adminAnnouncementService.getKillSwitch,
    enabled: Boolean(accessToken),
  });

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ["admin-announcements"] });
    void queryClient.invalidateQueries({
      queryKey: ["admin-announcement-detail"],
    });
  };

  const publishMutation = useMutation({
    mutationFn: (id: string) => adminAnnouncementService.publish(id),
    onSuccess: invalidateAll,
    onError: (e: Error) => setActionErr(e.message),
  });

  const archiveMutation = useMutation({
    mutationFn: (id: string) => adminAnnouncementService.archive(id),
    onSuccess: invalidateAll,
    onError: (e: Error) => setActionErr(e.message),
  });

  const restoreMutation = useMutation({
    mutationFn: (id: string) => adminAnnouncementService.restore(id),
    onSuccess: invalidateAll,
    onError: (e: Error) => setActionErr(e.message),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => adminAnnouncementService.softDelete(id),
    onSuccess: invalidateAll,
    onError: (e: Error) => setActionErr(e.message),
  });

  const killSwitchMutation = useMutation({
    mutationFn: (enabled: boolean) =>
      adminAnnouncementService.setKillSwitch({ enabled }),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["admin-announcement-kill-switch"],
      });
    },
    onError: (e: Error) => setActionErr(e.message),
  });

  const blockingEnabled = killSwitchQuery.data?.data?.blockingEnabled ?? true;
  const items = listQuery.data?.data ?? [];

  const formatAudience = (item: AnnouncementRecord) => {
    if (item.audience === "all") return "All users";
    const parts: string[] = [];
    if (item.targetRoles.length) parts.push(item.targetRoles.join(", "));
    if (item.targetAuthIds.length) {
      parts.push(`${item.targetAuthIds.length} users`);
    }
    return parts.join(" · ") || "Custom";
  };

  const statusBadgeClass = (item: AnnouncementRecord) => {
    if (item.isDeleted) return "bg-surface text-ink-secondary";
    if (item.status === "published") return "bg-teal-bg text-teal-text";
    return "bg-surface text-ink-secondary";
  };

  return (
    <DashboardShell>
      <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
        <h1 className="text-2xl lg:text-3xl font-extrabold tracking-tight text-ink">
          Announcements
        </h1>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            disabled={killSwitchMutation.isPending}
            onClick={() => killSwitchMutation.mutate(!blockingEnabled)}
            className={`inline-flex items-center gap-1.5 px-3.5 h-9 rounded-full text-xs font-semibold transition ${
              blockingEnabled
                ? "bg-surface text-ink hover:bg-surface/80"
                : "bg-brand-tint text-brand"
            }`}
            title="Toggle critical blocking gate"
          >
            <Shield className="w-3.5 h-3.5" strokeWidth={1.75} />
            Gate: {blockingEnabled ? "On" : "Off"}
          </button>

          <button
            type="button"
            onClick={() => {
              setEditing(null);
              setComposerOpen(true);
            }}
            className="inline-flex items-center gap-1.5 px-4 h-9 rounded-full bg-brand hover:bg-brand-hover text-white text-xs font-semibold transition"
          >
            <Plus className="w-3.5 h-3.5" strokeWidth={2} />
            New Notice
          </button>
        </div>
      </div>

      <div className="rounded-3xl bg-surface p-4 lg:p-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <div className="flex flex-wrap gap-1 bg-canvas p-1 rounded-full">
            {STATUS_TABS.map((tab) => (
              <button
                key={tab}
                type="button"
                onClick={() => setStatusTab(tab)}
                className={`px-3.5 py-1.5 rounded-full text-xs font-semibold capitalize transition ${
                  statusTab === tab
                    ? "bg-brand text-white"
                    : "text-ink-secondary hover:text-ink"
                }`}
              >
                {tab}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-2 bg-canvas rounded-full px-3.5 h-9 w-full sm:w-60">
            <Search
              className="w-3.5 h-3.5 text-ink-secondary shrink-0"
              strokeWidth={1.75}
            />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search notices..."
              className="bg-transparent text-xs text-ink placeholder:text-ink-secondary outline-none w-full"
            />
          </div>
        </div>

        {actionErr ? (
          <div className="mb-3 rounded-2xl bg-brand-tint px-4 py-2.5 text-xs font-semibold text-brand">
            {actionErr}
          </div>
        ) : null}

        <div className="overflow-x-auto rounded-2xl bg-canvas">
          <table className="w-full text-left text-sm">
            <thead className="text-[11px] font-semibold uppercase tracking-wider text-ink-secondary">
              <tr>
                <th className="px-4 py-3">Notice</th>
                <th className="px-3 py-3">Priority</th>
                <th className="px-3 py-3">Status</th>
                <th className="px-3 py-3">Publish</th>
                <th className="px-3 py-3">Read / Ack</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-surface">
              {listQuery.isLoading ? (
                <tr>
                  <td
                    colSpan={6}
                    className="px-4 py-8 text-center text-xs text-ink-secondary"
                  >
                    Loading notices...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td
                    colSpan={6}
                    className="px-4 py-8 text-center text-xs text-ink-secondary"
                  >
                    No notices found.
                  </td>
                </tr>
              ) : (
                items.map((item) => (
                  <tr
                    key={item._id}
                    className="hover:bg-surface/40 transition-colors"
                  >
                    <td className="px-4 py-3 align-middle max-w-xs">
                      <div className="font-semibold text-sm text-ink truncate">
                        {item.title}
                      </div>
                      <div className="text-xs text-ink-secondary truncate mt-0.5">
                        <span className="capitalize">{item.type}</span>
                        {" · "}
                        <span className="tabular-nums">v{item.version}</span>
                        {" · "}
                        {formatAudience(item)}
                        {item.requires_ack ? " · Ack" : ""}
                      </div>
                    </td>

                    <td className="px-3 py-3 align-middle">
                      {item.priority === "critical" ? (
                        <span className="inline-block px-2.5 py-0.5 rounded-full bg-brand-tint text-brand text-[11px] font-semibold capitalize">
                          {item.priority}
                        </span>
                      ) : (
                        <span className="text-xs font-medium text-ink-secondary capitalize">
                          {item.priority}
                        </span>
                      )}
                    </td>

                    <td className="px-3 py-3 align-middle">
                      <span
                        className={`inline-block px-2.5 py-0.5 rounded-full text-[11px] font-semibold capitalize ${statusBadgeClass(
                          item
                        )}`}
                      >
                        {item.isDeleted ? "deleted" : item.status}
                      </span>
                    </td>

                    <td className="px-3 py-3 align-middle text-xs text-ink-secondary whitespace-nowrap tabular-nums">
                      {formatLocalDateTime(item.publish_at)}
                    </td>

                    <td className="px-3 py-3 align-middle whitespace-nowrap">
                      <div className="text-xs font-semibold text-ink tabular-nums">
                        {item.analytics.readCount} /{" "}
                        {item.analytics.estimatedAudience}
                      </div>
                      <div className="text-[11px] text-ink-secondary tabular-nums">
                        {item.requires_ack
                          ? `${item.analytics.ackCount} acked`
                          : "Read only"}
                      </div>
                    </td>

                    <td className="px-4 py-3 align-middle text-right">
                      <div className="inline-flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => setAnalyticsId(item._id)}
                          className="p-2 rounded-full bg-surface hover:bg-surface/70 text-ink-secondary hover:text-ink transition"
                          title="Stats and reminders"
                        >
                          <BarChart3 className="w-3.5 h-3.5" strokeWidth={1.75} />
                        </button>

                        {!item.isDeleted ? (
                          <button
                            type="button"
                            onClick={() => {
                              setEditing(item);
                              setComposerOpen(true);
                            }}
                            className="p-2 rounded-full bg-surface hover:bg-surface/70 text-ink-secondary hover:text-ink transition"
                            title="Edit"
                          >
                            <Edit3 className="w-3.5 h-3.5" strokeWidth={1.75} />
                          </button>
                        ) : null}

                        {item.status === "draft" && !item.isDeleted ? (
                          <button
                            type="button"
                            onClick={() => publishMutation.mutate(item._id)}
                            className="p-2 rounded-full bg-teal-bg text-teal-text transition"
                            title="Publish"
                          >
                            <Send className="w-3.5 h-3.5" strokeWidth={1.75} />
                          </button>
                        ) : null}

                        {item.status === "published" && !item.isDeleted ? (
                          <button
                            type="button"
                            onClick={() => archiveMutation.mutate(item._id)}
                            className="p-2 rounded-full bg-surface hover:bg-surface/70 text-ink-secondary hover:text-ink transition"
                            title="Archive"
                          >
                            <Archive className="w-3.5 h-3.5" strokeWidth={1.75} />
                          </button>
                        ) : null}

                        {item.isDeleted || item.status === "archived" ? (
                          <button
                            type="button"
                            onClick={() => restoreMutation.mutate(item._id)}
                            className="p-2 rounded-full bg-surface hover:bg-surface/70 text-ink-secondary hover:text-ink transition"
                            title="Restore"
                          >
                            <RotateCcw className="w-3.5 h-3.5" strokeWidth={1.75} />
                          </button>
                        ) : null}

                        {!item.isDeleted ? (
                          <button
                            type="button"
                            onClick={() => deleteMutation.mutate(item._id)}
                            className="p-2 rounded-full bg-surface hover:bg-brand-tint text-ink-secondary hover:text-brand transition"
                            title="Delete"
                          >
                            <Trash2 className="w-3.5 h-3.5" strokeWidth={1.75} />
                          </button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      <AnnouncementComposerModal
        open={composerOpen}
        editing={editing}
        onClose={() => setComposerOpen(false)}
        onSaved={invalidateAll}
      />

      <AnnouncementAnalyticsModal
        announcementId={analyticsId}
        onClose={() => setAnalyticsId(null)}
      />
    </DashboardShell>
  );
}
