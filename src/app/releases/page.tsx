"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Edit3, Plus, Power, Smartphone, Trash2 } from "lucide-react";
import { DashboardShell } from "@/components/DashboardShell";
import { ReleaseModal } from "@/components/releases/ReleaseModal";
import { adminReleaseService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";
import { AppReleaseRecord } from "@/types";
import { formatLocalDateTime } from "@/utils/dateTime";

function formatSize(bytes: number): string {
  if (!bytes) return "0 MB";
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function ReleasesPage() {
  const queryClient = useQueryClient();
  const accessToken = useAdminAuthStore((s) => s.accessToken);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<AppReleaseRecord | null>(null);
  const [actionErr, setActionErr] = useState<string | null>(null);

  const listQuery = useQuery({
    queryKey: ["admin-releases"],
    queryFn: () => adminReleaseService.list({ limit: 30 }),
    enabled: Boolean(accessToken),
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["admin-releases"] });
  };

  const toggleMutation = useMutation({
    mutationFn: (item: AppReleaseRecord) =>
      adminReleaseService.update(item._id, { isActive: !item.isActive }),
    onSuccess: () => {
      setActionErr(null);
      invalidate();
    },
    onError: (e: Error) => setActionErr(e.message),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => adminReleaseService.remove(id),
    onSuccess: () => {
      setActionErr(null);
      invalidate();
    },
    onError: (e: Error) => setActionErr(e.message),
  });

  const items = listQuery.data?.data ?? [];
  const activeLatest = items.find((r) => r.isActive);

  return (
    <DashboardShell>
      <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
        <div>
          <h1 className="text-2xl lg:text-3xl font-extrabold tracking-tight text-ink">
            App Releases
          </h1>
          <p className="text-sm text-ink-secondary mt-1">
            Upload APK builds and manage live updates.
          </p>
        </div>

        <button
          type="button"
          onClick={() => {
            setEditing(null);
            setModalOpen(true);
          }}
          className="inline-flex items-center gap-2 px-5 h-11 rounded-full bg-brand hover:bg-brand-hover text-sm font-semibold text-white"
        >
          <Plus className="w-4 h-4" strokeWidth={2} />
          New Release
        </button>
      </div>

      {activeLatest ? (
        <div className="rounded-2xl bg-surface p-5 mb-6 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3.5">
            <div className="w-11 h-11 rounded-full bg-canvas flex items-center justify-center">
              <Smartphone className="w-5 h-5 text-brand" strokeWidth={1.75} />
            </div>
            <div>
              <p className="text-xs font-semibold text-ink-secondary">
                Live Version
              </p>
              <p className="text-lg font-extrabold text-ink tabular-nums">
                v{activeLatest.versionName} (Build {activeLatest.versionCode})
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {activeLatest.forceUpdate ? (
              <span className="px-3 py-1 rounded-full bg-brand-tint text-brand text-xs font-semibold">
                Required
              </span>
            ) : null}
            <span className="px-3 py-1 rounded-full bg-teal-bg text-teal-text text-xs font-semibold">
              Active
            </span>
          </div>
        </div>
      ) : null}

      {actionErr ? (
        <p className="text-xs font-medium text-brand mb-4">{actionErr}</p>
      ) : null}

      {listQuery.isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((n) => (
            <div
              key={n}
              className="h-24 rounded-2xl bg-surface animate-pulse"
            />
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-2xl bg-surface p-10 text-center">
          <p className="text-sm font-semibold text-ink">No releases yet</p>
          <p className="text-xs text-ink-secondary mt-1">
            Upload your first APK build to enable app updates.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((item) => (
            <div
              key={item._id}
              className="rounded-2xl bg-surface p-5 flex flex-col gap-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2.5">
                  <span className="text-base font-bold text-ink tabular-nums">
                    v{item.versionName}
                  </span>
                  <span className="px-2.5 py-0.5 rounded-full bg-canvas text-xs font-semibold text-ink-secondary tabular-nums">
                    Build {item.versionCode}
                  </span>
                  <span className="px-2.5 py-0.5 rounded-full bg-canvas text-xs font-semibold text-ink-secondary uppercase">
                    {item.platform}
                  </span>
                  <span
                    className={`px-2.5 py-0.5 rounded-full text-xs font-semibold ${
                      item.isActive
                        ? "bg-teal-bg text-teal-text"
                        : "bg-canvas text-ink-secondary"
                    }`}
                  >
                    {item.isActive ? "Active" : "Off"}
                  </span>
                  {item.forceUpdate ? (
                    <span className="px-2.5 py-0.5 rounded-full bg-brand-tint text-brand text-xs font-semibold">
                      Required
                    </span>
                  ) : null}
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => toggleMutation.mutate(item)}
                    disabled={toggleMutation.isPending}
                    className="inline-flex items-center gap-1.5 px-3.5 h-9 rounded-full bg-canvas text-xs font-semibold text-ink hover:opacity-80"
                    title="Toggle active status"
                  >
                    <Power className="w-3.5 h-3.5" strokeWidth={1.75} />
                    {item.isActive ? "Turn Off" : "Activate"}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setEditing(item);
                      setModalOpen(true);
                    }}
                    className="w-9 h-9 rounded-full bg-canvas flex items-center justify-center text-ink-secondary hover:text-ink"
                    aria-label="Edit release"
                  >
                    <Edit3 className="w-4 h-4" strokeWidth={1.75} />
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      if (confirm(`Delete v${item.versionName}?`)) {
                        deleteMutation.mutate(item._id);
                      }
                    }}
                    disabled={deleteMutation.isPending}
                    className="w-9 h-9 rounded-full bg-canvas flex items-center justify-center text-ink-secondary hover:text-brand"
                    aria-label="Delete release"
                  >
                    <Trash2 className="w-4 h-4" strokeWidth={1.75} />
                  </button>
                </div>
              </div>

              <div className="text-sm text-ink whitespace-pre-line leading-relaxed">
                {item.changelog}
              </div>

              <div className="flex flex-wrap items-center gap-4 text-xs text-ink-secondary tabular-nums">
                <span>{formatSize(item.fileSize)}</span>
                <span>SHA256 {item.sha256.slice(0, 12)}</span>
                <span>{formatLocalDateTime(item.createdAt)}</span>
              </div>
            </div>
          ))}
        </div>
      )}

      <ReleaseModal
        open={modalOpen}
        editing={editing}
        onClose={() => setModalOpen(false)}
        onSaved={invalidate}
      />
    </DashboardShell>
  );
}
