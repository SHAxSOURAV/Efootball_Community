import { requireOptionalNativeModule } from "expo-modules-core";
import { NativeModules } from "react-native";

/**
 * Safely copies text using `expo-clipboard` when available in the native binary,
 * with web and legacy NativeModules fallbacks so an older dev client never crashes.
 */
export async function copyTextSafely(text: string): Promise<boolean> {
  try {
    if (requireOptionalNativeModule("ExpoClipboard")) {
      const Clipboard = await import("expo-clipboard");
      await Clipboard.setStringAsync(text);
      return true;
    }
  } catch {
    // Fall through to secondary clipboard mechanisms.
  }

  try {
    const legacyClipboard = NativeModules?.Clipboard as
      | { setString?: (value: string) => void }
      | undefined;
    if (typeof legacyClipboard?.setString === "function") {
      legacyClipboard.setString(text);
      return true;
    }
  } catch {
    // Ignore and try web clipboard.
  }

  try {
    const nav = (globalThis as { navigator?: { clipboard?: { writeText?: (v: string) => Promise<void> } } }).navigator;
    if (typeof nav?.clipboard?.writeText === "function") {
      await nav.clipboard.writeText(text);
      return true;
    }
  } catch {
    // No clipboard backend available in this runtime.
  }

  return false;
}
