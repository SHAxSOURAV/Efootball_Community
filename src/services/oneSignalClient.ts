import Constants from "expo-constants";
import { TurboModuleRegistry } from "react-native";
import type {
  NotificationClickEvent,
  NotificationWillDisplayEvent,
} from "react-native-onesignal";

type OneSignalModule = typeof import("react-native-onesignal");

let initialized = false;
let currentExternalId: string | null = null;
let clickListenerBound = false;
let foregroundListenerBound = false;

function getOneSignalAppId(): string {
  const extra = Constants.expoConfig?.extra as
    | { oneSignalAppId?: string }
    | undefined;
  return (
    process.env.EXPO_PUBLIC_ONESIGNAL_APP_ID ||
    extra?.oneSignalAppId ||
    ""
  ).trim();
}

function getOneSignalModule(): OneSignalModule | null {
  try {
    // Prevent TurboModuleRegistry.getEnforcing("OneSignal") crash on older dev clients
    if (!TurboModuleRegistry.get("OneSignal")) {
      return null;
    }
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    return require("react-native-onesignal") as OneSignalModule;
  } catch {
    return null;
  }
}

export function initOneSignal(
  onNotificationClick?: (data: Record<string, unknown>) => void
): void {
  const appId = getOneSignalAppId();
  if (!appId) return;

  const mod = getOneSignalModule();
  if (!mod) return;

  const { OneSignal } = mod;
  if (!initialized) {
    OneSignal.initialize(appId);
    initialized = true;
    void OneSignal.Notifications.requestPermission(false);
  }

  if (!foregroundListenerBound) {
    foregroundListenerBound = true;
    OneSignal.Notifications.addEventListener(
      "foregroundWillDisplay",
      (event: NotificationWillDisplayEvent) => {
        // Suppress OS push banners while user is inside the app; Socket.IO shows In-App Alert instead.
        event.preventDefault();
      }
    );
  }

  if (onNotificationClick && !clickListenerBound) {
    clickListenerBound = true;
    OneSignal.Notifications.addEventListener(
      "click",
      (event: NotificationClickEvent) => {
        const data = (event.notification.additionalData ?? {}) as Record<
          string,
          unknown
        >;
        onNotificationClick(data);
      }
    );
  }
}

export function loginOneSignal(userId: string): void {
  const cleaned = String(userId || "").trim();
  if (!cleaned || currentExternalId === cleaned) return;
  const mod = getOneSignalModule();
  if (!mod || !initialized) return;
  mod.OneSignal.login(cleaned);
  currentExternalId = cleaned;
}

export function logoutOneSignal(): void {
  if (!currentExternalId) return;
  const mod = getOneSignalModule();
  if (mod && initialized) {
    mod.OneSignal.logout();
  }
  currentExternalId = null;
}
