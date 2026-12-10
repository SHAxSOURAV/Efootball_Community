"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Search, ShieldCheck, X } from "lucide-react";
import { DashboardShell } from "@/components/DashboardShell";
import { adminUserService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";
import { AdminUserRecord, ManageStatusPayload } from "@/types";
import { formatLocalDate } from "@/utils/dateTime";

export default function UsersPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const accessToken = useAdminAuthStore((s) => s.accessToken);
  const currentRole = useAdminAuthStore((s) => s.role);
  const isSuperAdmin = currentRole === "SUPER_ADMIN";

  const [page, setPage] = useState(1);
  const [searchTerm, setSearchTerm] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [roleFilter, setRoleFilter] = useState("USER");

  const [selectedUser, setSelectedUser] = useState<AdminUserRecord | null>(null);
  const [action, setAction] = useState<ManageStatusPayload["action"]>("BAN");
  const [reason, setReason] = useState("");
  const [durationHours, setDurationHours] = useState("24");
  const [revokeSessions, setRevokeSessions] = useState(true);
  const [notifyUser, setNotifyUser] = useState(true);
  const [modalError, setModalError] = useState<string | null>(null);

  const usersQuery = useQuery({
    queryKey: ["admin-users", page, searchTerm, statusFilter, roleFilter],
    queryFn: () =>
      adminUserService.getUsers({
        page,
        limit: 10,
        searchTerm: searchTerm.trim() || undefined,
        status: statusFilter || undefined,
        role: roleFilter || undefined,
      }),
    enabled: Boolean(accessToken),
  });

  const statusMutation = useMutation({
    mutationFn: ({
      authId,
      payload,
    }: {
      authId: string;
      payload: ManageStatusPayload;
    }) => adminUserService.manageUserStatus(authId, payload),
    onSuccess: () => {
      setSelectedUser(null);
      setReason("");
      setModalError(null);
      queryClient.invalidateQueries({ queryKey: ["admin-users"] });
      queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
      queryClient.invalidateQueries({ queryKey: ["admin-audit-logs"] });
    },
    onError: (err: Error) => {
      setModalError(err.message || "Could not update user status.");
    },
  });

  const users = usersQuery.data?.data ?? [];
  const meta = usersQuery.data?.meta;

  const openModal = (user: AdminUserRecord) => {
    setSelectedUser(user);
    setAction(user.isBlocked || user.status === "BANNED" ? "UNBAN" : "BAN");
    setReason("");
    setDurationHours("24");
    setModalError(null);
  };

  const handleSubmitStatus = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedUser) return;
    const payload: ManageStatusPayload = {
      action,
      reason: reason.trim() || undefined,
      revoke_sessions: revokeSessions,
      notify_user: notifyUser,
    };
    if (action === "SUSPEND") {
      const hours = Number(durationHours);
      payload.duration_hours = Number.isFinite(hours) && hours >= 1 ? hours : 24;
    }
    statusMutation.mutate({ authId: selectedUser.authId, payload });
  };

  const formatPlayStyle = (style?: string | null) => {
    if (!style) return "—";
    return style
      .toLowerCase()
      .split("_")
      .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
      .join(" ");
  };

  const statusBadgeClass = (status: string) => {
    if (status === "ACTIVE") return "bg-teal-bg text-teal-text";
    if (status === "BANNED" || status === "SUSPENDED") {
      return "bg-brand-tint text-brand";
    }
    return "bg-surface text-ink-secondary";
  };

  return (
    <DashboardShell>
      <div className="mb-6">
        <h1 className="text-2xl lg:text-3xl font-extrabold tracking-tight text-ink">
          Users
        </h1>
      </div>

      <div className="rounded-3xl bg-surface p-5 lg:p-6">
        <div className="flex flex-col md:flex-row md:items-center gap-3 mb-6">
          <div className="flex-1 flex items-center gap-2.5 bg-canvas rounded-2xl px-4 h-12">
            <Search className="w-4 h-4 text-ink-muted shrink-0" strokeWidth={1.75} />
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => {
                setSearchTerm(e.target.value);
                setPage(1);
              }}
              placeholder="Search by name or email..."
              className="bg-transparent text-sm text-ink placeholder:text-ink-muted outline-none w-full"
            />
          </div>

          <select
            value={roleFilter}
            onChange={(e) => {
              setRoleFilter(e.target.value);
              setPage(1);
            }}
            className="h-12 px-4 rounded-2xl bg-canvas text-sm font-semibold text-ink outline-none"
          >
            <option value="USER">Users (Default)</option>
            {isSuperAdmin ? (
              <>
                <option value="ADMIN">Admin</option>
                <option value="SUPER_ADMIN">Super Admin</option>
              </>
            ) : null}
          </select>

          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            className="h-12 px-4 rounded-2xl bg-canvas text-sm font-semibold text-ink outline-none"
          >
            <option value="">All Statuses</option>
            <option value="ACTIVE">Active</option>
            <option value="BANNED">Banned</option>
            <option value="UNVERIFIED">Unverified</option>
            <option value="SUSPENDED">Suspended</option>
            <option value="UNAPPROVED">Unapproved</option>
          </select>
        </div>

        {usersQuery.isError ? (
          <div className="rounded-2xl bg-brand-tint px-4 py-3 text-sm font-semibold text-brand mb-4">
            {(usersQuery.error as Error)?.message || "Failed to load users."}
          </div>
        ) : null}

        <div className="overflow-x-auto rounded-2xl bg-canvas">
          <table className="w-full text-left text-sm">
            <thead className="text-[11px] font-semibold uppercase tracking-wider text-ink-secondary border-b border-surface">
              <tr>
                <th className="px-5 py-3.5">Player</th>
                <th className="px-4 py-3.5">Play Style</th>
                <th className="px-4 py-3.5">Formation</th>
                <th className="px-4 py-3.5">Posts</th>
                <th className="px-4 py-3.5">Account</th>
                <th className="px-4 py-3.5">Joined</th>
                <th className="px-5 py-3.5 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-surface">
              {usersQuery.isLoading ? (
                <tr>
                  <td colSpan={7} className="px-5 py-10 text-center text-ink-secondary">
                    Loading users...
                  </td>
                </tr>
              ) : users.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-5 py-10 text-center text-ink-secondary">
                    No matching users found.
                  </td>
                </tr>
              ) : (
                users.map((user) => {
                  const initials = (
                    user.name?.[0] ||
                    user.email?.[0] ||
                    "U"
                  ).toUpperCase();
                  return (
                    <tr
                      key={user.authId}
                      onClick={() => router.push(`/users/${user.authId}`)}
                      className="hover:bg-surface/50 transition cursor-pointer"
                    >
                      <td className="px-5 py-3 align-middle">
                        <div className="flex items-center gap-3.5">
                          <div className="w-12 h-12 rounded-xl bg-surface overflow-hidden shrink-0 flex items-center justify-center">
                            {user.profile_image ? (
                              <img
                                src={user.profile_image}
                                alt={user.name || user.email}
                                width={48}
                                height={48}
                                className="w-12 h-12 object-cover"
                              />
                            ) : (
                              <span className="text-base font-extrabold text-brand">
                                {initials}
                              </span>
                            )}
                          </div>
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5">
                              <span className="font-semibold text-ink text-sm truncate">
                                {user.name || "Unnamed User"}
                              </span>
                              {user.isVerified ? (
                                <ShieldCheck
                                  className="w-3.5 h-3.5 text-teal-text shrink-0"
                                  aria-label="Verified"
                                />
                              ) : null}
                            </div>
                            <div className="text-xs text-ink-secondary truncate mt-0.5">
                              {user.email}
                            </div>
                          </div>
                        </div>
                      </td>
                      <td className="px-4 py-3 align-middle text-xs font-semibold text-ink">
                        {user.playStyle ? (
                          <span className="px-2.5 py-1 rounded-full bg-brand-tint text-brand">
                            {formatPlayStyle(user.playStyle)}
                          </span>
                        ) : (
                          <span className="text-ink-muted">—</span>
                        )}
                      </td>
                      <td className="px-4 py-3 align-middle text-xs font-semibold text-ink tabular-nums">
                        {user.favoriteFormation ? (
                          <span className="px-2.5 py-1 rounded-full bg-surface text-ink">
                            {user.favoriteFormation}
                          </span>
                        ) : (
                          <span className="text-ink-muted">—</span>
                        )}
                      </td>
                      <td className="px-4 py-3 align-middle text-xs font-bold text-ink tabular-nums">
                        <span className="px-2.5 py-1 rounded-full bg-surface text-ink">
                          {user.postCount ?? 0}
                        </span>
                      </td>
                      <td className="px-4 py-3 align-middle">
                        <span
                          className={`px-2.5 py-1 rounded-full text-xs font-semibold ${statusBadgeClass(
                            user.status
                          )}`}
                        >
                          {user.status}
                        </span>
                      </td>
                      <td className="px-4 py-3 align-middle text-xs text-ink-secondary tabular-nums whitespace-nowrap">
                        {formatLocalDate(user.createdAt)}
                      </td>
                      <td className="px-5 py-3 align-middle text-right">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            openModal(user);
                          }}
                          className="px-4 py-1.5 rounded-full bg-surface hover:bg-brand-tint text-xs font-semibold text-ink hover:text-brand transition"
                        >
                          Manage
                        </button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        <div className="flex items-center justify-between mt-5 text-xs font-semibold text-ink-secondary">
          <span className="tabular-nums">
            Page {meta?.page ?? page} of {meta?.totalPage ?? 1} •{" "}
            {meta?.total ?? users.length} total users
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

      {/* Moderation Modal */}
      {selectedUser ? (
        <div className="fixed inset-0 z-50 bg-ink/45 flex items-center justify-center p-4">
          <div className="w-full max-w-md rounded-3xl bg-canvas p-6 shadow-xl">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h2 className="text-lg font-bold text-ink">Manage Account</h2>
                <p className="text-xs text-ink-secondary">{selectedUser.email}</p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedUser(null)}
                className="p-2 rounded-full bg-surface text-ink-secondary hover:text-ink"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleSubmitStatus} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-ink mb-1.5">
                  Action
                </label>
                <select
                  value={action}
                  onChange={(e) =>
                    setAction(e.target.value as ManageStatusPayload["action"])
                  }
                  className="w-full h-12 px-4 rounded-2xl bg-surface text-sm font-semibold text-ink outline-none"
                >
                  <option value="BAN">BAN</option>
                  <option value="SUSPEND">SUSPEND</option>
                  <option value="UNAPPROVE">UNAPPROVE</option>
                  <option value="UNBAN">UNBAN</option>
                  <option value="ACTIVE">ACTIVE</option>
                </select>
              </div>

              {action === "SUSPEND" ? (
                <div>
                  <label className="block text-xs font-semibold text-ink mb-1.5">
                    Duration (hours)
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={8760}
                    value={durationHours}
                    onChange={(e) => setDurationHours(e.target.value)}
                    className="w-full h-12 px-4 rounded-2xl bg-surface text-sm text-ink outline-none"
                  />
                </div>
              ) : null}

              <div>
                <label className="block text-xs font-semibold text-ink mb-1.5">
                  Reason (optional)
                </label>
                <input
                  type="text"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Policy violation / appeal approved..."
                  className="w-full h-12 px-4 rounded-2xl bg-surface text-sm text-ink placeholder:text-ink-muted outline-none"
                />
              </div>

              <div className="flex items-center gap-6 pt-1 text-xs font-semibold text-ink-secondary">
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={revokeSessions}
                    onChange={(e) => setRevokeSessions(e.target.checked)}
                    className="accent-brand"
                  />
                  Revoke sessions
                </label>
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={notifyUser}
                    onChange={(e) => setNotifyUser(e.target.checked)}
                    className="accent-brand"
                  />
                  Email notification
                </label>
              </div>

              {modalError ? (
                <div className="rounded-2xl bg-brand-tint px-4 py-2.5 text-xs font-semibold text-brand">
                  {modalError}
                </div>
              ) : null}

              <div className="flex gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => setSelectedUser(null)}
                  className="flex-1 h-12 rounded-full bg-surface text-ink text-sm font-semibold"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={statusMutation.isPending}
                  className="flex-1 h-12 rounded-full bg-brand hover:bg-brand-hover text-white text-sm font-bold disabled:opacity-60"
                >
                  {statusMutation.isPending ? "Saving..." : "Apply Status"}
                </button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
    </DashboardShell>
  );
}
