"use client";

import { useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ShieldCheck, X } from "lucide-react";
import { AdminPostList } from "@/components/AdminPostList";
import { DashboardShell } from "@/components/DashboardShell";
import { adminUserService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";
import { formatLocalDateTime } from "@/utils/dateTime";

function formatLabel(value?: string | null): string {
  if (!value) return "Not set";
  return value
    .toLowerCase()
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-4 py-3 border-b border-surface last:border-b-0">
      <span className="text-xs font-semibold uppercase tracking-wider text-ink-secondary">
        {label}
      </span>
      <span className="text-sm font-semibold text-ink text-right break-all">
        {value}
      </span>
    </div>
  );
}

export default function UserDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const accessToken = useAdminAuthStore((s) => s.accessToken);
  const userId = params?.id ?? "";
  const [zoomGamePlan, setZoomGamePlan] = useState(false);

  const detailQuery = useQuery({
    queryKey: ["admin-user-detail", userId],
    queryFn: () => adminUserService.getUserById(userId),
    enabled: Boolean(accessToken && userId),
  });

  const user = detailQuery.data?.data;
  const initials = (user?.name?.[0] || user?.email?.[0] || "U").toUpperCase();

  return (
    <DashboardShell>
      <div className="mb-6 flex items-center gap-3">
        <button
          type="button"
          onClick={() => router.push("/users")}
          className="w-10 h-10 rounded-full bg-surface hover:bg-brand-tint hover:text-brand flex items-center justify-center transition"
          aria-label="Back to users"
        >
          <ArrowLeft className="w-4 h-4" />
        </button>
        <div>
          <h1 className="text-2xl font-extrabold tracking-tight text-ink">
            User Profile Details
          </h1>
          <p className="text-xs text-ink-secondary">
            Full account, eFootball preferences, and moderation metadata
          </p>
        </div>
      </div>

      {detailQuery.isLoading ? (
        <div className="rounded-3xl bg-surface p-10 text-center text-sm text-ink-secondary">
          Loading user profile...
        </div>
      ) : detailQuery.isError || !user ? (
        <div className="rounded-3xl bg-brand-tint p-6 text-sm font-semibold text-brand">
          {(detailQuery.error as Error)?.message || "Could not load user profile."}
        </div>
      ) : (
        <div className="space-y-6">
          {/* Header Card */}
          <div className="rounded-3xl bg-surface p-6 flex flex-col sm:flex-row sm:items-center gap-5">
            <div className="w-32 h-32 rounded-3xl bg-canvas overflow-hidden shrink-0 flex items-center justify-center">
              {user.profile_image ? (
                <img
                  src={user.profile_image}
                  alt={user.name || user.email}
                  width={128}
                  height={128}
                  className="w-32 h-32 object-cover"
                />
              ) : (
                <span className="text-4xl font-extrabold text-brand">
                  {initials}
                </span>
              )}
            </div>
            <div className="flex-1 min-w-0">
              <h2 className="text-xl font-extrabold text-ink truncate">
                {user.name || "Unnamed User"}
              </h2>
              <p className="text-sm text-ink-secondary truncate">{user.email}</p>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <span className="px-3 py-1 rounded-full bg-canvas text-xs font-semibold text-ink">
                  {user.role}
                </span>
                <span className="px-3 py-1 rounded-full bg-canvas text-xs font-semibold text-ink tabular-nums">
                  {user.postCount ?? 0} Posts
                </span>
                <span
                  className={`px-3 py-1 rounded-full text-xs font-semibold ${
                    user.status === "ACTIVE"
                      ? "bg-teal-bg text-teal-text"
                      : "bg-brand-tint text-brand"
                  }`}
                >
                  {user.status}
                </span>
                {user.isVerified ? (
                  <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-teal-bg text-teal-text text-xs font-semibold">
                    <ShieldCheck className="w-3.5 h-3.5" /> Verified
                  </span>
                ) : (
                  <span className="px-3 py-1 rounded-full bg-canvas text-ink-secondary text-xs font-semibold">
                    Unverified
                  </span>
                )}
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Game Plan */}
            <div className="rounded-3xl bg-surface p-6">
              <h3 className="text-sm font-bold text-ink mb-3">
                Game Plan Picture
              </h3>
              {user.game_plan_image ? (
                <button
                  type="button"
                  onClick={() => setZoomGamePlan(true)}
                  className="w-full h-56 rounded-2xl overflow-hidden bg-canvas block cursor-zoom-in"
                >
                  <img
                    src={user.game_plan_image}
                    alt="Game Plan"
                    className="w-full h-full object-cover"
                  />
                </button>
              ) : (
                <div className="w-full h-56 rounded-2xl bg-canvas flex items-center justify-center text-xs font-semibold text-ink-secondary">
                  No game plan image uploaded
                </div>
              )}
            </div>

            {/* Player & Personal Info */}
            <div className="rounded-3xl bg-surface p-6">
              <h3 className="text-sm font-bold text-ink mb-2">
                Player &amp; Personal Info
              </h3>
              <div className="rounded-2xl bg-canvas px-4">
                <DetailRow label="Contact" value={user.phoneNumber || "Not set"} />
                <DetailRow label="Gender" value={formatLabel(user.gender)} />
                <DetailRow
                  label="Date of Birth"
                  value={user.dateOfBirth || "Not set"}
                />
                <DetailRow
                  label="Play Style"
                  value={formatLabel(user.playStyle)}
                />
                <DetailRow
                  label="Favorite Player"
                  value={user.favoritePlayer || "Not set"}
                />
                <DetailRow
                  label="Favorite Formation"
                  value={user.favoriteFormation || "Not set"}
                />
                <DetailRow label="Address" value={user.address || "Not set"} />
                <DetailRow
                  label="Profile Completed"
                  value={user.profileCompleted ? "Yes" : "No"}
                />
              </div>
            </div>
          </div>

          {/* Account & Moderation Metadata */}
          <div className="rounded-3xl bg-surface p-6">
            <h3 className="text-sm font-bold text-ink mb-2">
              Account &amp; Moderation Info
            </h3>
            <div className="rounded-2xl bg-canvas px-4">
              <DetailRow label="Auth ID" value={user.authId} />
              <DetailRow label="Profile ID" value={user.profileId || "—"} />
              <DetailRow
                label="Auth Provider"
                value={formatLabel(user.authProvider)}
              />
              <DetailRow label="Online" value={user.isOnline ? "Yes" : "No"} />
              <DetailRow
                label="Failed Login Attempts"
                value={String(user.failedLoginAttempts ?? 0)}
              />
              <DetailRow label="Ban Reason" value={user.banReason || "—"} />
              <DetailRow
                label="Banned At"
                value={formatLocalDateTime(user.bannedAt)}
              />
              <DetailRow
                label="Ban Expires At"
                value={formatLocalDateTime(user.banExpiresAt)}
              />
              <DetailRow
                label="Banned By"
                value={
                  user.bannedBy?.email ||
                  user.bannedBy?.name ||
                  user.bannedBy?.authId ||
                  "—"
                }
              />
              <DetailRow
                label="Created At"
                value={formatLocalDateTime(user.createdAt)}
              />
              <DetailRow
                label="Updated At"
                value={formatLocalDateTime(user.updatedAt)}
              />
            </div>
          </div>

          {/* User Posts & Moderation */}
          <div>
            <h3 className="text-lg font-extrabold text-ink mb-3">
              User Posts ({user.postCount ?? 0})
            </h3>
            <AdminPostList authorId={user.authId} showAuthorLink={false} />
          </div>
        </div>
      )}

      {zoomGamePlan && user?.game_plan_image ? (
        <div
          onClick={() => setZoomGamePlan(false)}
          className="fixed inset-0 z-50 bg-black/90 flex items-center justify-center p-6"
        >
          <button
            type="button"
            onClick={() => setZoomGamePlan(false)}
            className="absolute top-5 right-5 w-10 h-10 rounded-full bg-white/15 text-white flex items-center justify-center hover:bg-white/25"
            aria-label="Close full image"
          >
            <X className="w-5 h-5" />
          </button>
          <img
            src={user.game_plan_image}
            alt="Game Plan Full"
            className="max-w-full max-h-[88vh] object-contain rounded-2xl"
          />
        </div>
      ) : null}
    </DashboardShell>
  );
}
