"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { DashboardShell } from "@/components/DashboardShell";
import { adminUserService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";

export default function AuditLogsPage() {
  const accessToken = useAdminAuthStore((s) => s.accessToken);
  const [page, setPage] = useState(1);
  const [actionFilter, setActionFilter] = useState("");

  const logsQuery = useQuery({
    queryKey: ["admin-audit-logs", page, actionFilter],
    queryFn: () =>
      adminUserService.getAuditLogs({
        page,
        limit: 20,
        action: actionFilter || undefined,
      }),
    enabled: Boolean(accessToken),
  });

  const logs = logsQuery.data?.data ?? [];
  const meta = logsQuery.data?.meta;

  return (
    <DashboardShell>
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 mb-6">
        <h1 className="text-2xl lg:text-3xl font-extrabold tracking-tight text-ink">
          Audit Logs
        </h1>

        <select
          value={actionFilter}
          onChange={(e) => {
            setActionFilter(e.target.value);
            setPage(1);
          }}
          className="h-12 px-4 rounded-2xl bg-surface text-sm font-semibold text-ink outline-none self-start"
        >
          <option value="">All Actions</option>
          <option value="BAN">BAN</option>
          <option value="UNBAN">UNBAN</option>
          <option value="SUSPEND">SUSPEND</option>
          <option value="UNAPPROVE">UNAPPROVE</option>
          <option value="ACTIVE">ACTIVE</option>
          <option value="COIN_CONFIG_UPDATE">COIN_CONFIG_UPDATE</option>
          <option value="COIN_CONFIG_UPDATE_FAILED">COIN_CONFIG_UPDATE_FAILED</option>
        </select>
      </div>

      <div className="rounded-3xl bg-surface p-5 lg:p-6">
        {logsQuery.isError ? (
          <div className="rounded-2xl bg-brand-tint px-4 py-3 text-sm font-semibold text-brand mb-4">
            {(logsQuery.error as Error)?.message || "Failed to load audit logs."}
          </div>
        ) : null}

        <div className="overflow-x-auto rounded-2xl bg-canvas">
          <table className="w-full text-left text-sm">
            <thead className="text-xs font-semibold uppercase tracking-wider text-ink-secondary border-b border-surface">
              <tr>
                <th className="px-5 py-4">Action</th>
                <th className="px-5 py-4">Target Auth ID</th>
                <th className="px-5 py-4">Performed By</th>
                <th className="px-5 py-4">Reason</th>
                <th className="px-5 py-4">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-surface">
              {logsQuery.isLoading ? (
                <tr>
                  <td colSpan={5} className="px-5 py-10 text-center text-ink-secondary">
                    Loading audit logs...
                  </td>
                </tr>
              ) : logs.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-5 py-10 text-center text-ink-secondary">
                    No audit entries found.
                  </td>
                </tr>
              ) : (
                logs.map((entry) => (
                  <tr key={entry._id} className="hover:bg-surface/40 transition">
                    <td className="px-5 py-4">
                      <span
                        className={`px-3 py-1 rounded-full text-xs font-semibold ${
                          entry.action === "BAN" || entry.action === "SUSPEND"
                            ? "bg-brand-tint text-brand"
                            : "bg-teal-bg text-teal-text"
                        }`}
                      >
                        {entry.action}
                      </span>
                    </td>
                    <td className="px-5 py-4 font-mono text-xs text-ink-secondary">
                      {entry.targetAuthId}
                    </td>
                    <td className="px-5 py-4 font-mono text-xs text-ink-secondary">
                      {entry.performedBy}
                    </td>
                    <td className="px-5 py-4 text-ink">
                      {entry.reason || "—"}
                    </td>
                    <td className="px-5 py-4 text-xs text-ink-secondary tabular-nums">
                      {entry.createdAt
                        ? new Date(entry.createdAt).toLocaleString()
                        : "—"}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="flex items-center justify-between mt-5 text-xs font-semibold text-ink-secondary">
          <span className="tabular-nums">
            Page {meta?.page ?? page} of {meta?.totalPage ?? 1} •{" "}
            {meta?.total ?? logs.length} entries
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="p-2 rounded-full bg-canvas disabled:opacity-40 hover:bg-brand-tint hover:text-brand transition"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <button
              type="button"
              disabled={page >= (meta?.totalPage ?? 1)}
              onClick={() => setPage((p) => p + 1)}
              className="p-2 rounded-full bg-canvas disabled:opacity-40 hover:bg-brand-tint hover:text-brand transition"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>
    </DashboardShell>
  );
}
