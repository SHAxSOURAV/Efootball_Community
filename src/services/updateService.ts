import * as Application from "expo-application";
import Constants from "expo-constants";
import { Directory, File, Paths } from "expo-file-system";
import * as IntentLauncher from "expo-intent-launcher";
import { Linking, Platform } from "react-native";
import { apiClient } from "@/services/api";
import { ApiResponse, AppVersionCheckData } from "@/types";

const APK_MIME = "application/vnd.android.package-archive";
const APK_CACHE_PREFIX = "efootball-update-v";
const FLAG_GRANT_READ_URI_PERMISSION = 1;
const FLAG_ACTIVITY_NEW_TASK = 268435456;

function deleteFileQuietly(file: File): void {
  try {
    if (file.exists) {
      file.delete();
    }
  } catch {
    // Ignore stale cache cleanup failures
  }
}

function pruneOldUpdateApks(keepFileName: string): void {
  try {
    const cacheDir = new Directory(Paths.cache);
    for (const entry of cacheDir.list()) {
      if (
        entry instanceof File &&
        entry.name.startsWith(APK_CACHE_PREFIX) &&
        entry.name.endsWith(".apk") &&
        entry.name !== keepFileName
      ) {
        deleteFileQuietly(entry);
      }
    }
  } catch {
    // Cache pruning is best-effort
  }
}

export async function openUnknownAppSourcesSettings(): Promise<void> {
  if (Platform.OS !== "android") return;
  const appId = Application.applicationId;
  await IntentLauncher.startActivityAsync(
    IntentLauncher.ActivityAction.MANAGE_UNKNOWN_APP_SOURCES,
    appId ? { data: `package:${appId}` } : undefined
  );
}

export interface InstalledAppInfo {
  platform: "android" | "ios";
  versionName: string;
  versionCode: number;
}

export function getInstalledAppVersion(): InstalledAppInfo {
  const platform: "android" | "ios" =
    Platform.OS === "ios" ? "ios" : "android";
  const versionName =
    Application.nativeApplicationVersion ||
    Constants.expoConfig?.version ||
    "1.0.1";
  const nativeCode = Number(Application.nativeBuildVersion);
  const configCode = Number(Constants.expoConfig?.android?.versionCode);
  const versionCode =
    Number.isFinite(nativeCode) && nativeCode > 0
      ? Math.floor(nativeCode)
      : Number.isFinite(configCode) && configCode > 0
      ? Math.floor(configCode)
      : 1;

  return { platform, versionName, versionCode };
}

export async function checkAppVersion(): Promise<AppVersionCheckData> {
  const { platform, versionCode } = getInstalledAppVersion();
  const res = await apiClient.get<ApiResponse<AppVersionCheckData>>(
    "/app-version",
    {
      params: { platform, versionCode },
    }
  );
  return res.data.data;
}

export type InstallPhase = "downloading" | "verifying" | "installing";

export interface DownloadInstallHandle {
  promise: Promise<void>;
  cancel: () => void;
}

async function launchAndroidApkInstaller(destFile: File): Promise<void> {
  try {
    await destFile.preview({ mimeType: APK_MIME });
    return;
  } catch {
    // Fallback to explicit Android Intent with content:// URI + read/new-task flags
  }

  await IntentLauncher.startActivityAsync("android.intent.action.VIEW", {
    data: destFile.contentUri,
    flags: FLAG_GRANT_READ_URI_PERMISSION | FLAG_ACTIVITY_NEW_TASK,
    type: APK_MIME,
  });
}

export function startUpdateDownloadAndInstall(params: {
  downloadUrl: string;
  versionCode: number;
  expectedSha256?: string;
  onProgress?: (percent: number) => void;
  onPhase?: (phase: InstallPhase) => void;
}): DownloadInstallHandle {
  let activeTask: ReturnType<typeof File.createDownloadTask> | null = null;
  let cancelled = false;

  const promise = (async () => {
    if (!/^https?:\/\//i.test(params.downloadUrl || "")) {
      throw new Error("Invalid download URL.");
    }

    if (Platform.OS !== "android") {
      await Linking.openURL(params.downloadUrl);
      return;
    }

    const fileName = `${APK_CACHE_PREFIX}${params.versionCode}.apk`;
    pruneOldUpdateApks(fileName);
    const destFile = new File(Paths.cache, fileName);

    const expectedHash = (params.expectedSha256 || "").trim().toLowerCase();
    let alreadyVerified = false;

    if (destFile.exists && expectedHash) {
      try {
        params.onPhase?.("verifying");
        const existingHash = (await destFile.digest("SHA-256")).toLowerCase();
        if (existingHash === expectedHash) {
          alreadyVerified = true;
        } else {
          deleteFileQuietly(destFile);
        }
      } catch {
        deleteFileQuietly(destFile);
      }
    } else if (destFile.exists) {
      deleteFileQuietly(destFile);
    }

    if (!alreadyVerified) {
      params.onPhase?.("downloading");
      params.onProgress?.(0);

      activeTask = File.createDownloadTask(params.downloadUrl, destFile, {
        onProgress: ({ bytesWritten, totalBytes }) => {
          if (totalBytes > 0) {
            const pct = Math.min(
              100,
              Math.max(0, Math.round((bytesWritten / totalBytes) * 100))
            );
            params.onProgress?.(pct);
          }
        },
      });

      let downloaded: File | null = null;
      try {
        downloaded = await activeTask.downloadAsync();
      } catch (err) {
        deleteFileQuietly(destFile);
        throw err;
      }

      if (cancelled || !downloaded) {
        deleteFileQuietly(destFile);
        throw new Error("Download cancelled");
      }

      if (expectedHash) {
        params.onPhase?.("verifying");
        const actualHash = (await downloaded.digest("SHA-256")).toLowerCase();
        if (actualHash !== expectedHash) {
          deleteFileQuietly(downloaded);
          throw new Error("File check failed. Retry download.");
        }
      }
    }

    params.onPhase?.("installing");
    await launchAndroidApkInstaller(destFile);
  })();

  return {
    promise,
    cancel: () => {
      cancelled = true;
      activeTask?.cancel();
    },
  };
}
