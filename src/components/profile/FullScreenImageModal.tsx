import { useEffect, useMemo, useRef } from "react";
import {
  Animated,
  Dimensions,
  Image,
  Modal,
  PanResponder,
  StyleSheet,
  TouchableOpacity,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { X } from "lucide-react-native";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { hapticLight } from "@/utils/haptics";

const MIN_SCALE = 1;
const MAX_SCALE = 4;

interface FullScreenImageModalProps {
  imageUri: string | null | undefined;
  onClose: () => void;
}

function getTouchDistance(
  touches: ReadonlyArray<{ pageX: number; pageY: number }>
): number {
  const [a, b] = touches;
  if (!a || !b) return 0;
  return Math.hypot(a.pageX - b.pageX, a.pageY - b.pageY);
}

export function FullScreenImageModal({
  imageUri,
  onClose,
}: FullScreenImageModalProps) {
  const { width: screenW, height: screenH } = Dimensions.get("window");

  const scaleAnim = useRef(new Animated.Value(1)).current;
  const translateXAnim = useRef(new Animated.Value(0)).current;
  const translateYAnim = useRef(new Animated.Value(0)).current;

  const currentScaleRef = useRef(1);
  const currentXRef = useRef(0);
  const currentYRef = useRef(0);

  const gestureStateRef = useRef({
    initialDistance: 0,
    initialScale: 1,
    isPinching: false,
    lastPanX: 0,
    lastPanY: 0,
    lastTapAt: 0,
  });

  const resetTransform = (animated: boolean) => {
    currentScaleRef.current = 1;
    currentXRef.current = 0;
    currentYRef.current = 0;
    if (animated) {
      Animated.parallel([
        Animated.spring(scaleAnim, { toValue: 1, useNativeDriver: true }),
        Animated.spring(translateXAnim, { toValue: 0, useNativeDriver: true }),
        Animated.spring(translateYAnim, { toValue: 0, useNativeDriver: true }),
      ]).start();
    } else {
      scaleAnim.setValue(1);
      translateXAnim.setValue(0);
      translateYAnim.setValue(0);
    }
  };

  useEffect(() => {
    if (!imageUri) {
      resetTransform(false);
    }
  }, [imageUri]);

  const clampPan = (x: number, y: number, scale: number) => {
    const maxX = ((scale - 1) * screenW) / 2;
    const maxY = ((scale - 1) * screenH) / 2;
    return {
      x: Math.max(-maxX, Math.min(maxX, x)),
      y: Math.max(-maxY, Math.min(maxY, y)),
    };
  };

  const panResponder = useMemo(
    () =>
      PanResponder.create({
        onStartShouldSetPanResponder: () => true,
        onMoveShouldSetPanResponder: () => true,
        onPanResponderGrant: (evt) => {
          const touches = evt.nativeEvent.touches;
          const gs = gestureStateRef.current;

          if (touches.length >= 2) {
            gs.isPinching = true;
            gs.initialDistance = getTouchDistance(touches);
            gs.initialScale = currentScaleRef.current;
          } else {
            gs.isPinching = false;
            gs.lastPanX = currentXRef.current;
            gs.lastPanY = currentYRef.current;

            // Double-tap to toggle 1x <-> 2.5x zoom
            const now = Date.now();
            if (now - gs.lastTapAt < 280) {
              gs.lastTapAt = 0;
              hapticLight();
              if (currentScaleRef.current > 1.1) {
                resetTransform(true);
              } else {
                currentScaleRef.current = 2.5;
                currentXRef.current = 0;
                currentYRef.current = 0;
                Animated.parallel([
                  Animated.spring(scaleAnim, {
                    toValue: 2.5,
                    useNativeDriver: true,
                  }),
                  Animated.spring(translateXAnim, {
                    toValue: 0,
                    useNativeDriver: true,
                  }),
                  Animated.spring(translateYAnim, {
                    toValue: 0,
                    useNativeDriver: true,
                  }),
                ]).start();
              }
            } else {
              gs.lastTapAt = now;
            }
          }
        },
        onPanResponderMove: (evt, gesture) => {
          const touches = evt.nativeEvent.touches;
          const gs = gestureStateRef.current;

          if (touches.length >= 2) {
            const dist = getTouchDistance(touches);
            if (!gs.isPinching || gs.initialDistance <= 0) {
              gs.isPinching = true;
              gs.initialDistance = dist;
              gs.initialScale = currentScaleRef.current;
              return;
            }
            const nextScale = Math.max(
              MIN_SCALE,
              Math.min(MAX_SCALE, gs.initialScale * (dist / gs.initialDistance))
            );
            currentScaleRef.current = nextScale;
            scaleAnim.setValue(nextScale);

            const clamped = clampPan(
              currentXRef.current,
              currentYRef.current,
              nextScale
            );
            currentXRef.current = clamped.x;
            currentYRef.current = clamped.y;
            translateXAnim.setValue(clamped.x);
            translateYAnim.setValue(clamped.y);
          } else if (!gs.isPinching && currentScaleRef.current > 1) {
            const clamped = clampPan(
              gs.lastPanX + gesture.dx,
              gs.lastPanY + gesture.dy,
              currentScaleRef.current
            );
            currentXRef.current = clamped.x;
            currentYRef.current = clamped.y;
            translateXAnim.setValue(clamped.x);
            translateYAnim.setValue(clamped.y);
          }
        },
        onPanResponderRelease: () => {
          const gs = gestureStateRef.current;
          gs.isPinching = false;
          if (currentScaleRef.current <= 1.05) {
            resetTransform(true);
          }
        },
        onPanResponderTerminate: () => {
          gestureStateRef.current.isPinching = false;
        },
      }),
    [screenW, screenH]
  );

  return (
    <Modal
      visible={Boolean(imageUri)}
      transparent
      animationType="fade"
      statusBarTranslucent
      onRequestClose={() => {
        resetTransform(false);
        onClose();
      }}
    >
      <SafeAreaView style={styles.backdrop} edges={["top", "bottom"]}>
        <View style={styles.topBar}>
          <TouchableOpacity
            onPress={() => {
              hapticLight();
              resetTransform(false);
              onClose();
            }}
            hitSlop={12}
            style={styles.closeBtn}
            accessibilityLabel="Close full screen image"
          >
            <X size={20} color={COLORS.white} strokeWidth={2} />
          </TouchableOpacity>
        </View>
        <View style={styles.imageWrap} {...panResponder.panHandlers}>
          {imageUri ? (
            <Animated.View
              style={[
                styles.animatedContainer,
                {
                  transform: [
                    { translateX: translateXAnim },
                    { translateY: translateYAnim },
                    { scale: scaleAnim },
                  ],
                },
              ]}
            >
              <Image
                source={{ uri: imageUri }}
                style={styles.fullImage}
                resizeMode="contain"
              />
            </Animated.View>
          ) : null}
        </View>
      </SafeAreaView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: "rgba(0, 0, 0, 0.94)",
  },
  topBar: {
    flexDirection: "row",
    justifyContent: "flex-end",
    paddingHorizontal: SPACING.lg,
    paddingTop: SPACING.sm,
    zIndex: 2,
  },
  closeBtn: {
    width: 38,
    height: 38,
    borderRadius: RADII.pill,
    backgroundColor: "rgba(255, 255, 255, 0.16)",
    alignItems: "center",
    justifyContent: "center",
  },
  imageWrap: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    overflow: "hidden",
    paddingHorizontal: SPACING.sm,
    paddingBottom: SPACING.lg,
  },
  animatedContainer: {
    width: "100%",
    height: "100%",
    alignItems: "center",
    justifyContent: "center",
  },
  fullImage: {
    width: "100%",
    height: "100%",
  },
});
