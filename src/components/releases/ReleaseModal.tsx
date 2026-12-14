"use client";

import { useEffect, useState } from "react";
import { Upload, X } from "lucide-react";
import { adminReleaseService } from "@/services/admin_api";
import { AppReleaseRecord, ReleasePlatform } from "@/types";

interface Props {
  open: boolean;
  editing: AppReleaseRecord | null;
  onClose: () => void;
  onSaved: () => void;
}

async function computeFileSha256(file: File): Promise<string> {
  const buffer = await file.arrayBuffer();
  const hashBuffer = await crypto.subtle.digest("SHA-256", buffer);
  const bytes = new Uint8Array(hashBuffer);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

function formatBytes(bytes: number): string {
  if (bytes <= 0) return "0 MB";
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function ReleaseModal({ open, editing, onClose, onSaved }: Props) {
  const [platform, setPlatform] = useState<ReleasePlatform>("android");
  const [versionCode, setVersionCode] = useState("");
  const [versionName, setVersionName] = useState("");
  const [changelog, setChangelog] = useState("");
  const [forceUpdate, setForceUpdate] = useState(false);
  const [isActive, setIsActive] = useState(true);
  const [apkFile, setApkFile] = useState<File | null>(null);
  const [phase, setPhase] = useState<
    "idle" | "hashing" | "uploading" | "saving"
  >("idle");
  const [progress, setProgress] = useState(0);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    setPhase("idle");
    setProgress(0);
    setApkFile(null);
    if (editing) {
      setPlatform(editing.platform);
      setVersionCode(String(editing.versionCode));
      setVersionName(editing.versionName);
      setChangelog(editing.changelog);
      setForceUpdate(editing.forceUpdate);
      setIsActive(editing.isActive);
    } else {
      setPlatform("android");
      setVersionCode("");
      setVersionName("");
      setChangelog("");
      setForceUpdate(false);
      setIsActive(true);
    }
  }, [open, editing]);

  if (!open) return null;

  const busy = phase !== "idle";

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);

    if (!versionName.trim() || !changelog.trim()) {
      setErrorMsg("Version name and changelog are required.");
      return;
    }

    if (editing) {
      try {
        setPhase("saving");
        await adminReleaseService.update(editing._id, {
          versionName: versionName.trim(),
          changelog: changelog.trim(),
          forceUpdate,
          isActive,
        });
        onSaved();
        onClose();
      } catch (err) {
        const msg =
          err instanceof Error ? err.message : "Failed to update release.";
        setErrorMsg(msg);
      } finally {
        setPhase("idle");
      }
      return;
    }

    const parsedCode = Number(versionCode);
    if (!Number.isInteger(parsedCode) || parsedCode < 1) {
      setErrorMsg("Version code must be a positive number.");
      return;
    }
    if (!apkFile) {
      setErrorMsg("Select an APK file to upload.");
      return;
    }

    try {
      setPhase("hashing");
      setProgress(0);
      const sha256 = await computeFileSha256(apkFile);

      const contentType = "application/vnd.android.package-archive";
      const presign = await adminReleaseService.createUploadUrl({
        platform,
        versionCode: parsedCode,
        versionName: versionName.trim(),
        fileName: apkFile.name,
        fileSize: apkFile.size,
        contentType,
      });

      setPhase("uploading");
      await adminReleaseService.uploadToPresignedUrl(
        presign.data.uploadUrl,
        apkFile,
        presign.data.requiredHeaders,
        setProgress
      );

      setPhase("saving");
      await adminReleaseService.create({
        platform,
        versionCode: parsedCode,
        versionName: versionName.trim(),
        objectKey: presign.data.objectKey,
        sha256,
        fileSize: apkFile.size,
        changelog: changelog.trim(),
        forceUpdate,
        isActive,
      });

      onSaved();
      onClose();
    } catch (err) {
      const apiErr = err as { response?: { data?: { message?: string } }; message?: string };
      setErrorMsg(
        apiErr?.response?.data?.message ||
          apiErr?.message ||
          "Upload failed."
      );
    } finally {
      setPhase("idle");
    }
  };

  const buttonLabel =
    phase === "hashing"
      ? "Checking file..."
      : phase === "uploading"
      ? `Uploading ${progress}%`
      : phase === "saving"
      ? "Saving..."
      : editing
      ? "Save Changes"
      : "Upload & Publish";

  return (
    <div className="fixed inset-0 z-50 bg-ink/45 flex items-center justify-center p-4">
      <div className="bg-canvas rounded-3xl w-full max-w-lg p-6 max-h-[90vh] overflow-y-auto">
        <div className="flex items-center justify-between mb-5">
          <h2 className="text-xl font-extrabold text-ink">
            {editing ? "Edit Release" : "New App Release"}
          </h2>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="p-2 rounded-full bg-surface text-ink-secondary hover:text-ink"
            aria-label="Close modal"
          >
            <X className="w-4 h-4" strokeWidth={1.75} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          {!editing ? (
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-ink-secondary mb-1.5">
                  Platform
                </label>
                <select
                  value={platform}
                  onChange={(e) =>
                    setPlatform(e.target.value as ReleasePlatform)
                  }
                  disabled={busy}
                  className="w-full h-11 px-3.5 rounded-2xl bg-surface text-sm font-medium text-ink focus:outline-none"
                >
                  <option value="android">Android</option>
                  <option value="ios">iOS</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-ink-secondary mb-1.5">
                  Version Code
                </label>
                <input
                  type="number"
                  min={1}
                  placeholder="e.g. 2"
                  value={versionCode}
                  onChange={(e) => setVersionCode(e.target.value)}
                  disabled={busy}
                  className="w-full h-11 px-3.5 rounded-2xl bg-surface text-sm font-medium text-ink tabular-nums focus:outline-none"
                />
              </div>
            </div>
          ) : null}

          <div>
            <label className="block text-xs font-semibold text-ink-secondary mb-1.5">
              Version Name
            </label>
            <input
              type="text"
              placeholder="e.g. 1.1.0"
              value={versionName}
              onChange={(e) => setVersionName(e.target.value)}
              disabled={busy}
              className="w-full h-11 px-3.5 rounded-2xl bg-surface text-sm font-medium text-ink focus:outline-none"
            />
          </div>

          {!editing ? (
            <div>
              <label className="block text-xs font-semibold text-ink-secondary mb-1.5">
                APK Binary
              </label>
              <label className="flex items-center justify-between gap-3 px-4 py-3 rounded-2xl bg-surface cursor-pointer hover:bg-surface/80">
                <div className="flex items-center gap-3 min-w-0">
                  <div className="w-9 h-9 rounded-full bg-canvas flex items-center justify-center shrink-0">
                    <Upload className="w-4 h-4 text-ink" strokeWidth={1.75} />
                  </div>
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-ink truncate">
                      {apkFile ? apkFile.name : "Choose .apk file"}
                    </p>
                    <p className="text-xs text-ink-secondary tabular-nums">
                      {apkFile
                        ? formatBytes(apkFile.size)
                        : "Direct presigned upload"}
                    </p>
                  </div>
                </div>
                <input
                  type="file"
                  accept=".apk,application/vnd.android.package-archive"
                  disabled={busy}
                  onChange={(e) => setApkFile(e.target.files?.[0] ?? null)}
                  className="hidden"
                />
              </label>
            </div>
          ) : null}

          <div>
            <label className="block text-xs font-semibold text-ink-secondary mb-1.5">
              Changelog
            </label>
            <textarea
              rows={4}
              placeholder="One item per line&#10;Faster match lobby&#10;Fixed login flow"
              value={changelog}
              onChange={(e) => setChangelog(e.target.value)}
              disabled={busy}
              className="w-full p-3.5 rounded-2xl bg-surface text-sm text-ink focus:outline-none resize-none"
            />
          </div>

          <div className="flex flex-wrap gap-4 pt-1">
            <label className="flex items-center gap-2 text-sm font-medium text-ink cursor-pointer">
              <input
                type="checkbox"
                checked={forceUpdate}
                onChange={(e) => setForceUpdate(e.target.checked)}
                disabled={busy}
                className="accent-brand w-4 h-4"
              />
              Force update
            </label>
            <label className="flex items-center gap-2 text-sm font-medium text-ink cursor-pointer">
              <input
                type="checkbox"
                checked={isActive}
                onChange={(e) => setIsActive(e.target.checked)}
                disabled={busy}
                className="accent-brand w-4 h-4"
              />
              Active release
            </label>
          </div>

          {phase === "uploading" ? (
            <div className="space-y-1.5">
              <div className="h-2 w-full rounded-full bg-surface overflow-hidden">
                <div
                  className="h-full bg-brand transition-all duration-150"
                  style={{ width: `${progress}%` }}
                />
              </div>
              <p className="text-xs text-ink-secondary text-right tabular-nums">
                {progress}%
              </p>
            </div>
          ) : null}

          {errorMsg ? (
            <p className="text-xs font-medium text-brand">{errorMsg}</p>
          ) : null}

          <div className="flex items-center justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              disabled={busy}
              className="px-5 h-11 rounded-full bg-surface text-sm font-semibold text-ink"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={busy}
              className="px-6 h-11 rounded-full bg-brand hover:bg-brand-hover text-sm font-semibold text-white disabled:opacity-60"
            >
              {buttonLabel}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
