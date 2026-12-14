import { Platform, TurboModuleRegistry } from "react-native";

type GoogleSignInModule = typeof import("@react-native-google-signin/google-signin");

export type GooglePromptResult =
  | { status: "success"; idToken: string; email?: string }
  | { status: "cancelled" }
  | { status: "error"; message: string };

let configuredClientId: string | null = null;

function getGoogleWebClientId(): string {
  return (process.env.EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID || "").trim();
}

function getGoogleSignInModule(): GoogleSignInModule | null {
  if (Platform.OS === "web") {
    return null;
  }
  try {
    // Guard against older dev clients or Expo Go lacking the native RNGoogleSignin module.
    if (!TurboModuleRegistry.get("RNGoogleSignin")) {
      return null;
    }
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    return require("@react-native-google-signin/google-signin") as GoogleSignInModule;
  } catch {
    return null;
  }
}

function ensureConfigured(mod: GoogleSignInModule, webClientId: string): void {
  if (configuredClientId === webClientId) {
    return;
  }
  mod.GoogleSignin.configure({
    webClientId,
  });
  configuredClientId = webClientId;
}

export async function promptGoogleSignIn(): Promise<GooglePromptResult> {
  const webClientId = getGoogleWebClientId();
  if (!webClientId) {
    return {
      status: "error",
      message: "Google Sign-In is not configured. Set EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID in .env.",
    };
  }

  const mod = getGoogleSignInModule();
  if (!mod) {
    return {
      status: "error",
      message:
        Platform.OS === "web"
          ? "Google Sign-In is only available on the mobile app."
          : "Google Sign-In requires a rebuilt dev client or APK with native Google Sign-In enabled.",
    };
  }

  try {
    ensureConfigured(mod, webClientId);
    if (Platform.OS === "android") {
      await mod.GoogleSignin.hasPlayServices({
        showPlayServicesUpdateDialog: true,
      });
    }

    const response = await mod.GoogleSignin.signIn();
    if (!mod.isSuccessResponse(response)) {
      return { status: "cancelled" };
    }

    const { idToken, user } = response.data;
    if (!idToken) {
      return {
        status: "error",
        message:
          "Google Sign-In did not return an ID token. Verify EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID.",
      };
    }

    return {
      status: "success",
      idToken,
      email: user?.email,
    };
  } catch (err: unknown) {
    const code =
      typeof err === "object" && err !== null && "code" in err
        ? String((err as { code?: unknown }).code ?? "")
        : "";
    const { statusCodes } = mod;

    if (code === statusCodes.SIGN_IN_CANCELLED) {
      return { status: "cancelled" };
    }
    if (code === statusCodes.IN_PROGRESS) {
      return {
        status: "error",
        message: "Google Sign-In is already in progress.",
      };
    }
    if (code === statusCodes.PLAY_SERVICES_NOT_AVAILABLE) {
      return {
        status: "error",
        message: "Google Play Services is unavailable or outdated on this device.",
      };
    }
    if (code === "10" || code === "DEVELOPER_ERROR") {
      return {
        status: "error",
        message:
          "Google Sign-In configuration error (10). Ensure your Android OAuth Client ID and SHA-1 are added in Google Cloud Console.",
      };
    }

    const message =
      err instanceof Error && err.message
        ? err.message
        : "Google Sign-In failed. Please try again.";
    return { status: "error", message };
  }
}

export async function signOutGoogle(): Promise<void> {
  const mod = getGoogleSignInModule();
  if (!mod) return;
  try {
    if (mod.GoogleSignin.hasPreviousSignIn()) {
      await mod.GoogleSignin.signOut();
    }
  } catch {
    // Best-effort cleanup on sign-out.
  }
}
