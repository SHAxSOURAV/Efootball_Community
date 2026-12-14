"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, X } from "lucide-react";
import { adminAnnouncementService } from "@/services/admin_api";
import { formatLocalDateTime } from "@/utils/dateTime";

interface Props {
  announcementId: string | null;
  onClose: () => void;
}

export function AnnouncementAnalyticsModal({ announcementId, onClose }: Props) {
  const queryClient = useQueryClient();
  const [stateFilter, setStateFilter] = useState<string>("all");
  const [page, setPage] = useState(1);
  const [selectedVersion, setSelectedVersion] = useState<number | undefined>(
    undefined
  );
  const [reminderMsg, setReminderMsg] = useState<string | null>(null);
  const [reminderErr, setReminderErr] = useState<string | null>(null);

  const detailQuery = useQuery({
    queryKey: ["admin-announcement-detail", announcementId],
    queryFn: () => adminAnnouncementService.getDetail(announcementId!),
    enabled: Boolean(announcementId),
  });

  const detail = detailQuery.data?.data;
  const activeVersion = selectedVersion ?? detail?.version ?? 1;

  const acksQuery = useQuery({
    queryKey: [
      "admin-announcement-acks",
      announcementId,
      activeVersion,
      stateFilter,
      page,
    ],
    queryFn: () =>
      adminAnnouncementService.getAcknowledgements(announcementId!, {
        version: activeVersion,
        state: stateFilter === "all" ? undefined : stateFilter,
        page,
        limit: 15,
      }),
    enabled: Boolean(announcementId && detail),
  });

  const remindMutation = useMutation({
    mutationFn: () => adminAnnouncementService.sendReminder(announcementId!),
    onSuccess: (res) => {
      setReminderErr(null);
      setReminderMsg(
        `Reminder queued (${Math.round(
          (res.data?.cooldownSeconds ?? 900) / 60
        )}m cooldown).`
      );
      queryClient.invalidateQueries({
        queryKey: ["admin-announcement-detail", announcementId],
      });
    },
    onError: (err: Error) => {
      setReminderMsg(null);
      setReminderErr(err.message || "Failed to queue reminder.");
    },
  });

  if (!announcementId) return null;

  const analytics = detail?.analytics;
  const versions = detail?.versions ?? [];
  const ackRows = acksQuery.data?.data ?? [];

  return (
    <div className="fixed inset-0 z-50 bg-ink/45 flex items-center justify-center p-4">
      <div className="bg-canvas rounded-3xl w-full max-w-2xl max-h-[90vh] flex flex-col overflow-hidden">
        <div className="flex items-center justify-between px-6 pt-5 pb-3">
          <div className="min-w-0">
            <h2 className="text-lg font-extrabold text-ink truncate">
              {detail?.title ?? "Notice Stats"}
            </h2>
            <p className="text-xs text-ink-secondary capitalize">
              v{detail?.version ?? 1} · {detail?.status ?? "loading"}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-2 rounded-full bg-surface hover:bg-surface/70 text-ink-secondary shrink-0"
            aria-label="Close"
          >
            <X className="w-4 h-4" strokeWidth={1.75} />
          </button>
        </div>

        <div className="px-6 py-3 overflow-y-auto space-y-4">
          {analytics ? (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              <div className="rounded-2xl bg-surface p-3.5">
                <div className="text-xs font-medium text-ink-secondary">
                  Target
                </div>
                <div className="text-xl font-extrabold text-ink mt-0.5 tabular-nums">
                  {analytics.estimatedAudience}
                </div>
              </div>
              <div className="rounded-2xl bg-surface p-3.5">
                <div className="text-xs font-medium text-ink-secondary">
                  Read
                </div>
                <div className="text-xl font-extrabold text-ink mt-0.5 tabular-nums">
                  {analytics.readCount}
                </div>
              </div>
              <div className="rounded-2xl bg-surface p-3.5">
                <div className="text-xs font-medium text-ink-secondary">
                  Acked
                </div>
                <div className="text-xl font-extrabold text-teal-text mt-0.5 tabular-nums">
                  {analytics.ackCount}
                </div>
              </div>
              <div className="rounded-2xl bg-surface p-3.5">
                <div className="text-xs font-medium text-ink-secondary">
                  Pending
                </div>
                <div className="text-xl font-extrabold text-ink mt-0.5 tabular-nums">
                  {analytics.pendingCount}
                </div>
              </div>
            </div>
          ) : null}

          {detail?.status === "published" ? (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-surface px-4 py-3">
              <div className="text-xs text-ink-secondary">
                Last reminder:{" "}
                <span className="font-semibold text-ink">
                  {detail.last_reminder_at
                    ? formatLocalDateTime(detail.last_reminder_at)
                    : "None"}
                </span>
              </div>
              <button
                type="button"
                disabled={remindMutation.isPending}
                onClick={() => remindMutation.mutate()}
                className="inline-flex items-center gap-1.5 px-4 h-8 rounded-full bg-brand hover:bg-brand-hover text-white text-xs font-semibold disabled:opacity-60"
              >
                <BellRing className="w-3.5 h-3.5" strokeWidth={1.75} />
                {remindMutation.isPending ? "Sending..." : "Send Reminder"}
              </button>
            </div>
          ) : null}

          {reminderMsg ? (
            <div className="rounded-2xl bg-teal-bg px-4 py-2.5 text-xs font-semibold text-teal-text">
              {reminderMsg}
            </div>
          ) : null}
          {reminderErr ? (
            <div className="rounded-2xl bg-brand-tint px-4 py-2.5 text-xs font-semibold text-brand">
              {reminderErr}
            </div>
          ) : null}

          {versions.length > 0 ? (
            <div className="rounded-2xl bg-surface p-3.5 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-ink">Versions</span>
                <div className="flex flex-wrap gap-1.5">
                  {versions.map((v) => (
                    <button
                      key={v._id}
                      type="button"
                      onClick={() => {
                        setSelectedVersion(v.version);
                        setPage(1);
                      }}
                      className={`px-2.5 py-1 rounded-full text-xs font-semibold tabular-nums ${
                        activeVersion === v.version
                          ? "bg-ink text-white"
                          : "bg-canvas text-ink-secondary"
                      }`}
                    >
                      v{v.version}
                    </button>
                  ))}
                </div>
              </div>
              {(() => {
                const snap = versions.find((v) => v.version === activeVersion);
                if (!snap) return null;
                return (
                  <div className="rounded-xl bg-canvas p-3 text-xs space-y-1">
                    <div className="font-semibold text-ink">{snap.title}</div>
                    <div className="text-ink-secondary whitespace-pre-wrap">
                      {snap.content}
                    </div>
                    <div className="text-[11px] font-mono text-ink-secondary pt-1">
                      {snap.content_hash.slice(0, 16)} ·{" "}
                      {snap.change_note || "Published"}
                    </div>
                  </div>
                );
              })()}
            </div>
          ) : null}

          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs font-semibold text-ink">
                User Logs (v{activeVersion})
              </div>
              <div className="flex gap-1">
                {[
                  { id: "all", label: "All" },
                  { id: "acked", label: "Acked" },
                  { id: "read_only", label: "Read" },
                ].map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => {
                      setStateFilter(tab.id);
                      setPage(1);
                    }}
                    className={`px-3 py-1 rounded-full text-xs font-semibold ${
                      stateFilter === tab.id
                        ? "bg-ink text-white"
                        : "bg-surface text-ink-secondary"
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="rounded-2xl bg-surface divide-y divide-canvas overflow-hidden">
              {ackRows.length === 0 ? (
                <div className="p-4 text-xs text-ink-secondary">
                  No records yet.
                </div>
              ) : (
                ackRows.map((row) => (
                  <div
                    key={row._id}
                    className="px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs"
                  >
                    <div>
                      <div className="font-semibold text-ink">
                        {row.user?.name || row.auth_id}
                      </div>
                      <div className="text-[11px] text-ink-secondary">
                        {row.user?.email || "User"}
                        {row.user?.role ? ` · ${row.user.role}` : ""}
                        {row.ip_address ? ` · ${row.ip_address}` : ""}
                      </div>
                    </div>
                    <div className="text-right text-[11px] tabular-nums">
                      {row.acknowledged_at ? (
                        <span className="px-2.5 py-0.5 rounded-full bg-teal-bg text-teal-text font-semibold">
                          Acked {formatLocalDateTime(row.acknowledged_at)}
                        </span>
                      ) : row.read_at ? (
                        <span className="px-2.5 py-0.5 rounded-full bg-canvas text-ink-secondary font-semibold">
                          Read {formatLocalDateTime(row.read_at)}
                        </span>
                      ) : null}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
