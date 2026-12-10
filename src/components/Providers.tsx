"use client";

import { useEffect, useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { usePathname, useRouter } from "next/navigation";
import { useAdminAuthStore } from "@/store/authStore";

function AdminAuthGuard({ children }: { children: React.ReactNode }) {
  const hydrated = useAdminAuthStore((s) => s.hydrated);
  const accessToken = useAdminAuthStore((s) => s.accessToken);
  const hydrate = useAdminAuthStore((s) => s.hydrate);
  const pathname = usePathname();
  const router = useRouter();

  useEffect(() => {
    hydrate();
  }, [hydrate]);

  useEffect(() => {
    if (!hydrated) return;
    const isLoginRoute = pathname === "/login";
    if (!accessToken && !isLoginRoute) {
      router.replace("/login");
    } else if (accessToken && isLoginRoute) {
      router.replace("/");
    }
  }, [hydrated, accessToken, pathname, router]);

  if (!hydrated) {
    return (
      <div className="min-h-screen bg-canvas flex items-center justify-center">
        <div className="flex items-center gap-3 text-sm font-medium text-ink-secondary">
          <span className="h-2.5 w-2.5 rounded-full bg-brand animate-pulse" />
          Initializing Admin Console...
        </div>
      </div>
    );
  }

  return <>{children}</>;
}

export function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 60 * 1000,
            gcTime: 10 * 60 * 1000,
            retry: 1,
            refetchOnWindowFocus: false,
          },
        },
      })
  );

  return (
    <QueryClientProvider client={queryClient}>
      <AdminAuthGuard>{children}</AdminAuthGuard>
    </QueryClientProvider>
  );
}
