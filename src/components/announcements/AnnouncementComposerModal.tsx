"use client";

import { useEffect, useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { Eye, Send, Users, X } from "lucide-react";
import { adminAnnouncementService } from "@/services/admin_api";
import {
  AnnouncementAudience,
  AnnouncementPriority,
  AnnouncementRecord,
  AnnouncementTargetUserOption,
  AnnouncementType,
} from "@/types";

interface Props {
  open: boolean;
  editing: AnnouncementRecord | null;
  onClose: () => void;
  onSaved: () => void;
}

const ROLE_OPTIONS = ["USER", "DRIVER", "ADMIN", "SUPER_ADMIN"] as const;

function toLocalInputValue(iso?: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(
    d.getHours()
  )}:${pad(d.getMinutes())}`;
}

function toUtcIso(localVal: string): string | null {
  if (!localVal.trim()) return null;
  const d = new Date(localVal);
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}

export function AnnouncementComposerModal({
  open,
  editing,
  onClose,
  onSaved,
}: Props) {
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [type, setType] = useState<AnnouncementType>("announcement");
  const [priority, setPriority] = useState<AnnouncementPriority>("medium");
  const [requiresAck, setRequiresAck] = useState(false);
  const [audience, setAudience] = useState<AnnouncementAudience>("all");
  const [targetRoles, setTargetRoles] = useState<string[]>([]);
  const [selectedUsers, setSelectedUsers] = useState<
    AnnouncementTargetUserOption[]
  >([]);
  const [userSearch, setUserSearch] = useState("");
  const [debouncedUserSearch, setDebouncedUserSearch] = useState("");
  const [publishAtLocal, setPublishAtLocal] = useState("");
  const [expiresAtLocal, setExpiresAtLocal] = useState("");
  const [requireReack, setRequireReack] = useState(false);
  const [changeNote, setChangeNote] = useState("");
  const [previewMode, setPreviewMode] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setPreviewMode(false);
    setErrorMsg(null);
    setUserSearch("");
    setDebouncedUserSearch("");
    if (editing) {
      setTitle(editing.title);
      setContent(editing.content);
      setType(editing.type);
      setPriority(editing.priority);
      setRequiresAck(editing.requires_ack);
      setAudience(editing.audience);
      setTargetRoles(editing.targetRoles ?? []);
      setSelectedUsers(
        (editing.targetAuthIds ?? []).map((id) => ({
          _id: id,
          name: id,
          email: "",
          role: "USER",
        }))
      );
      setPublishAtLocal(toLocalInputValue(editing.publish_at));
      setExpiresAtLocal(toLocalInputValue(editing.expires_at));
      setRequireReack(false);
      setChangeNote("");
    } else {
      setTitle("");
      setContent("");
      setType("announcement");
      setPriority("medium");
      setRequiresAck(false);
      setAudience("all");
      setTargetRoles([]);
      setSelectedUsers([]);
      setPublishAtLocal(toLocalInputValue(new Date().toISOString()));
      setExpiresAtLocal("");
      setRequireReack(false);
      setChangeNote("");
    }
  }, [open, editing]);

  const targetAuthIds = useMemo(
    () => selectedUsers.map((u) => u._id),
    [selectedUsers]
  );

  const estimateQuery = useQuery({
    queryKey: [
      "announcement-audience-estimate",
      audience,
      targetRoles,
      targetAuthIds,
    ],
    queryFn: () =>
      adminAnnouncementService.estimateAudience({
        audience,
        target_roles: audience === "custom" ? targetRoles : [],
        target_auth_ids: audience === "custom" ? targetAuthIds : [],
      }),
    enabled: open,
  });

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedUserSearch(userSearch.trim());
    }, 250);
    return () => clearTimeout(timer);
  }, [userSearch]);

  const userSearchQuery = useQuery({
    queryKey: ["announcement-user-search", debouncedUserSearch],
    queryFn: ({ signal }) =>
      adminAnnouncementService.searchUsers(debouncedUserSearch, signal),
    enabled: open && audience === "custom",
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });

  const saveMutation = useMutation({
    mutationFn: async (publishNow: boolean) => {
      const pubIso = toUtcIso(publishAtLocal);
      const expIso = toUtcIso(expiresAtLocal);
      if (editing) {
        return adminAnnouncementService.update(editing._id, {
          title: title.trim(),
          content: content.trim(),
          type,
          priority,
          requires_ack: requiresAck,
          audience,
          target_roles: audience === "custom" ? targetRoles : [],
          target_auth_ids: audience === "custom" ? targetAuthIds : [],
          publish_at: pubIso,
          expires_at: expIso,
          clear_expires_at: !expIso,
          require_reack: requireReack,
          change_note: changeNote.trim() || undefined,
        });
      }
      return adminAnnouncementService.create({
        title: title.trim(),
        content: content.trim(),
        type,
        priority,
        requires_ack: requiresAck,
        audience,
        target_roles: audience === "custom" ? targetRoles : [],
        target_auth_ids: audience === "custom" ? targetAuthIds : [],
        publish_at: pubIso,
        expires_at: expIso,
        publish_now: publishNow,
      });
    },
    onSuccess: () => {
      onSaved();
      onClose();
    },
    onError: (err: Error) => {
      setErrorMsg(err.message || "Failed to save notice.");
    },
  });

  if (!open) return null;

  const estimatedAudience = estimateQuery.data?.data?.estimatedAudience ?? 0;
  const isPublishedEdit = editing?.status === "published";

  const toggleRole = (r: string) => {
    setTargetRoles((prev) =>
      prev.includes(r) ? prev.filter((item) => item !== r) : [...prev, r]
    );
  };

  const addUser = (u: AnnouncementTargetUserOption) => {
    setSelectedUsers((prev) =>
      prev.some((x) => x._id === u._id) ? prev : [...prev, u]
    );
  };

  return (
    <div className="fixed inset-0 z-50 bg-ink/45 flex items-center justify-center p-4">
      <div className="bg-canvas rounded-3xl w-full max-w-xl max-h-[90vh] flex flex-col overflow-hidden">
        <div className="flex items-center justify-between px-6 pt-5 pb-3">
          <h2 className="text-lg font-extrabold text-ink">
            {editing ? "Edit Notice" : "New Notice"}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="p-2 rounded-full bg-surface hover:bg-surface/70 text-ink-secondary"
            aria-label="Close"
          >
            <X className="w-4 h-4" strokeWidth={1.75} />
          </button>
        </div>

        <div className="px-6 py-2 overflow-y-auto space-y-3.5">
          {previewMode ? (
            <div className="space-y-3">
              <div className="rounded-2xl bg-surface p-4 space-y-2.5">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="font-semibold uppercase text-ink-secondary">
                    {type}
                  </span>
                  <span className="text-ink-secondary">·</span>
                  <span
                    className={`font-semibold capitalize ${
                      priority === "critical" ? "text-brand" : "text-ink"
                    }`}
                  >
                    {priority}
                  </span>
                  {requiresAck ? (
                    <>
                      <span className="text-ink-secondary">·</span>
                      <span className="font-semibold text-ink">
                        Ack required
                      </span>
                    </>
                  ) : null}
                </div>
                <h3 className="text-lg font-bold text-ink">{title}</h3>
                <div className="text-sm text-ink-secondary whitespace-pre-wrap leading-relaxed">
                  {content}
                </div>
              </div>

              <div className="rounded-2xl bg-surface px-4 py-3 flex items-center justify-between text-xs font-semibold text-ink">
                <span className="flex items-center gap-2 text-ink-secondary">
                  <Users className="w-4 h-4" strokeWidth={1.75} />
                  Target audience
                </span>
                <span className="tabular-nums font-bold">
                  {estimatedAudience} users
                </span>
              </div>

              {priority === "critical" && requiresAck ? (
                <div className="rounded-2xl bg-brand-tint px-4 py-2.5 text-xs font-semibold text-brand">
                  Critical notice with ack blocks app access until accepted.
                </div>
              ) : null}
            </div>
          ) : (
            <>
              <div>
                <label className="block text-xs font-semibold text-ink-secondary mb-1">
                  Title
                </label>
                <input
                  type="text"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Notice title"
                  className="w-full h-10 px-3.5 rounded-2xl bg-surface text-sm text-ink outline-none"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-ink-secondary mb-1">
                    Type
                  </label>
                  <select
                    value={type}
                    onChange={(e) => setType(e.target.value as AnnouncementType)}
                    className="w-full h-10 px-3 rounded-2xl bg-surface text-sm text-ink outline-none"
                  >
                    <option value="announcement">Announcement</option>
                    <option value="notification">Notification</option>
                    <option value="policy">Policy</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-ink-secondary mb-1">
                    Priority
                  </label>
                  <select
                    value={priority}
                    onChange={(e) =>
                      setPriority(e.target.value as AnnouncementPriority)
                    }
                    className="w-full h-10 px-3 rounded-2xl bg-surface text-sm text-ink outline-none"
                  >
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                    <option value="critical">Critical</option>
                  </select>
                </div>

                <div className="flex items-end pb-2">
                  <label className="inline-flex items-center gap-2 text-xs font-semibold text-ink cursor-pointer">
                    <input
                      type="checkbox"
                      checked={requiresAck}
                      onChange={(e) => setRequiresAck(e.target.checked)}
                      className="accent-brand w-4 h-4"
                    />
                    Require Ack
                  </label>
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-ink-secondary mb-1">
                  Message
                </label>
                <textarea
                  rows={4}
                  value={content}
                  onChange={(e) => setContent(e.target.value)}
                  placeholder="Write message..."
                  className="w-full p-3.5 rounded-2xl bg-surface text-sm text-ink outline-none leading-relaxed"
                />
              </div>

              <div className="rounded-2xl bg-surface p-3.5 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-ink">
                    Audience
                  </span>
                  <span className="text-xs font-semibold text-ink-secondary tabular-nums">
                    {estimatedAudience} users
                  </span>
                </div>

                <div className="flex gap-2">
                  {(["all", "custom"] as AnnouncementAudience[]).map((opt) => (
                    <button
                      key={opt}
                      type="button"
                      onClick={() => setAudience(opt)}
                      className={`px-3.5 py-1.5 rounded-full text-xs font-semibold transition ${
                        audience === opt
                          ? "bg-ink text-white"
                          : "bg-canvas text-ink-secondary"
                      }`}
                    >
                      {opt === "all" ? "All users" : "Custom"}
                    </button>
                  ))}
                </div>

                {audience === "custom" ? (
                  <div className="space-y-2.5 pt-1">
                    <div className="flex flex-wrap gap-1.5">
                      {ROLE_OPTIONS.map((r) => (
                        <button
                          key={r}
                          type="button"
                          onClick={() => toggleRole(r)}
                          className={`px-3 py-1 rounded-full text-xs font-semibold ${
                            targetRoles.includes(r)
                              ? "bg-brand text-white"
                              : "bg-canvas text-ink-secondary"
                          }`}
                        >
                          {r}
                        </button>
                      ))}
                    </div>

                    <div>
                      <input
                        type="text"
                        value={userSearch}
                        onChange={(e) => setUserSearch(e.target.value)}
                        placeholder="Search..."
                        className="w-full h-9 px-3 rounded-xl bg-canvas text-xs text-ink outline-none"
                      />
                      {selectedUsers.length > 0 ? (
                        <div className="flex flex-wrap gap-1.5 mt-2">
                          {selectedUsers.map((u) => {
                            const initial = (
                              u.name?.[0] ||
                              u.email?.[0] ||
                              "U"
                            ).toUpperCase();
                            return (
                              <span
                                key={u._id}
                                className="inline-flex items-center gap-1.5 pl-1 pr-2.5 py-0.5 rounded-full bg-canvas text-ink text-[11px] font-semibold"
                              >
                                <span className="w-5 h-5 rounded-full bg-surface overflow-hidden flex items-center justify-center shrink-0">
                                  {u.profile_image ? (
                                    <img
                                      src={u.profile_image}
                                      alt={u.name || u.email}
                                      width={20}
                                      height={20}
                                      className="w-5 h-5 object-cover"
                                    />
                                  ) : (
                                    <span className="text-[9px] font-extrabold text-brand">
                                      {initial}
                                    </span>
                                  )}
                                </span>
                                <span className="truncate max-w-[140px]">
                                  {u.name && u.name !== u._id
                                    ? u.name
                                    : u.email || u._id}
                                </span>
                                <button
                                  type="button"
                                  onClick={() =>
                                    setSelectedUsers((prev) =>
                                      prev.filter((x) => x._id !== u._id)
                                    )
                                  }
                                  className="text-ink-secondary hover:text-brand"
                                >
                                  ×
                                </button>
                              </span>
                            );
                          })}
                        </div>
                      ) : null}

                      {(userSearchQuery.data?.data ?? []).length > 0 ? (
                        <div className="mt-2 max-h-40 overflow-y-auto rounded-xl bg-canvas divide-y divide-surface">
                          {(userSearchQuery.data?.data ?? []).map((u) => {
                            const initial = (
                              u.name?.[0] ||
                              u.email?.[0] ||
                              "U"
                            ).toUpperCase();
                            return (
                              <button
                                key={u._id}
                                type="button"
                                onClick={() => addUser(u)}
                                className="w-full text-left px-3 py-2 text-xs hover:bg-surface/50 flex items-center justify-between gap-2"
                              >
                                <span className="flex items-center gap-2.5 min-w-0">
                                  <span className="w-7 h-7 rounded-full bg-surface overflow-hidden flex items-center justify-center shrink-0">
                                    {u.profile_image ? (
                                      <img
                                        src={u.profile_image}
                                        alt={u.name || u.email}
                                        width={28}
                                        height={28}
                                        className="w-7 h-7 object-cover"
                                      />
                                    ) : (
                                      <span className="text-[10px] font-extrabold text-brand">
                                        {initial}
                                      </span>
                                    )}
                                  </span>
                                  <span className="min-w-0">
                                    <span className="block font-semibold text-ink truncate">
                                      {u.name}
                                    </span>
                                    <span className="block text-[11px] text-ink-secondary font-normal truncate">
                                      {u.email}
                                    </span>
                                  </span>
                                </span>
                                <span className="text-[11px] font-semibold text-ink-secondary shrink-0">
                                  {u.role}
                                </span>
                              </button>
                            );
                          })}
                        </div>
                      ) : null}
                    </div>
                  </div>
                ) : null}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-ink-secondary mb-1">
                    Publish At
                  </label>
                  <input
                    type="datetime-local"
                    value={publishAtLocal}
                    onChange={(e) => setPublishAtLocal(e.target.value)}
                    className="w-full h-10 px-3 rounded-2xl bg-surface text-xs text-ink outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-ink-secondary mb-1">
                    Expires At (Optional)
                  </label>
                  <input
                    type="datetime-local"
                    value={expiresAtLocal}
                    onChange={(e) => setExpiresAtLocal(e.target.value)}
                    className="w-full h-10 px-3 rounded-2xl bg-surface text-xs text-ink outline-none"
                  />
                </div>
              </div>

              {isPublishedEdit ? (
                <div className="rounded-2xl bg-surface p-3.5 space-y-2">
                  <label className="inline-flex items-center gap-2 text-xs font-semibold text-ink cursor-pointer">
                    <input
                      type="checkbox"
                      checked={requireReack}
                      onChange={(e) => setRequireReack(e.target.checked)}
                      className="accent-brand w-4 h-4"
                    />
                    Require re-ack (bump to v{(editing?.version ?? 1) + 1})
                  </label>
                  <input
                    type="text"
                    value={changeNote}
                    onChange={(e) => setChangeNote(e.target.value)}
                    placeholder="Change note (optional)"
                    className="w-full h-9 px-3 rounded-xl bg-canvas text-xs text-ink outline-none"
                  />
                </div>
              ) : null}
            </>
          )}

          {errorMsg ? (
            <div className="rounded-2xl bg-brand-tint px-3.5 py-2 text-xs font-semibold text-brand">
              {errorMsg}
            </div>
          ) : null}
        </div>

        <div className="px-6 py-4 flex flex-wrap items-center justify-between gap-3">
          <button
            type="button"
            onClick={() => setPreviewMode((p) => !p)}
            className="inline-flex items-center gap-1.5 px-4 h-9 rounded-full bg-surface text-xs font-semibold text-ink"
          >
            <Eye className="w-3.5 h-3.5" strokeWidth={1.75} />
            {previewMode ? "Edit" : "Preview"}
          </button>

          <div className="flex items-center gap-2">
            {!editing ? (
              <>
                <button
                  type="button"
                  disabled={
                    saveMutation.isPending || !title.trim() || !content.trim()
                  }
                  onClick={() => saveMutation.mutate(false)}
                  className="px-4 h-9 rounded-full bg-surface text-xs font-semibold text-ink disabled:opacity-50"
                >
                  Save Draft
                </button>
                <button
                  type="button"
                  disabled={
                    saveMutation.isPending ||
                    !title.trim() ||
                    !content.trim() ||
                    estimatedAudience <= 0
                  }
                  onClick={() => saveMutation.mutate(true)}
                  className="inline-flex items-center gap-1.5 px-4 h-9 rounded-full bg-brand hover:bg-brand-hover text-white text-xs font-semibold disabled:opacity-50"
                >
                  <Send className="w-3.5 h-3.5" strokeWidth={1.75} />
                  {saveMutation.isPending ? "Publishing..." : "Publish"}
                </button>
              </>
            ) : (
              <button
                type="button"
                disabled={
                  saveMutation.isPending || !title.trim() || !content.trim()
                }
                onClick={() => saveMutation.mutate(false)}
                className="px-5 h-9 rounded-full bg-brand hover:bg-brand-hover text-white text-xs font-semibold disabled:opacity-50"
              >
                {saveMutation.isPending ? "Saving..." : "Save"}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
