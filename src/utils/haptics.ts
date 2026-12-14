import { Platform } from "react-native";
import * as Haptics from "expo-haptics";

function safeHaptic(trigger: () => Promise<void>): void {
  if (Platform.OS === "web") {
    return;
  }
  try {
    void trigger().catch(() => undefined);
  } catch {
    // Ignore on unsupported devices or simulators
  }
}

function triggerAndroidHaptic(
  primary: Haptics.AndroidHaptics,
  fallback: Haptics.AndroidHaptics
): void {
  safeHaptic(async () => {
    try {
      await Haptics.performAndroidHapticsAsync(primary);
    } catch {
      await Haptics.performAndroidHapticsAsync(fallback);
    }
  });
}

/** Subtle tick for tab switches, filter pills, steppers, and option picks. */
export function hapticSelection(): void {
  if (Platform.OS === "android") {
    triggerAndroidHaptic(
      Haptics.AndroidHaptics.Segment_Tick,
      Haptics.AndroidHaptics.Clock_Tick
    );
    return;
  }
  safeHaptic(() => Haptics.selectionAsync());
}

/** Light impact for card taps, likes, copies, and standard UI buttons. */
export function hapticLight(): void {
  if (Platform.OS === "android") {
    triggerAndroidHaptic(
      Haptics.AndroidHaptics.Keyboard_Tap,
      Haptics.AndroidHaptics.Clock_Tick
    );
    return;
  }
  safeHaptic(() => Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light));
}

/** Medium impact for opening modals/sheets, sending messages, or primary CTAs. */
export function hapticMedium(): void {
  if (Platform.OS === "android") {
    triggerAndroidHaptic(
      Haptics.AndroidHaptics.Context_Click,
      Haptics.AndroidHaptics.Virtual_Key
    );
    return;
  }
  safeHaptic(() => Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium));
}

/** Heavy impact for destructive or high-significance actions (delete, block, sign out). */
export function hapticHeavy(): void {
  if (Platform.OS === "android") {
    triggerAndroidHaptic(
      Haptics.AndroidHaptics.Long_Press,
      Haptics.AndroidHaptics.Virtual_Key
    );
    return;
  }
  safeHaptic(() => Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Heavy));
}

/** Success notification pulse for completed actions (entry, claim, post, login). */
export function hapticSuccess(): void {
  if (Platform.OS === "android") {
    triggerAndroidHaptic(
      Haptics.AndroidHaptics.Confirm,
      Haptics.AndroidHaptics.Context_Click
    );
    return;
  }
  safeHaptic(() =>
    Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success)
  );
}

/** Warning notification pulse for insufficient balance or time-sensitive alerts. */
export function hapticWarning(): void {
  if (Platform.OS === "android") {
    triggerAndroidHaptic(
      Haptics.AndroidHaptics.Reject,
      Haptics.AndroidHaptics.Long_Press
    );
    return;
  }
  safeHaptic(() =>
    Haptics.notificationAsync(Haptics.NotificationFeedbackType.Warning)
  );
}

/** Error notification pulse for validation failures or failed requests. */
export function hapticError(): void {
  if (Platform.OS === "android") {
    triggerAndroidHaptic(
      Haptics.AndroidHaptics.Reject,
      Haptics.AndroidHaptics.Long_Press
    );
    return;
  }
  safeHaptic(() =>
    Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error)
  );
}
