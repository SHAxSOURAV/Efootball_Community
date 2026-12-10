"use client";

import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { Camera, Eye, EyeOff, Loader2, X } from "lucide-react";
import { DashboardShell } from "@/components/DashboardShell";
import { adminAuthService } from "@/services/admin_api";
import { useAdminAuthStore } from "@/store/authStore";

const MAX_IMAGE_BYTES = 5 * 1024 * 1024;
const ALLOWED_IMAGE_TYPES = new Set([
  "image/jpeg",
  "image/jpg",
  "image/png",
  "image/webp",
]);

function getPasswordStrength(pw: string): {
  score: number;
  label: string;
  color: string;
} {
  if (!pw) return { score: 0, label: "", color: "bg-canvas" };
  let score = 0;
  if (pw.length >= 8) score += 1;
  if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) score += 1;
  if (/\d/.test(pw)) score += 1;
  if (/[^A-Za-z0-9]/.test(pw)) score += 1;

  if (score <= 1) return { score: 1, label: "Weak", color: "bg-brand" };
  if (score === 2) return { score: 2, label: "Fair", color: "bg-amber-500" };
  if (score === 3) return { score: 3, label: "Good", color: "bg-teal-text" };
  return { score: 4, label: "Strong", color: "bg-teal-text" };
}

