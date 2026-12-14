"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  Coins,
  FileText,
  Gift,
  History,
  LayoutDashboard,
  LogOut,
  Megaphone,
  MessageCircle,
  MessageSquare,
  Newspaper,
  Scale,
  Server,
  Smartphone,
  UserCog,
  Users,
  X,
} from "lucide-react";
import { adminAuthService, adminChatService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";

interface SidebarProps {
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
}

const navItems = [
  { name: "Overview", href: "/", icon: LayoutDashboard },
  { name: "Users", href: "/users", icon: Users },
  { name: "Coins", href: "/coins", icon: Coins },
  { name: "Giveaway", href: "/giveaways", icon: Gift },
  { name: "Winner Chats", href: "/chats", icon: MessageCircle },
  { name: "Buy & Sell Chats", href: "/marketplace", icon: Scale },
  { name: "Posts", href: "/posts", icon: Newspaper },
  { name: "Announcements", href: "/announcements", icon: Megaphone },
  { name: "App Releases", href: "/releases", icon: Smartphone },
  { name: "Audit Logs", href: "/audit-logs", icon: History },
  { name: "Feedback", href: "/feedback", icon: MessageSquare },
  { name: "Infra & APIs", href: "/third-party", icon: Server },
  { name: "My Profile", href: "/profile", icon: UserCog },
  { name: "Legal & Settings", href: "/settings", icon: FileText },
];

export function Sidebar({ mobileOpen = false, onCloseMobile }: SidebarProps) {
  const pathname = usePathname();
  const router = useRouter();
  const accessToken = useAdminAuthStore((s) => s.accessToken);
  const refreshToken = useAdminAuthStore((s) => s.refreshToken);
  const clearSession = useAdminAuthStore((s) => s.clearSession);

  const unreadQuery = useQuery({
    queryKey: ["admin-chat-unread-count"],
    queryFn: async () => (await adminChatService.getUnreadCount()).data,
    enabled: Boolean(accessToken),
    refetchInterval: 15_000,
    staleTime: 5_000,
  });
  const unreadChatCount = unreadQuery.data?.unreadCount ?? 0;

  const handleSignOut = async () => {
    try {
      await adminAuthService.logout(refreshToken);
    } catch {
      // Clear local session regardless of server revoke status
    } finally {
      clearSession();
      router.replace("/login");
    }
  };

  const content = (
    <aside className="w-64 bg-surface/70 h-screen flex flex-col p-5 overflow-y-auto">
      <div className="flex items-center justify-between px-2 pt-1 pb-6">
        <Link href="/" className="flex items-center gap-3" onClick={onCloseMobile}>
          <Image
            src="/logo-landscape.png"
            alt="ECommunity"
            width={150}
            height={100}
            className="h-10 w-auto object-contain"
            priority
          />
        </Link>
        {onCloseMobile ? (
          <button
            type="button"
            onClick={onCloseMobile}
            className="lg:hidden p-2 rounded-full hover:bg-canvas text-ink-secondary"
            aria-label="Close navigation"
          >
            <X className="w-4 h-4" strokeWidth={1.75} />
          </button>
        ) : null}
      </div>

      <nav className="flex-1 space-y-1.5">
        {navItems.map((item) => {
          const Icon = item.icon;
          const active =
            item.href === "/"
              ? pathname === "/"
              : pathname.startsWith(item.href);

          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={onCloseMobile}
              className={`flex items-center gap-3 px-4 py-3 rounded-full text-sm font-semibold transition-colors ${
                active
                  ? "bg-brand-tint text-brand"
                  : "text-ink-secondary hover:bg-canvas hover:text-ink"
              }`}
            >
              <Icon className="w-[18px] h-[18px]" strokeWidth={1.75} />
              <span className="flex-1">{item.name}</span>
              {item.href === "/chats" && unreadChatCount > 0 ? (
                <span className="px-2 py-0.5 rounded-full bg-brand text-white text-[11px] font-bold tabular-nums">
                  {unreadChatCount > 99 ? "99+" : unreadChatCount}
                </span>
              ) : null}
            </Link>
          );
        })}
      </nav>

      <div className="pt-4 mt-4 space-y-3">
        <button
          type="button"
          onClick={handleSignOut}
          className="w-full flex items-center gap-3 px-4 py-3 rounded-full text-sm font-semibold text-ink-secondary hover:bg-canvas hover:text-brand transition-colors"
        >
          <LogOut className="w-[18px] h-[18px]" strokeWidth={1.75} />
          Sign Out
        </button>
        <div className="px-4 text-xs text-ink-muted">
          ECommunity • v1.0.1 · Sadim Hasan
        </div>
      </div>
    </aside>
  );

  return (
    <>
      <div className="hidden lg:block shrink-0 sticky top-0 h-screen">{content}</div>

      {mobileOpen ? (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-ink/45"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <div className="relative z-10 bg-canvas">{content}</div>
        </div>
      ) : null}
    </>
  );
}
