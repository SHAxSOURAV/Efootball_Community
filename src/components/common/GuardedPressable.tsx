import { useRef } from "react";
import {
  Pressable,
  PressableProps,
  StyleProp,
  ViewStyle,
} from "react-native";
import { hapticSelection } from "@/utils/haptics";

const MAX_TAP_HOLD_MS = 250;
const MAX_TAP_DRIFT_PX = 12;

export interface GuardedPressableProps
  extends Omit<PressableProps, "style" | "onPress" | "onLongPress"> {
  onPress?: () => void;
  holdLabel?: string;
  onHoldStart?: (label: string) => void;
  onHoldEnd?: () => void;
  style?: StyleProp<ViewStyle>;
  activeOpacity?: number;
}

/**
 * Pressable that ignores accidental hold-and-release or finger-drift gestures,
 * and optionally triggers a hold tooltip on long press.
 */
export function GuardedPressable({
  onPress,
  onPressIn,
  onPressOut,
  holdLabel,
  onHoldStart,
  onHoldEnd,
  style,
  activeOpacity = 0.88,
  children,
  ...rest
}: GuardedPressableProps) {
  const pressOriginRef = useRef<{ time: number; x: number; y: number } | null>(
    null
  );
  const heldRef = useRef(false);

  return (
    <Pressable
      {...rest}
      delayLongPress={MAX_TAP_HOLD_MS}
      onLongPress={() => {
        pressOriginRef.current = null;
        if (holdLabel && onHoldStart) {
          heldRef.current = true;
          hapticSelection();
          onHoldStart(holdLabel);
        }
      }}
      pressRetentionOffset={{ top: 8, bottom: 8, left: 8, right: 8 }}
      onPressIn={(e) => {
        heldRef.current = false;
        pressOriginRef.current = {
          time: Date.now(),
          x: e.nativeEvent.pageX,
          y: e.nativeEvent.pageY,
        };
        onPressIn?.(e);
      }}
      onPressOut={(e) => {
        if (heldRef.current) {
          heldRef.current = false;
          onHoldEnd?.();
        }
        onPressOut?.(e);
      }}
      onPress={(e) => {
        const origin = pressOriginRef.current;
        pressOriginRef.current = null;
        if (!origin) return;
        const heldMs = Date.now() - origin.time;
        const movedX = Math.abs(e.nativeEvent.pageX - origin.x);
        const movedY = Math.abs(e.nativeEvent.pageY - origin.y);
        if (
          heldMs > MAX_TAP_HOLD_MS ||
          movedX > MAX_TAP_DRIFT_PX ||
          movedY > MAX_TAP_DRIFT_PX
        ) {
          return;
        }
        onPress?.();
      }}
      style={({ pressed }) => [style, pressed && { opacity: activeOpacity }]}
    >
      {children}
    </Pressable>
  );
}
