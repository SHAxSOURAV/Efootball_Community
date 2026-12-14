import { useEffect, useRef, useState } from "react";
import { Animated, Easing, Image, StyleSheet, View } from "react-native";

interface AnimatedSplashOverlayProps {
  ready: boolean;
  onNativeSplashHide: () => Promise<void> | void;
  onFinish: () => void;
}

const SPLASH_LOGO = require("../../../assets/splash-icon.png");

/**
 * Seamless Launch Splash Overlay:
 * 1. Matches the native `#000000` splash screen + centered 220px logo pixel-for-pixel.
 * 2. Waits until the image has decoded AND auth hydration finishes before hiding native splash.
 * 3. Runs a subtle scale-up + cross-fade transition into Home / Login at 60fps (`useNativeDriver: true`).
 */
export function AnimatedSplashOverlay({
  ready,
  onNativeSplashHide,
  onFinish,
}: AnimatedSplashOverlayProps) {
  const [imageLoaded, setImageLoaded] = useState(false);
  const startedRef = useRef(false);

  const backdropOpacity = useRef(new Animated.Value(1)).current;
  const logoScale = useRef(new Animated.Value(0.96)).current;
  const logoOpacity = useRef(new Animated.Value(1)).current;

  useEffect(() => {
    if (!ready || !imageLoaded || startedRef.current) {
      return;
    }
    startedRef.current = true;

    let cancelled = false;

    const runTransition = async () => {
      try {
        await onNativeSplashHide();
      } catch {
        // Proceed with JS exit animation even if native splash already hid.
      }
      if (cancelled) return;

      // Crisp entrance settle -> smooth scale-through fade into the app screen
      Animated.sequence([
        Animated.spring(logoScale, {
          toValue: 1,
          tension: 90,
          friction: 9,
          useNativeDriver: true,
        }),
        Animated.parallel([
          Animated.timing(logoScale, {
            toValue: 1.12,
            duration: 340,
            easing: Easing.out(Easing.cubic),
            useNativeDriver: true,
          }),
          Animated.timing(logoOpacity, {
            toValue: 0,
            duration: 280,
            delay: 40,
            easing: Easing.out(Easing.quad),
            useNativeDriver: true,
          }),
          Animated.timing(backdropOpacity, {
            toValue: 0,
            duration: 360,
            delay: 60,
            easing: Easing.out(Easing.quad),
            useNativeDriver: true,
          }),
        ]),
      ]).start(({ finished }) => {
        if (finished && !cancelled) {
          onFinish();
        }
      });
    };

    void runTransition();

    return () => {
      cancelled = true;
    };
  }, [
    ready,
    imageLoaded,
    onNativeSplashHide,
    onFinish,
    backdropOpacity,
    logoScale,
    logoOpacity,
  ]);

  return (
    <Animated.View
      pointerEvents="none"
      style={[
        StyleSheet.absoluteFill,
        styles.container,
        { opacity: backdropOpacity },
      ]}
    >
      <View style={styles.logoWrap}>
        <Animated.View
          style={{
            opacity: logoOpacity,
            transform: [{ scale: logoScale }],
          }}
        >
          <Image
            source={SPLASH_LOGO}
            style={styles.logo}
            resizeMode="contain"
            fadeDuration={0}
            onLoadEnd={() => setImageLoaded(true)}
          />
        </Animated.View>
      </View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  container: {
    backgroundColor: "#0C0C0E",
    alignItems: "center",
    justifyContent: "center",
    zIndex: 9999,
    elevation: 9999,
  },
  logoWrap: {
    alignItems: "center",
    justifyContent: "center",
  },
  logo: {
    width: 220,
    height: 220,
  },
});
