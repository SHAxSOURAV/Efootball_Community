"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Flag,
  RotateCcw,
  Search,
  ShieldAlert,
  Trash2,
  X,
} from "lucide-react";
import { adminPostService, adminUserService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";
import { AdminPostRecord, ManageStatusPayload } from "@/types";
import { formatLocalDateTime } from "@/utils/dateTime";

interface AdminPostListProps {
  authorId?: string;
  showAuthorLink?: boolean;
}

export function AdminPostList({
  authorId,
  showAuthorLink = true,
}: AdminPostListProps) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const accessToken = useAdminAuthStore((s) => s.accessToken);

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [tag, setTag] = useState("");
  const [statusFilter, setStatusFilter] = useState<
    "active" | "reported" | "deleted" | "all"
  >("active");
  const [zoomPhoto, setZoomPhoto] = useState<string | null>(null);

  const [modAuthor, setModAuthor] = useState<{
    authId: string;
    name: string;
  } | null>(null);
  const [modAction, setModAction] =
    useState<ManageStatusPayload["action"]>("BAN");
  const [modReason, setModReason] = useState("");
  const [modDuration, setModDuration] = useState("24");
  const [modError, setModError] = useState<string | null>(null);

  const postsQuery = useQuery({
    queryKey: ["admin-posts", authorId ?? "all", page, search, tag, statusFilter],
    queryFn: () =>
      adminPostService.getPosts({
        page,
        limit: 10,
        status: statusFilter,
        search: search.trim() || undefined,
        tag: tag.trim() || undefined,
        authorId: authorId || undefined,
      }),
    enabled: Boolean(accessToken),
  });

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ["admin-posts"] });
    queryClient.invalidateQueries({ queryKey: ["admin-users"] });
    queryClient.invalidateQueries({ queryKey: ["admin-user-detail"] });
  };

  const deleteMutation = useMutation({
    mutationFn: ({ id, permanent }: { id: string; permanent: boolean }) =>
      adminPostService.deletePost(id, permanent),
    onSuccess: invalidateAll,
  });

  const restoreMutation = useMutation({
    mutationFn: (id: string) => adminPostService.restorePost(id),
    onSuccess: invalidateAll,
  });

  const dismissMutation = useMutation({
    mutationFn: (id: string) => adminPostService.dismissReports(id),
    onSuccess: invalidateAll,
  });

  const statusMutation = useMutation({
    mutationFn: ({
      targetAuthId,
      payload,
    }: {
      targetAuthId: string;
      payload: ManageStatusPayload;
    }) => adminUserService.manageUserStatus(targetAuthId, payload),
    onSuccess: () => {
      setModAuthor(null);
      setModReason("");
      setModError(null);
      invalidateAll();
      queryClient.invalidateQueries({ queryKey: ["admin-audit-logs"] });
    },
    onError: (err: Error) => {
      setModError(err.message || "Could not update user status.");
    },
  });

  const posts: AdminPostRecord[] = postsQuery.data?.data ?? [];
  const meta = postsQuery.data?.meta;

  const handleModerateSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!modAuthor) return;
    const payload: ManageStatusPayload = {
      action: modAction,
      reason: modReason.trim() || undefined,
      revoke_sessions: true,
      notify_user: true,
    };
    if (modAction === "SUSPEND") {
      const hrs = Number(modDuration);
      payload.duration_hours = Number.isFinite(hrs) && hrs >= 1 ? hrs : 24;
    }
    statusMutation.mutate({ targetAuthId: modAuthor.authId, payload });
  };

  return (
    <div className="rounded-3xl bg-surface p-5 lg:p-6">
      <div className="flex flex-col md:flex-row md:items-center gap-3 mb-5">
        <div className="flex-1 flex items-center gap-2.5 bg-canvas rounded-2xl px-4 h-11">
          <Search className="w-4 h-4 text-ink-muted shrink-0" strokeWidth={1.75} />
          <input
            type="text"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search posts, headlines, or tags..."
            className="bg-transparent text-sm text-ink placeholder:text-ink-muted outline-none w-full"
          />
        </div>

        <select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(
              e.target.value as "active" | "reported" | "deleted" | "all"
            );
            setPage(1);
          }}
          className="h-11 px-4 rounded-2xl bg-canvas text-sm font-semibold text-ink outline-none"
        >
          <option value="active">Active</option>
          <option value="reported">Reported</option>
          <option value="deleted">Deleted</option>
          <option value="all">All</option>
        </select>
      </div>

      {tag ? (
        <div className="mb-4">
          <button
            type="button"
            onClick={() => {
              setTag("");
              setPage(1);
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-brand-tint text-brand text-xs font-bold"
          >
            #{tag}
            <X className="w-3 h-3" />
          </button>
        </div>
      ) : null}

      {postsQuery.isError ? (
        <div className="rounded-2xl bg-brand-tint px-4 py-3 text-sm font-semibold text-brand mb-4">
          {(postsQuery.error as Error)?.message || "Failed to load posts."}
        </div>
      ) : null}

      {postsQuery.isLoading ? (
        <div className="rounded-2xl bg-canvas p-10 text-center text-sm text-ink-secondary">
          Loading posts...
        </div>
      ) : posts.length === 0 ? (
        <div className="rounded-2xl bg-canvas p-10 text-center text-sm text-ink-secondary">
          No posts found.
        </div>
      ) : (
        <div className="space-y-3">
          {posts.map((post) => {
            const initials = (post.author.name?.[0] || "P").toUpperCase();
            return (
              <div
                key={post._id}
                className="rounded-2xl bg-canvas p-4 sm:p-5 space-y-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <button
                    type="button"
                    onClick={() => {
                      if (showAuthorLink) {
                        router.push(`/users/${post.authorId}`);
                      }
                    }}
                    className={`flex items-center gap-3 text-left ${
                      showAuthorLink ? "hover:opacity-80 cursor-pointer" : ""
                    }`}
                  >
                    <div className="w-10 h-10 rounded-full bg-surface overflow-hidden shrink-0 flex items-center justify-center">
                      {post.author.profile_image ? (
                        <img
                          src={post.author.profile_image}
                          alt={post.author.name}
                          className="w-10 h-10 object-cover"
                        />
                      ) : (
                        <span className="text-sm font-extrabold text-brand">
                          {initials}
                        </span>
                      )}
                    </div>
                    <div>
                      <div className="text-sm font-bold text-ink flex items-center gap-2">
                        {post.author.name}
                        {(post.reportCount ?? 0) > 0 ? (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-brand-tint text-brand text-[10px] font-bold">
                            <Flag className="w-3 h-3" />
                            {post.reportCount} Reported
                          </span>
                        ) : null}
                        {post.isDeleted ? (
                          <span className="px-2 py-0.5 rounded-full bg-brand-tint text-brand text-[10px] font-bold">
                            Deleted
                          </span>
                        ) : null}
                      </div>
                      <div className="text-xs text-ink-secondary">
                        {formatLocalDateTime(post.createdAt)}
                      </div>
                    </div>
                  </button>

                  <div className="flex flex-wrap items-center gap-2">
                    {showAuthorLink ? (
                      <button
                        type="button"
                        onClick={() => {
                          setModAuthor({
                            authId: post.authorId,
                            name: post.author.name,
                          });
                          setModAction("BAN");
                          setModReason("");
                          setModError(null);
                        }}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full bg-surface hover:bg-brand-tint text-xs font-semibold text-ink hover:text-brand transition"
                      >
                        <ShieldAlert className="w-3.5 h-3.5" />
                        Moderate Author
                      </button>
                    ) : null}

                    {!post.isDeleted && (post.reportCount ?? 0) > 0 ? (
                      <button
                        type="button"
                        disabled={dismissMutation.isPending}
                        onClick={() => dismissMutation.mutate(post._id)}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full bg-teal-bg text-teal-text text-xs font-semibold hover:opacity-90 transition"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        Dismiss
                      </button>
                    ) : null}

                    {post.isDeleted ? (
                      <>
                        <button
                          type="button"
                          disabled={restoreMutation.isPending}
                          onClick={() => restoreMutation.mutate(post._id)}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full bg-teal-bg text-teal-text text-xs font-semibold hover:opacity-90 transition"
                        >
                          <RotateCcw className="w-3.5 h-3.5" />
                          Restore
                        </button>
                        <button
                          type="button"
                          disabled={deleteMutation.isPending}
                          onClick={() =>
                            deleteMutation.mutate({
                              id: post._id,
                              permanent: true,
                            })
                          }
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full bg-brand-tint text-brand text-xs font-semibold hover:opacity-90 transition"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                          Purge
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        disabled={deleteMutation.isPending}
                        onClick={() =>
                          deleteMutation.mutate({
                            id: post._id,
                            permanent: false,
                          })
                        }
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full bg-brand-tint text-brand text-xs font-semibold hover:opacity-90 transition"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                        Delete
                      </button>
                    )}
                  </div>
                </div>

                {post.headline ? (
                  <h4 className="text-base font-bold text-ink">
                    {post.headline}
                  </h4>
                ) : null}
                <p className="text-sm text-ink whitespace-pre-line">
                  {post.body}
                </p>

                {post.reports && post.reports.length > 0 ? (
                  <div className="rounded-xl bg-brand-tint/60 px-3.5 py-2.5 space-y-1">
                    {post.reports.slice(0, 3).map((rep) => (
                      <div
                        key={rep._id}
                        className="text-xs text-brand font-semibold"
                      >
                        {rep.reason} • {rep.reporterName}
                        {rep.details ? `: "${rep.details}"` : ""}
                      </div>
                    ))}
                  </div>
                ) : null}

                {post.tags.length > 0 ? (
                  <div className="flex flex-wrap gap-1.5">
                    {post.tags.map((t) => (
                      <button
                        key={t}
                        type="button"
                        onClick={() => {
                          setTag(t);
                          setPage(1);
                        }}
                        className="px-2.5 py-0.5 rounded-full bg-brand-tint text-brand text-xs font-bold"
                      >
                        #{t}
                      </button>
                    ))}
                  </div>
                ) : null}

                {post.photos.length > 0 ? (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                    {post.photos.map((uri, idx) => (
                      <button
                        key={`${uri}-${idx}`}
                        type="button"
                        onClick={() => setZoomPhoto(uri)}
                        className="h-48 rounded-2xl overflow-hidden bg-surface block cursor-zoom-in"
                      >
                        <img
                          src={uri}
                          alt="Post attachment"
                          className="w-full h-full object-cover"
                        />
                      </button>
                    ))}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      )}

      {/* Pagination */}
      <div className="flex items-center justify-between mt-5 text-xs font-semibold text-ink-secondary">
        <span className="tabular-nums">
          Page {meta?.page ?? page} of {meta?.totalPage ?? 1} •{" "}
          {meta?.total ?? posts.length} total posts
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

      {/* Full-Screen Photo Modal */}
      {zoomPhoto ? (
        <div
          onClick={() => setZoomPhoto(null)}
          className="fixed inset-0 z-50 bg-black/90 flex items-center justify-center p-6"
        >
          <button
            type="button"
            onClick={() => setZoomPhoto(null)}
            className="absolute top-5 right-5 w-10 h-10 rounded-full bg-white/15 text-white flex items-center justify-center hover:bg-white/25"
          >
            <X className="w-5 h-5" />
          </button>
          <img
            src={zoomPhoto}
            alt="Full Post Photo"
            className="max-w-full max-h-[88vh] object-contain rounded-2xl"
          />
        </div>
      ) : null}

      {/* Author Moderation Modal */}
      {modAuthor ? (
        <div className="fixed inset-0 z-50 bg-ink/40 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={handleModerateSubmit}
            className="w-full max-w-md rounded-3xl bg-canvas p-6 shadow-2xl space-y-4"
          >
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-lg font-extrabold text-ink">
                  Moderate Author
                </h2>
                <p className="text-xs text-ink-secondary">{modAuthor.name}</p>
              </div>
              <button
                type="button"
                onClick={() => setModAuthor(null)}
                className="w-9 h-9 rounded-full bg-surface flex items-center justify-center text-ink-secondary hover:text-ink"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div>
              <label className="block text-xs font-semibold text-ink mb-1.5">
                Action
              </label>
              <select
                value={modAction}
                onChange={(e) =>
                  setModAction(e.target.value as ManageStatusPayload["action"])
                }
                className="w-full h-11 px-4 rounded-2xl bg-surface text-sm font-semibold text-ink outline-none"
              >
                <option value="BAN">BAN</option>
                <option value="SUSPEND">SUSPEND</option>
                <option value="UNAPPROVE">UNAPPROVE</option>
                <option value="UNBAN">UNBAN</option>
                <option value="ACTIVE">ACTIVE</option>
              </select>
            </div>

            {modAction === "SUSPEND" ? (
              <div>
                <label className="block text-xs font-semibold text-ink mb-1.5">
                  Duration (hours)
                </label>
                <input
                  type="number"
                  min={1}
                  max={8760}
                  value={modDuration}
                  onChange={(e) => setModDuration(e.target.value)}
                  className="w-full h-11 px-4 rounded-2xl bg-surface text-sm text-ink outline-none"
                />
              </div>
            ) : null}

            <div>
              <label className="block text-xs font-semibold text-ink mb-1.5">
                Reason (optional)
              </label>
              <input
                type="text"
                value={modReason}
                onChange={(e) => setModReason(e.target.value)}
                placeholder="Reason..."
                className="w-full h-11 px-4 rounded-2xl bg-surface text-sm text-ink outline-none"
              />
            </div>

            {modError ? (
              <div className="rounded-2xl bg-brand-tint px-4 py-2.5 text-xs font-semibold text-brand">
                {modError}
              </div>
            ) : null}

            <div className="flex gap-3 pt-1">
              <button
                type="button"
                onClick={() => setModAuthor(null)}
                className="flex-1 h-11 rounded-full bg-surface text-sm font-semibold text-ink"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={statusMutation.isPending}
                className="flex-1 h-11 rounded-full bg-brand hover:bg-brand-hover text-white text-sm font-bold disabled:opacity-60 transition"
              >
                {statusMutation.isPending ? "Applying..." : "Apply"}
              </button>
            </div>
          </form>
        </div>
      ) : null}
    </div>
  );
}
