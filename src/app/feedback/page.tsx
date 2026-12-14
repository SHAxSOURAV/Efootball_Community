"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronUp,
  Globe,
  Lock,
  MessageSquare,
  Send,
  Trash2,
  X,
} from "lucide-react";
import { DashboardShell } from "@/components/DashboardShell";
import { feedbackAdminService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";
import { FeedbackItem } from "@/types";

const CATEGORY_LABELS: Record<string, string> = {
  feature_request: "Feature",
  bug_report: "Bug",
  account_issue: "Account",
  payment_wallet: "Wallet",
  marketplace_trade: "Buy & Sell",
  other: "Other",
};

const STATUS_OPTIONS = [
  "PENDING",
  "PLANNED",
  "IN_PROGRESS",
  "RESOLVED",
  "CLOSED",
] as const;

export default function FeedbackPage() {
  const queryClient = useQueryClient();
  const accessToken = useAdminAuthStore((s) => s.accessToken);
  const [visibilityFilter, setVisibilityFilter] = useState<string>("all");
  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [sortMode, setSortMode] = useState<"top" | "newest">("top");
  const [searchTerm, setSearchTerm] = useState<string>("");

  const [selected, setSelected] = useState<FeedbackItem | null>(null);
  const [replyText, setReplyText] = useState("");
  const [nextStatus, setNextStatus] = useState<string>("RESOLVED");
  const [nextVisibility, setNextVisibility] = useState<"public" | "private">("public");
  const [replyError, setReplyError] = useState<string | null>(null);
  const [previewImage, setPreviewImage] = useState<string | null>(null);

  const feedbackQuery = useQuery({
    queryKey: [
      "admin-feedbacks",
      visibilityFilter,
      categoryFilter,
      statusFilter,
      sortMode,
      searchTerm,
    ],
    queryFn: () =>
      feedbackAdminService.getAll(1, 40, {
        visibility: visibilityFilter,
        category: categoryFilter,
        status: statusFilter,
        sort: sortMode,
        searchTerm: searchTerm.trim(),
      }),
    enabled: Boolean(accessToken),
  });

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ["admin-feedbacks"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
  };

  const replyMutation = useMutation({
    mutationFn: feedbackAdminService.reply,
    onSuccess: () => {
      setSelected(null);
      setReplyText("");
      setReplyError(null);
      invalidateAll();
    },
    onError: (err: Error) => {
      setReplyError(err.message || "Failed to update feedback.");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: feedbackAdminService.deleteOne,
    onSuccess: invalidateAll,
  });

  const items = feedbackQuery.data?.data?.feedback ?? [];

  const handleSaveUpdate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    setReplyError(null);
    replyMutation.mutate({
      feedbackId: selected._id,
      ...(replyText.trim() ? { reply: replyText.trim() } : {}),
      status: nextStatus,
      visibility: nextVisibility,
    });
  };

  return (
    <DashboardShell>
      <div className="mb-6 flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h1 className="text-2xl lg:text-3xl font-extrabold tracking-tight text-ink">
            Feedback & Feature Requests
          </h1>
          <p className="text-xs text-ink-secondary mt-1">
            Review guided user reports, manage public visibility, and update progress statuses.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Search title, text, or user..."
            className="h-9 px-3 rounded-xl bg-surface text-xs text-ink placeholder:text-ink-muted outline-none"
          />
          <select
            value={visibilityFilter}
            onChange={(e) => setVisibilityFilter(e.target.value)}
            className="h-9 px-3 rounded-xl bg-surface text-xs font-semibold text-ink outline-none"
          >
            <option value="all">All Visibility</option>
            <option value="public">Public</option>
            <option value="private">Private</option>
          </select>
          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="h-9 px-3 rounded-xl bg-surface text-xs font-semibold text-ink outline-none"
          >
            <option value="all">All Categories</option>
            {Object.entries(CATEGORY_LABELS).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="h-9 px-3 rounded-xl bg-surface text-xs font-semibold text-ink outline-none"
          >
            <option value="all">All Statuses</option>
            {STATUS_OPTIONS.map((st) => (
              <option key={st} value={st}>
                {st.replace("_", " ")}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => setSortMode((s) => (s === "top" ? "newest" : "top"))}
            className="h-9 px-3 rounded-xl bg-brand-tint text-brand text-xs font-bold"
          >
            Sort: {sortMode === "top" ? "Most Voted" : "Newest"}
          </button>
        </div>
      </div>

      {feedbackQuery.isError ? (
        <div className="rounded-2xl bg-brand-tint px-4 py-3 text-sm font-semibold text-brand mb-5">
          {(feedbackQuery.error as Error)?.message || "Unable to fetch feedback."}
        </div>
      ) : null}

      {feedbackQuery.isLoading ? (
        <div className="rounded-3xl bg-surface p-10 text-center text-sm text-ink-secondary">
          Loading feedbacks...
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-3xl bg-surface p-12 text-center">
          <div className="w-12 h-12 rounded-full bg-brand-tint text-brand mx-auto flex items-center justify-center mb-4">
            <MessageSquare className="w-5 h-5" strokeWidth={1.75} />
          </div>
          <h2 className="text-base font-bold text-ink">No Matching Feedback</h2>
          <p className="text-xs text-ink-secondary mt-1">
            Feedback sent from the mobile client will show up here.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {items.map((item) => {
            const body =
              item.description || item.feedback || item.message || "No details";
            const catLabel =
              CATEGORY_LABELS[item.category || "other"] || item.category || "Feedback";
            const statusText = String(item.status || "PENDING").replace("_", " ");
            return (
              <div
                key={item._id}
                className="rounded-3xl bg-surface p-6 flex flex-col justify-between gap-4"
              >
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="px-2.5 py-1 rounded-full text-[11px] font-bold bg-brand-tint text-brand">
                        {catLabel}
                      </span>
                      <span className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-canvas text-ink-secondary inline-flex items-center gap-1">
                        {item.visibility === "public" ? (
                          <>
                            <Globe className="w-3 h-3" /> Public
                          </>
                        ) : (
                          <>
                            <Lock className="w-3 h-3" /> Private
                          </>
                        )}
                      </span>
                      {item.visibility === "public" ? (
                        <span className="px-2.5 py-1 rounded-full text-[11px] font-bold bg-canvas text-ink inline-flex items-center gap-1 tabular-nums">
                          <ChevronUp className="w-3.5 h-3.5 text-brand" />
                          {item.voteCount ?? 0}
                        </span>
                      ) : null}
                    </div>

                    <span
                      className={`px-3 py-1 rounded-full text-xs font-semibold shrink-0 ${
                        item.status === "RESOLVED"
                          ? "bg-teal-bg text-teal-text"
                          : "bg-brand-tint text-brand"
                      }`}
                    >
                      {statusText}
                    </span>
                  </div>

                  <div>
                    <h3 className="text-sm font-bold text-ink">
                      {item.subject || item.authorName || item.name || "Feedback"}
                    </h3>
                    <p className="text-xs text-ink-muted mt-0.5">
                      {item.authorName || item.name || "Player"}
                      {item.email ? ` (${item.email})` : ""}
                      {item.platform ? ` • ${item.platform}` : ""}
                      {item.appVersion ? ` ${item.appVersion}` : ""}
                    </p>
                  </div>

                  {item.followUpAnswers && item.followUpAnswers.length > 0 ? (
                    <div className="flex flex-wrap gap-1.5">
                      {item.followUpAnswers.map((qa, idx) => (
                        <span
                          key={`${idx}-${qa.answer}`}
                          className="px-2.5 py-1 rounded-lg bg-canvas text-[11px] font-medium text-ink-secondary"
                        >
                          {qa.answer}
                        </span>
                      ))}
                    </div>
                  ) : null}

                  <p className="text-sm text-ink-secondary leading-relaxed">
                    {body}
                  </p>

                  {item.imageUrl ? (
                    <button
                      type="button"
                      onClick={() => setPreviewImage(item.imageUrl ?? null)}
                      className="block w-full overflow-hidden rounded-2xl bg-canvas"
                    >
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={item.imageUrl}
                        alt="Feedback attachment"
                        className="w-full h-40 object-cover hover:opacity-90 transition"
                      />
                    </button>
                  ) : null}

                  {item.reply ? (
                    <div className="rounded-2xl bg-canvas p-3.5 text-xs text-ink">
                      <span className="font-bold text-brand">Admin reply: </span>
                      {item.reply}
                    </div>
                  ) : null}
                </div>

                <div className="flex items-center justify-between pt-2">
                  <span className="text-xs text-ink-muted tabular-nums">
                    {item.createdAt
                      ? new Date(item.createdAt).toLocaleString()
                      : ""}
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        if (confirm("Delete this feedback entry?")) {
                          deleteMutation.mutate(item._id);
                        }
                      }}
                      className="inline-flex items-center justify-center w-9 h-9 rounded-full bg-canvas hover:bg-brand-tint text-ink-secondary hover:text-brand transition"
                      title="Delete feedback"
                    >
                      <Trash2 className="w-4 h-4" strokeWidth={1.75} />
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setSelected(item);
                        setReplyText(item.reply || "");
                        setNextStatus(item.status || "RESOLVED");
                        setNextVisibility(item.visibility === "public" ? "public" : "private");
                        setReplyError(null);
                      }}
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-canvas hover:bg-brand-tint text-xs font-semibold text-ink hover:text-brand transition"
                    >
                      <Send className="w-3.5 h-3.5" strokeWidth={1.75} />
                      Manage
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {selected ? (
        <div className="fixed inset-0 z-50 bg-ink/45 flex items-center justify-center p-4">
          <div className="w-full max-w-md rounded-3xl bg-canvas p-6 shadow-xl">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-lg font-bold text-ink">Manage Feedback</h2>
              <button
                type="button"
                onClick={() => setSelected(null)}
                className="p-2 rounded-full bg-surface text-ink-secondary"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleSaveUpdate} className="space-y-4">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-ink-secondary mb-1">
                    Status
                  </label>
                  <select
                    value={nextStatus}
                    onChange={(e) => setNextStatus(e.target.value)}
                    className="w-full h-10 px-3 rounded-xl bg-surface text-xs font-semibold text-ink outline-none"
                  >
                    {STATUS_OPTIONS.map((st) => (
                      <option key={st} value={st}>
                        {st.replace("_", " ")}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-bold text-ink-secondary mb-1">
                    Visibility
                  </label>
                  <select
                    value={nextVisibility}
                    onChange={(e) =>
                      setNextVisibility(e.target.value as "public" | "private")
                    }
                    className="w-full h-10 px-3 rounded-xl bg-surface text-xs font-semibold text-ink outline-none"
                  >
                    <option value="public">Public</option>
                    <option value="private">Private</option>
                  </select>
                </div>
              </div>

              <textarea
                rows={4}
                value={replyText}
                onChange={(e) => setReplyText(e.target.value)}
                placeholder="Write a helpful response (optional if changing status only)..."
                className="w-full p-4 rounded-2xl bg-surface text-sm text-ink placeholder:text-ink-muted outline-none resize-none"
              />
              {replyError ? (
                <div className="rounded-2xl bg-brand-tint px-4 py-2 text-xs font-semibold text-brand">
                  {replyError}
                </div>
              ) : null}
              <div className="flex gap-3">
                <button
                  type="button"
                  onClick={() => setSelected(null)}
                  className="flex-1 h-11 rounded-full bg-surface text-ink text-sm font-semibold"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={replyMutation.isPending}
                  className="flex-1 h-11 rounded-full bg-brand hover:bg-brand-hover text-white text-sm font-bold"
                >
                  {replyMutation.isPending ? "Saving..." : "Save Update"}
                </button>
              </div>
            </form>
          </div>
        </div>
      ) : null}

      {previewImage ? (
        <div
          onClick={() => setPreviewImage(null)}
          className="fixed inset-0 z-50 bg-ink/80 flex items-center justify-center p-6"
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={previewImage}
            alt="Full feedback screenshot"
            className="max-h-[85vh] max-w-full rounded-2xl object-contain"
          />
        </div>
      ) : null}
    </DashboardShell>
  );
}
