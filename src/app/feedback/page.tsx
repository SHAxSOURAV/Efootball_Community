"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageSquare, Send, X } from "lucide-react";
import { DashboardShell } from "@/components/DashboardShell";
import { feedbackAdminService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";
import { FeedbackItem } from "@/types";

export default function FeedbackPage() {
  const queryClient = useQueryClient();
  const accessToken = useAdminAuthStore((s) => s.accessToken);
  const [selected, setSelected] = useState<FeedbackItem | null>(null);
  const [replyText, setReplyText] = useState("");
  const [replyError, setReplyError] = useState<string | null>(null);

  const feedbackQuery = useQuery({
    queryKey: ["admin-feedbacks"],
    queryFn: () => feedbackAdminService.getAll(1, 30),
    enabled: Boolean(accessToken),
  });

  const replyMutation = useMutation({
    mutationFn: feedbackAdminService.reply,
    onSuccess: () => {
      setSelected(null);
      setReplyText("");
      setReplyError(null);
      queryClient.invalidateQueries({ queryKey: ["admin-feedbacks"] });
      queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
    },
    onError: (err: Error) => {
      setReplyError(err.message || "Failed to send reply.");
    },
  });

  const items = feedbackQuery.data?.data?.feedback ?? [];

  const handleSendReply = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected || !replyText.trim()) {
      setReplyError("Please enter a reply.");
      return;
    }
    setReplyError(null);
    replyMutation.mutate({
      feedbackId: selected._id,
      reply: replyText.trim(),
    });
  };

  return (
    <DashboardShell>
      <div className="mb-6">
        <h1 className="text-2xl lg:text-3xl font-extrabold tracking-tight text-ink">
          Feedback
        </h1>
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
          <h2 className="text-base font-bold text-ink">No Feedback Submitted Yet</h2>
          <p className="text-xs text-ink-secondary mt-1">
            Feedback sent from the mobile client will show up here.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {items.map((item) => {
            const body =
              item.description || item.feedback || item.message || "No details";
            return (
              <div
                key={item._id}
                className="rounded-3xl bg-surface p-6 flex flex-col justify-between gap-4"
              >
                <div>
                  <div className="flex items-center justify-between gap-2 mb-3">
                    <span className="text-sm font-bold text-ink">
                      {item.subject || item.name || "Feedback"}
                    </span>
                    <span
                      className={`px-3 py-1 rounded-full text-xs font-semibold ${
                        item.reply
                          ? "bg-teal-bg text-teal-text"
                          : "bg-brand-tint text-brand"
                      }`}
                    >
                      {item.reply ? "Replied" : item.status || "Pending"}
                    </span>
                  </div>
                  <p className="text-sm text-ink-secondary leading-relaxed">
                    {body}
                  </p>
                  {item.reply ? (
                    <div className="mt-4 rounded-2xl bg-canvas p-3.5 text-xs text-ink">
                      <span className="font-bold text-brand">Admin reply: </span>
                      {item.reply}
                    </div>
                  ) : null}
                </div>

                <div className="flex items-center justify-between pt-2">
                  <span className="text-xs text-ink-muted tabular-nums">
                    {item.createdAt
                      ? new Date(item.createdAt).toLocaleDateString()
                      : ""}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setSelected(item);
                      setReplyText(item.reply || "");
                      setReplyError(null);
                    }}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-canvas hover:bg-brand-tint text-xs font-semibold text-ink hover:text-brand transition"
                  >
                    <Send className="w-3.5 h-3.5" strokeWidth={1.75} />
                    {item.reply ? "Edit Reply" : "Reply"}
                  </button>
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
              <h2 className="text-lg font-bold text-ink">Reply to Feedback</h2>
              <button
                type="button"
                onClick={() => setSelected(null)}
                className="p-2 rounded-full bg-surface text-ink-secondary"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleSendReply} className="space-y-4">
              <textarea
                rows={4}
                value={replyText}
                onChange={(e) => setReplyText(e.target.value)}
                placeholder="Write a helpful response..."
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
                  {replyMutation.isPending ? "Sending..." : "Send Reply"}
                </button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
    </DashboardShell>
  );
}
