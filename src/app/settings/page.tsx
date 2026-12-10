"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { DashboardShell } from "@/components/DashboardShell";
import {
  adminAuthService,
  legalAdminService,
} from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";
import { LegalDocType } from "@/types";

export default function SettingsPage() {
  const queryClient = useQueryClient();
  const accessToken = useAdminAuthStore((s) => s.accessToken);
  const role = useAdminAuthStore((s) => s.role);
  const isSuperAdmin = role === "SUPER_ADMIN";

  const [docType, setDocType] = useState<LegalDocType>("terms_and_conditions");
  const [title, setTitle] = useState("");
  const [version, setVersion] = useState("1.0.1");
  const [content, setContent] = useState("");
  const [requiresReconsent, setRequiresReconsent] = useState(false);
  const [legalSuccess, setLegalSuccess] = useState<string | null>(null);
  const [legalError, setLegalError] = useState<string | null>(null);

  const [adminName, setAdminName] = useState("");
  const [adminEmail, setAdminEmail] = useState("");
  const [adminPassword, setAdminPassword] = useState("");
  const [adminSuccess, setAdminSuccess] = useState<string | null>(null);
  const [adminError, setAdminError] = useState<string | null>(null);

  const activeBundleQuery = useQuery({
    queryKey: ["legal-active-bundle"],
    queryFn: legalAdminService.getActiveBundle,
    enabled: Boolean(accessToken),
  });

  const historyQuery = useQuery({
    queryKey: ["legal-history", docType],
    queryFn: () => legalAdminService.getHistory(docType),
    enabled: Boolean(accessToken && isSuperAdmin),
  });

  const activeDoc = activeBundleQuery.data?.data?.[docType];

  useEffect(() => {
    if (!activeDoc) return;
    setTitle(activeDoc.title);
    setContent(activeDoc.content);
  }, [activeDoc]);

  const publishMutation = useMutation({
    mutationFn: () =>
      legalAdminService.publish(docType, {
        title: title.trim() || undefined,
        version: version.trim(),
        content: content.trim(),
        requires_reconsent: requiresReconsent,
      }),
    onSuccess: (res) => {
      setLegalError(null);
      setLegalSuccess(`Published ${res.data.title} v${res.data.version}`);
      queryClient.invalidateQueries({ queryKey: ["legal-active-bundle"] });
      queryClient.invalidateQueries({ queryKey: ["legal-history", docType] });
    },
    onError: (err: Error) => {
      setLegalSuccess(null);
      setLegalError(err.message || "Failed to publish document.");
    },
  });

  const createAdminMutation = useMutation({
    mutationFn: adminAuthService.createAdmin,
    onSuccess: () => {
      setAdminError(null);
      setAdminSuccess(`Created admin account for ${adminEmail}`);
      setAdminName("");
      setAdminEmail("");
      setAdminPassword("");
      queryClient.invalidateQueries({ queryKey: ["admin-users"] });
    },
    onError: (err: Error) => {
      setAdminSuccess(null);
      setAdminError(err.message || "Failed to create admin.");
    },
  });

  return (
    <DashboardShell>
      <div className="mb-6">
        <h1 className="text-2xl lg:text-3xl font-extrabold tracking-tight text-ink">
          Legal &amp; Settings
        </h1>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        {/* Legal Docs */}
        <div className="xl:col-span-2 rounded-3xl bg-surface p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <h2 className="text-base font-bold text-ink">Legal Docs</h2>
              <span className="px-2.5 py-0.5 rounded-full bg-canvas text-xs font-semibold text-ink-secondary tabular-nums">
                v{activeDoc?.version ?? "1.0.0"}
              </span>
            </div>

            <div className="flex gap-1.5 bg-canvas p-1 rounded-full">
              {(["terms_and_conditions", "privacy_policy"] as LegalDocType[]).map(
                (type) => (
                  <button
                    key={type}
                    type="button"
                    onClick={() => {
                      setDocType(type);
                      setLegalSuccess(null);
                      setLegalError(null);
                    }}
                    className={`px-4 py-1.5 rounded-full text-xs font-semibold transition ${
                      docType === type
                        ? "bg-brand text-white"
                        : "text-ink-secondary hover:text-ink"
                    }`}
                  >
                    {type === "terms_and_conditions" ? "Terms" : "Privacy"}
                  </button>
                )
              )}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-ink mb-1.5">
                Title
              </label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                disabled={!isSuperAdmin}
                className="w-full h-11 px-4 rounded-2xl bg-canvas text-sm text-ink outline-none disabled:opacity-60"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-ink mb-1.5">
                Version
              </label>
              <input
                type="text"
                value={version}
                onChange={(e) => setVersion(e.target.value)}
                placeholder="1.0.1"
                disabled={!isSuperAdmin}
                className="w-full h-11 px-4 rounded-2xl bg-canvas text-sm text-ink outline-none disabled:opacity-60 tabular-nums"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-ink mb-1.5">
              Content
            </label>
            <textarea
              rows={7}
              value={content}
              onChange={(e) => setContent(e.target.value)}
              disabled={!isSuperAdmin}
              className="w-full p-4 rounded-2xl bg-canvas text-sm text-ink font-mono leading-relaxed outline-none disabled:opacity-60"
            />
          </div>

          <label className="inline-flex items-center gap-2 text-xs font-semibold text-ink cursor-pointer">
            <input
              type="checkbox"
              checked={requiresReconsent}
              onChange={(e) => setRequiresReconsent(e.target.checked)}
              disabled={!isSuperAdmin}
              className="accent-brand"
            />
            Require re-consent
          </label>

          {legalSuccess ? (
            <div className="rounded-2xl bg-teal-bg px-4 py-2.5 text-xs font-semibold text-teal-text">
              {legalSuccess}
            </div>
          ) : null}

          {legalError ? (
            <div className="rounded-2xl bg-brand-tint px-4 py-2.5 text-xs font-semibold text-brand">
              {legalError}
            </div>
          ) : null}

          {!isSuperAdmin ? (
            <div className="rounded-2xl bg-canvas px-4 py-2.5 text-xs font-semibold text-ink-secondary">
              Super Admin only.
            </div>
          ) : (
            <div>
              <button
                type="button"
                onClick={() => publishMutation.mutate()}
                disabled={publishMutation.isPending}
                className="px-6 h-11 rounded-full bg-brand hover:bg-brand-hover text-white text-sm font-bold disabled:opacity-60 transition"
              >
                {publishMutation.isPending ? "Publishing..." : "Publish"}
              </button>
            </div>
          )}
        </div>

        {/* Right Column: Create Admin & History */}
        <div className="space-y-6">
          <div className="rounded-3xl bg-surface p-6 space-y-4">
            <h2 className="text-base font-bold text-ink">Create Admin</h2>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                createAdminMutation.mutate({
                  name: adminName.trim(),
                  email: adminEmail.trim().toLowerCase(),
                  password: adminPassword,
                });
              }}
              className="space-y-3"
            >
              <input
                type="text"
                placeholder="Name"
                value={adminName}
                onChange={(e) => setAdminName(e.target.value)}
                disabled={!isSuperAdmin}
                className="w-full h-11 px-4 rounded-2xl bg-canvas text-sm text-ink placeholder:text-ink-muted outline-none disabled:opacity-60"
              />
              <input
                type="email"
                placeholder="Email"
                value={adminEmail}
                onChange={(e) => setAdminEmail(e.target.value)}
                disabled={!isSuperAdmin}
                className="w-full h-11 px-4 rounded-2xl bg-canvas text-sm text-ink placeholder:text-ink-muted outline-none disabled:opacity-60"
              />
              <input
                type="password"
                placeholder="Password"
                value={adminPassword}
                onChange={(e) => setAdminPassword(e.target.value)}
                disabled={!isSuperAdmin}
                className="w-full h-11 px-4 rounded-2xl bg-canvas text-sm text-ink placeholder:text-ink-muted outline-none disabled:opacity-60"
              />

              {adminSuccess ? (
                <div className="rounded-2xl bg-teal-bg px-3.5 py-2.5 text-xs font-semibold text-teal-text">
                  {adminSuccess}
                </div>
              ) : null}
              {adminError ? (
                <div className="rounded-2xl bg-brand-tint px-3.5 py-2.5 text-xs font-semibold text-brand">
                  {adminError}
                </div>
              ) : null}

              <button
                type="submit"
                disabled={
                  !isSuperAdmin ||
                  createAdminMutation.isPending ||
                  !adminName.trim() ||
                  !adminEmail.trim() ||
                  !adminPassword
                }
                className="w-full h-11 rounded-full bg-ink hover:bg-ink/90 text-white text-xs font-bold disabled:bg-canvas disabled:text-ink-muted transition"
              >
                {createAdminMutation.isPending ? "Creating..." : "Create"}
              </button>
            </form>
          </div>

          {isSuperAdmin ? (
            <div className="rounded-3xl bg-surface p-6">
              <h3 className="text-base font-bold text-ink mb-3">History</h3>
              <div className="space-y-2">
                {(historyQuery.data?.data ?? []).map((item) => (
                  <div
                    key={item._id ?? item.version}
                    className="rounded-2xl bg-canvas px-4 py-2.5 flex items-center justify-between"
                  >
                    <div className="flex items-center gap-2.5">
                      <span className="text-xs font-bold text-ink tabular-nums">
                        v{item.version}
                      </span>
                      <span className="text-[11px] text-ink-secondary">
                        {item.effective_date
                          ? new Date(item.effective_date).toLocaleDateString()
                          : ""}
                      </span>
                    </div>
                    <span
                      className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${
                        item.is_active
                          ? "bg-teal-bg text-teal-text"
                          : "bg-surface text-ink-muted"
                      }`}
                    >
                      {item.is_active ? "Active" : "Archived"}
                    </span>
                  </div>
                ))}
                {(historyQuery.data?.data ?? []).length === 0 ? (
                  <p className="text-xs text-ink-secondary">No versions yet.</p>
                ) : null}
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </DashboardShell>
  );
}
