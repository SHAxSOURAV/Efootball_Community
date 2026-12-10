import { requireOptionalNativeModule } from "expo-modules-core";
import * as SecureStore from "expo-secure-store";
import { Platform } from "react-native";

const FALLBACK_DEVICE_ID_KEY = "efootball_fallback_device_id";
let cachedDeviceId: string | null = null;

function generateFallbackId(): string {
  const rand = Math.random().toString(36).slice(2, 10);
  const ts = Date.now().toString(36);
  return `dev-${Platform.OS}-${ts}-${rand}`;
}

/**
 * Retrieves Android's `Settings.Secure.ANDROID_ID` via `expo-application` when
 * available in the native binary, with a persistent SecureStore UUID fallback
 * so older dev clients or web previews never crash.
 */
export async function getDeviceFingerprint(): Promise<string> {
  if (cachedDeviceId) {
    return cachedDeviceId;
  }

  if (Platform.OS === "android") {
    try {
      if (requireOptionalNativeModule("ExpoApplication")) {
        const Application = await import("expo-application");
        const androidId = Application.getAndroidId();
        if (androidId && androidId.trim().length >= 4) {
          cachedDeviceId = androidId.trim();
          return cachedDeviceId;
        }
      }
    } catch {
      // Fall back cleanly if the current native build lacks ExpoApplication.
    }
  }

  try {
    const stored = await SecureStore.getItemAsync(FALLBACK_DEVICE_ID_KEY);
    if (stored && stored.trim().length >= 4) {
      cachedDeviceId = stored.trim();
      return cachedDeviceId;
    }
    const created = generateFallbackId();
    await SecureStore.setItemAsync(FALLBACK_DEVICE_ID_KEY, created);
    cachedDeviceId = created;
    return cachedDeviceId;
  } catch {
    cachedDeviceId = generateFallbackId();
    return cachedDeviceId;
  }
}
