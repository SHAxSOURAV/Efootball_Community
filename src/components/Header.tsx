"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  ChevronDown,
  FileText,
  LogOut,
  Menu,
  UserCog,
} from "lucide-react";
import { AdminNotifications } from "@/components/AdminNotifications";
import { adminAuthService, adminStatsService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";

interface HeaderProps {
  onOpenMobileMenu?: () => void;
}

export function Header({ onOpenMobileMenu }: HeaderProps) {
  const router = useRouter();
  const menuRef = useRef<HTMLDivElement | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);

  const accessToken = useAdminAuthStore((s) => s.accessToken);
  const refreshToken = useAdminAuthStore((s) => s.refreshToken);
  const profile = useAdminAuthStore((s) => s.profile);
  const role = useAdminAuthStore((s) => s.role);
  const setProfile = useAdminAuthStore((s) => s.setProfile);
  const clearSession = useAdminAuthStore((s) => s.clearSession);

  const { data: health } = useQuery({
    queryKey: ["backend-health"],
    queryFn: adminStatsService.getHealth,
    refetchInterval: 30_000,
  });

  const profileQuery = useQuery({
    queryKey: ["admin-profile"],
    queryFn: adminAuthService.getAdminProfile,
    enabled: Boolean(accessToken),
  });

  useEffect(() => {
    if (profileQuery.data?.data) {
      setProfile(profileQuery.data.data);
    }
  }, [profileQuery.data, setProfile]);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    const handleEscape = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMenuOpen(false);
    };
    document.addEventListener("mousedown", handleClickOutside);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
      document.removeEventListener("keydown", handleEscape);
    };
  }, []);

  const handleSignOut = async () => {
    setMenuOpen(false);
    try {
      await adminAuthService.logout(refreshToken);
    } catch {
      // Clear local session regardless of server revoke status
    } finally {
      clearSession();
      router.replace("/login");
    }
  };

  const activeProfile = profileQuery.data?.data ?? profile;
  const displayName =
    activeProfile?.name ||
    activeProfile?.authId?.name ||
    activeProfile?.email ||
    "Admin";
  const displayEmail =
    activeProfile?.email || activeProfile?.authId?.email || "";
  const avatarSrc = activeProfile?.profile_image || null;
  const initial = displayName.trim().charAt(0).toUpperCase() || "A";
  const isHealthy = health?.status === "ok";

  return (
    <header className="h-20 bg-canvas flex items-center justify-between px-6 lg:px-10">
      <div className="flex items-center gap-3">
        {onOpenMobileMenu ? (
          <button
            type="button"
            onClick={onOpenMobileMenu}
            className="lg:hidden p-2.5 rounded-full bg-surface text-ink hover:bg-brand-tint hover:text-brand transition-colors"
            aria-label="Open menu"
          >
            <Menu className="w-5 h-5" strokeWidth={1.75} />
          </button>
        ) : null}

        <div
          className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-full text-xs font-semibold whitespace-nowrap ${
            isHealthy ? "bg-surface text-ink" : "bg-brand-tint text-brand"
          }`}
        >
          <span className="relative flex h-2 w-2 shrink-0">
            <span
              className={`relative inline-flex rounded-full h-2 w-2 ${
                isHealthy ? "bg-teal-text" : "bg-brand"
              }`}
            />
          </span>
          <span>{isHealthy ? "Online" : "Offline"}</span>
          {isHealthy && health?.components?.database?.latency_ms ? (
            <>
              <span className="h-3 w-px bg-ink/10 hidden sm:inline-block" />
              <span className="text-[11px] font-medium text-ink-secondary tabular-nums hidden sm:inline">
                {Math.round(health.components.database.latency_ms)}ms
              </span>
            </>
          ) : null}
        </div>
      </div>

      <div className="flex items-center gap-3">
        <AdminNotifications />
        {role ? (
          <span className="hidden sm:inline-flex px-3 py-1 rounded-full bg-surface text-xs font-semibold text-ink-secondary">
            {role}
          </span>
        ) : null}

        <div className="relative" ref={menuRef}>
          <button
            type="button"
            onClick={() => setMenuOpen((prev) => !prev)}
            aria-expanded={menuOpen}
            aria-haspopup="menu"
            className="flex items-center gap-2.5 bg-surface hover:bg-surface/80 px-3 py-1.5 rounded-full transition-colors"
          >
            {avatarSrc ? (
              <img
                src={avatarSrc}
                alt={displayName}
                className="w-7 h-7 rounded-full object-cover"
              />
            ) : (
              <div className="w-7 h-7 rounded-full bg-brand-tint text-brand flex items-center justify-center font-bold text-xs">
                {initial}
              </div>
            )}
            <span className="text-sm font-semibold text-ink max-w-[160px] truncate">
              {displayName}
            </span>
            <ChevronDown
              className={`w-4 h-4 text-ink-secondary transition-transform ${
                menuOpen ? "rotate-180" : ""
              }`}
              strokeWidth={1.75}
            />
          </button>

          {menuOpen ? (
            <div
              role="menu"
              className="absolute right-0 mt-2 w-64 rounded-3xl bg-canvas shadow-xl ring-1 ring-ink/5 p-2 z-50"
            >
              <div className="px-3.5 py-3 rounded-2xl bg-surface mb-1.5">
                <p className="text-sm font-bold text-ink truncate">
                  {displayName}
                </p>
                {displayEmail ? (
                  <p className="text-xs text-ink-secondary truncate mt-0.5">
                    {displayEmail}
                  </p>
                ) : null}
              </div>

              <Link
                href="/profile"
                onClick={() => setMenuOpen(false)}
                role="menuitem"
                className="flex items-center gap-2.5 px-3.5 py-2.5 rounded-2xl text-xs font-semibold text-ink hover:bg-surface transition-colors"
              >
                <UserCog className="w-4 h-4 text-brand" strokeWidth={1.75} />
                Profile &amp; Password
              </Link>

              <Link
                href="/settings"
                onClick={() => setMenuOpen(false)}
                role="menuitem"
                className="flex items-center gap-2.5 px-3.5 py-2.5 rounded-2xl text-xs font-semibold text-ink hover:bg-surface transition-colors"
              >
                <FileText
                  className="w-4 h-4 text-ink-secondary"
                  strokeWidth={1.75}
                />
                Legal &amp; Settings
              </Link>

              <div className="my-1 border-t border-surface" />

              <button
                type="button"
                onClick={handleSignOut}
                role="menuitem"
                className="w-full flex items-center gap-2.5 px-3.5 py-2.5 rounded-2xl text-xs font-semibold text-brand hover:bg-brand-tint transition-colors"
              >
                <LogOut className="w-4 h-4" strokeWidth={1.75} />
                Sign Out
              </button>
            </div>
          ) : null}
        </div>
      </div>
    </header>
  );
}
