"use client";

import { useEffect, useState } from "react";
import Image from "next/image";
import { useMutation } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { CheckCircle2, Eye, EyeOff, Loader2 } from "lucide-react";
import { adminAuthService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";

export default function LoginPage() {
  const router = useRouter();
  const setSession = useAdminAuthStore((s) => s.setSession);
  const clearSession = useAdminAuthStore((s) => s.clearSession);

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [errorText, setErrorText] = useState<string | null>(null);
  const [passwordChangedNotice, setPasswordChangedNotice] = useState(false);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const params = new URLSearchParams(window.location.search);
      if (params.get("passwordChanged") === "1") {
        setPasswordChangedNotice(true);
      }
    }
  }, []);

  const loginMutation = useMutation({
    mutationFn: async () => {
      const cleanedEmail = email.trim().toLowerCase();
      const signInRes = await adminAuthService.signIn({
        email: cleanedEmail,
        password,
      });

      const tokens = signInRes.data;
      if (!tokens?.accessToken) {
        throw new Error("Invalid sign-in response from server.");
      }

      // Temporarily store tokens so the interceptor attaches Bearer auth for /admin/profile
      setSession({
        accessToken: tokens.accessToken,
        refreshToken: tokens.refreshToken,
      });

      try {
        const profileRes = await adminAuthService.getAdminProfile();
        const profile = profileRes.data;
        const role = profile?.authId?.role ?? null;
        if (role !== "ADMIN" && role !== "SUPER_ADMIN") {
          clearSession();
          throw new Error("Admin or Super Admin privileges are required.");
        }
        setSession({
          accessToken: tokens.accessToken,
          refreshToken: tokens.refreshToken,
          profile,
          role,
        });
      } catch (err) {
        clearSession();
        if (err instanceof Error && err.message.includes("privileges")) {
          throw err;
        }
        throw new Error(
          "This account is not authorized as an Admin or Super Admin."
        );
      }
    },
    onSuccess: () => {
      router.replace("/");
    },
    onError: (err: Error) => {
      setErrorText(err.message || "Unable to sign in.");
    },
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!email.trim() || !password) {
      setErrorText("Please enter both email and password.");
      return;
    }
    setErrorText(null);
    loginMutation.mutate();
  };

  return (
    <div className="min-h-screen bg-canvas flex items-center justify-center px-6 py-12">
      <div className="w-full max-w-md">
        <div className="mb-8">
          <Image
            src="/logo-landscape.png"
            alt="Efootball Community"
            width={160}
            height={107}
            className="h-20 w-auto object-contain mb-5"
            priority
          />
          <h1 className="text-3xl font-extrabold tracking-tight text-ink">
            Admin Console
          </h1>
          <p className="text-sm text-ink-secondary mt-2">
            Sign in with your Admin or Super Admin account to manage Efootball Community.
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-5">
          <div>
            <label className="block text-sm font-semibold text-ink mb-2">
              Email
            </label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="admin@efootball.com"
              autoComplete="email"
              className="w-full h-[52px] px-4 rounded-2xl bg-surface text-ink text-sm placeholder:text-ink-muted outline-none ring-1 ring-transparent focus:ring-ink transition"
            />
          </div>

          <div>
            <label className="block text-sm font-semibold text-ink mb-2">
              Password
            </label>
            <div className="relative">
              <input
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter your password"
                autoComplete="current-password"
                className="w-full h-[52px] pl-4 pr-12 rounded-2xl bg-surface text-ink text-sm placeholder:text-ink-muted outline-none ring-1 ring-transparent focus:ring-ink transition"
              />
              <button
                type="button"
                onClick={() => setShowPassword((p) => !p)}
                aria-label={showPassword ? "Hide password" : "Show password"}
                className="absolute right-3 top-1/2 -translate-y-1/2 p-2 text-ink-secondary hover:text-ink"
              >
                {showPassword ? (
                  <EyeOff className="w-4 h-4" strokeWidth={1.75} />
                ) : (
                  <Eye className="w-4 h-4" strokeWidth={1.75} />
                )}
              </button>
            </div>
          </div>

          {passwordChangedNotice ? (
            <div className="rounded-2xl bg-teal-bg px-4 py-3 text-xs font-semibold text-teal-text flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              Password updated successfully. Please sign in with your new password.
            </div>
          ) : null}

          {errorText ? (
            <div className="rounded-2xl bg-brand-tint px-4 py-3 text-xs font-semibold text-brand">
              {errorText}
            </div>
          ) : null}

          <button
            type="submit"
            disabled={loginMutation.isPending || !email.trim() || !password}
            className="w-full h-[52px] rounded-full bg-brand hover:bg-brand-hover disabled:bg-surface disabled:text-ink-muted text-white text-sm font-bold transition flex items-center justify-center gap-2"
          >
            {loginMutation.isPending ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                Signing in...
              </>
            ) : (
              "Log In to Console"
            )}
          </button>
        </form>
      </div>
    </div>
  );
}