export default function ProfilePage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const accessToken = useAdminAuthStore((s) => s.accessToken);
  const storeProfile = useAdminAuthStore((s) => s.profile);
  const role = useAdminAuthStore((s) => s.role);
  const setProfile = useAdminAuthStore((s) => s.setProfile);
  const clearSession = useAdminAuthStore((s) => s.clearSession);

  const profileQuery = useQuery({
    queryKey: ["admin-profile"],
    queryFn: adminAuthService.getAdminProfile,
    enabled: Boolean(accessToken),
  });

  const activeProfile = profileQuery.data?.data ?? storeProfile;

  const [name, setName] = useState("");
  const [phoneNumber, setPhoneNumber] = useState("");
  const [address, setAddress] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [profileSuccess, setProfileSuccess] = useState<string | null>(null);
  const [profileError, setProfileError] = useState<string | null>(null);

  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showOldPw, setShowOldPw] = useState(false);
  const [showNewPw, setShowNewPw] = useState(false);
  const [showConfirmPw, setShowConfirmPw] = useState(false);
  const [pwSuccess, setPwSuccess] = useState<string | null>(null);
  const [pwError, setPwError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeProfile) return;
    setName(activeProfile.name || activeProfile.authId?.name || "");
    setPhoneNumber(activeProfile.phoneNumber || "");
    setAddress(activeProfile.address || "");
  }, [activeProfile]);

  useEffect(() => {
    if (profileQuery.data?.data) {
      setProfile(profileQuery.data.data);
    }
  }, [profileQuery.data, setProfile]);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    if (!ALLOWED_IMAGE_TYPES.has(file.type)) {
      setProfileError("Use JPG, PNG, or WebP.");
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      setProfileError("Max image size is 5 MB.");
      return;
    }

    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setProfileError(null);
    setProfileSuccess(null);
    setSelectedFile(file);
    setPreviewUrl(URL.createObjectURL(file));
  };

  const clearSelectedFile = () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setSelectedFile(null);
    setPreviewUrl(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const updateProfileMutation = useMutation({
    mutationFn: () =>
      adminAuthService.updateAdminProfile({
        name: name.trim(),
        phoneNumber: phoneNumber.trim(),
        address: address.trim(),
        profile_image: selectedFile,
      }),
    onSuccess: (res) => {
      setProfileError(null);
      setProfileSuccess("Saved.");
      if (res.data) {
        setProfile(res.data);
        queryClient.setQueryData(["admin-profile"], res);
      }
      clearSelectedFile();
    },
    onError: (err: Error) => {
      setProfileSuccess(null);
      setProfileError(err.message || "Update failed.");
    },
  });

  const changePasswordMutation = useMutation({
    mutationFn: () =>
      adminAuthService.changePassword({
        oldPassword,
        newPassword,
        confirmPassword,
      }),
    onSuccess: () => {
      setPwError(null);
      setPwSuccess("Password updated. Signing out...");
      setOldPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setTimeout(() => {
        clearSession();
        router.replace("/login?passwordChanged=1");
      }, 1500);
    },
    onError: (err: Error) => {
      setPwSuccess(null);
      setPwError(err.message || "Update failed.");
    },
  });

  const handleProfileSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setProfileSuccess(null);
    setProfileError(null);

    if (name.trim().length < 2) {
      setProfileError("Name must be at least 2 characters.");
      return;
    }

    updateProfileMutation.mutate();
  };

  const handlePasswordSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setPwSuccess(null);
    setPwError(null);

    if (!oldPassword) {
      setPwError("Current password required.");
      return;
    }
    if (newPassword.length < 8) {
      setPwError("Minimum 8 characters.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setPwError("Passwords do not match.");
      return;
    }
    if (oldPassword === newPassword) {
      setPwError("New password must be different.");
      return;
    }

    changePasswordMutation.mutate();
  };

  const displayName =
    activeProfile?.name ||
    activeProfile?.authId?.name ||
    activeProfile?.email ||
    "Admin";
  const displayEmail =
    activeProfile?.email || activeProfile?.authId?.email || "";
  const avatarSrc = previewUrl || activeProfile?.profile_image || null;
  const initial = displayName.trim().charAt(0).toUpperCase() || "A";
  const pwStrength = getPasswordStrength(newPassword);

  return (
    <DashboardShell>
      <div className="mb-6">
        <h1 className="text-2xl lg:text-3xl font-extrabold tracking-tight text-ink">
          My Profile
        </h1>
      </div>

      {/* Summary Card */}
      <div className="rounded-3xl bg-surface p-6 mb-6 flex flex-col sm:flex-row sm:items-center gap-5">
        <div className="relative w-20 h-20 shrink-0">
          {avatarSrc ? (
            <img
              src={avatarSrc}
              alt={displayName}
              className="w-20 h-20 rounded-full object-cover ring-4 ring-canvas"
            />
          ) : (
            <div className="w-20 h-20 rounded-full bg-brand-tint text-brand flex items-center justify-center text-2xl font-extrabold ring-4 ring-canvas">
              {initial}
            </div>
          )}

          <input
            ref={fileInputRef}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            onChange={handleFileChange}
            className="hidden"
            aria-label="Upload profile photo"
          />

          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="absolute bottom-0 right-0 w-8 h-8 rounded-full bg-brand hover:bg-brand-hover text-white flex items-center justify-center shadow-md transition"
            title="Change photo"
          >
            <Camera className="w-3.5 h-3.5" strokeWidth={2} />
          </button>
        </div>

        <div className="min-w-0">
          <h2 className="text-xl font-extrabold text-ink truncate">
            {displayName}
          </h2>
          <p className="text-sm text-ink-secondary mt-0.5 truncate">
            {displayEmail}
          </p>

          {selectedFile ? (
            <div className="inline-flex items-center gap-2 mt-2">
              <span className="px-3 py-1 rounded-full bg-canvas text-xs font-semibold text-ink">
                {selectedFile.name}
              </span>
              <button
                type="button"
                onClick={clearSelectedFile}
                className="p-1 rounded-full bg-canvas text-ink-secondary hover:text-brand transition"
                title="Remove"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          ) : null}
        </div>
      </div>

      {/* Main Grid */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        {/* Profile Form */}
        <div className="xl:col-span-7 rounded-3xl bg-surface p-6">
          <h3 className="text-base font-bold text-ink mb-5">Profile</h3>

          <form onSubmit={handleProfileSubmit} className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-semibold text-ink mb-1.5">
                  Name
                </label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Name"
                  required
                  minLength={2}
                  maxLength={80}
                  className="w-full h-11 px-4 rounded-2xl bg-canvas text-sm text-ink placeholder:text-ink-muted outline-none focus:ring-2 focus:ring-brand/20"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-ink mb-1.5">
                  Email
                </label>
                <input
                  type="email"
                  value={displayEmail}
                  disabled
                  className="w-full h-11 px-4 rounded-2xl bg-canvas/60 text-sm text-ink-secondary outline-none cursor-not-allowed opacity-75"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-semibold text-ink mb-1.5">
                  Phone
                </label>
                <input
                  type="tel"
                  value={phoneNumber}
                  onChange={(e) => setPhoneNumber(e.target.value)}
                  placeholder="+880 1XXX-XXXXXX"
                  maxLength={24}
                  className="w-full h-11 px-4 rounded-2xl bg-canvas text-sm text-ink placeholder:text-ink-muted outline-none focus:ring-2 focus:ring-brand/20"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-ink mb-1.5">
                  Address
                </label>
                <input
                  type="text"
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  placeholder="City, Country"
                  maxLength={200}
                  className="w-full h-11 px-4 rounded-2xl bg-canvas text-sm text-ink placeholder:text-ink-muted outline-none focus:ring-2 focus:ring-brand/20"
                />
              </div>
            </div>

            {profileSuccess ? (
              <div className="rounded-2xl bg-teal-bg px-4 py-2.5 text-xs font-semibold text-teal-text">
                {profileSuccess}
              </div>
            ) : null}

            {profileError ? (
              <div className="rounded-2xl bg-brand-tint px-4 py-2.5 text-xs font-semibold text-brand">
                {profileError}
              </div>
            ) : null}

            <div className="pt-1">
              <button
                type="submit"
                disabled={updateProfileMutation.isPending}
                className="px-6 h-11 rounded-full bg-brand hover:bg-brand-hover text-white text-sm font-bold inline-flex items-center gap-2 disabled:opacity-60 transition"
              >
                {updateProfileMutation.isPending ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    Saving...
                  </>
                ) : (
                  "Save Changes"
                )}
              </button>
            </div>
          </form>
        </div>

        {/* Password Form */}
        <div className="xl:col-span-5 rounded-3xl bg-surface p-6">
          <h3 className="text-base font-bold text-ink mb-5">Password</h3>

          <form onSubmit={handlePasswordSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-ink mb-1.5">
                Current
              </label>
              <div className="relative">
                <input
                  type={showOldPw ? "text" : "password"}
                  value={oldPassword}
                  onChange={(e) => setOldPassword(e.target.value)}
                  placeholder="Current password"
                  required
                  className="w-full h-11 pl-4 pr-11 rounded-2xl bg-canvas text-sm text-ink placeholder:text-ink-muted outline-none focus:ring-2 focus:ring-brand/20"
                />
                <button
                  type="button"
                  onClick={() => setShowOldPw((v) => !v)}
                  className="absolute right-3.5 top-1/2 -translate-y-1/2 text-ink-muted hover:text-ink"
                  aria-label={showOldPw ? "Hide password" : "Show password"}
                >
                  {showOldPw ? (
                    <EyeOff className="w-4 h-4" />
                  ) : (
                    <Eye className="w-4 h-4" />
                  )}
                </button>
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-ink mb-1.5">
                New
              </label>
              <div className="relative">
                <input
                  type={showNewPw ? "text" : "password"}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder="Min 8 characters"
                  required
                  minLength={8}
                  className="w-full h-11 pl-4 pr-11 rounded-2xl bg-canvas text-sm text-ink placeholder:text-ink-muted outline-none focus:ring-2 focus:ring-brand/20"
                />
                <button
                  type="button"
                  onClick={() => setShowNewPw((v) => !v)}
                  className="absolute right-3.5 top-1/2 -translate-y-1/2 text-ink-muted hover:text-ink"
                  aria-label={showNewPw ? "Hide password" : "Show password"}
                >
                  {showNewPw ? (
                    <EyeOff className="w-4 h-4" />
                  ) : (
                    <Eye className="w-4 h-4" />
                  )}
                </button>
              </div>

              {newPassword ? (
                <div className="mt-2 space-y-1">
                  <div className="grid grid-cols-4 gap-1.5">
                    {[1, 2, 3, 4].map((step) => (
                      <div
                        key={step}
                        className={`h-1.5 rounded-full transition-colors ${
                          pwStrength.score >= step
                            ? pwStrength.color
                            : "bg-canvas"
                        }`}
                      />
                    ))}
                  </div>
                  <p className="text-[11px] font-semibold text-ink-secondary">
                    {pwStrength.label}
                  </p>
                </div>
              ) : null}
            </div>

            <div>
              <label className="block text-xs font-semibold text-ink mb-1.5">
                Confirm
              </label>
              <div className="relative">
                <input
                  type={showConfirmPw ? "text" : "password"}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Confirm password"
                  required
                  minLength={8}
                  className="w-full h-11 pl-4 pr-11 rounded-2xl bg-canvas text-sm text-ink placeholder:text-ink-muted outline-none focus:ring-2 focus:ring-brand/20"
                />
                <button
                  type="button"
                  onClick={() => setShowConfirmPw((v) => !v)}
                  className="absolute right-3.5 top-1/2 -translate-y-1/2 text-ink-muted hover:text-ink"
                  aria-label={showConfirmPw ? "Hide password" : "Show password"}
                >
                  {showConfirmPw ? (
                    <EyeOff className="w-4 h-4" />
                  ) : (
                    <Eye className="w-4 h-4" />
                  )}
                </button>
              </div>
              {confirmPassword && newPassword !== confirmPassword ? (
                <p className="text-[11px] font-semibold text-brand mt-1">
                  Passwords do not match.
                </p>
              ) : null}
            </div>

            {pwSuccess ? (
              <div className="rounded-2xl bg-teal-bg px-4 py-2.5 text-xs font-semibold text-teal-text">
                {pwSuccess}
              </div>
            ) : null}

            {pwError ? (
              <div className="rounded-2xl bg-brand-tint px-4 py-2.5 text-xs font-semibold text-brand">
                {pwError}
              </div>
            ) : null}

            <div className="pt-1">
              <button
                type="submit"
                disabled={changePasswordMutation.isPending}
                className="w-full h-11 rounded-full bg-ink hover:bg-ink/90 text-white text-sm font-bold inline-flex items-center justify-center gap-2 disabled:opacity-60 transition"
              >
                {changePasswordMutation.isPending ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    Updating...
                  </>
                ) : (
                  "Update Password"
                )}
              </button>
            </div>
          </form>
        </div>
      </div>
    </DashboardShell>
  );
}
