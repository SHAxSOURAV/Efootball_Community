import { ReactNode, useEffect, useRef } from "react";
import {
  Animated,
  Dimensions,
  KeyboardAvoidingView,
  Modal,
  PanResponder,
  Pressable,
  StyleSheet,
  View,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { hapticLight } from "@/utils/haptics";

interface SwipeableBottomSheetProps {
  visible: boolean;
  onClose: () => void;
  header?: ReactNode;
  children: ReactNode;
  heightRatio?: number;
  fillHeight?: boolean;
}

const DISMISS_THRESHOLD = 90;
const DISMISS_VELOCITY = 0.65;

export function SwipeableBottomSheet({
  visible,
  onClose,
  header,
  children,
  heightRatio = 0.85,
  fillHeight = false,
}: SwipeableBottomSheetProps) {
  const insets = useSafeAreaInsets();
  const translateY = useRef(new Animated.Value(0)).current;
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (visible) {
      translateY.setValue(0);
    }
  }, [visible, translateY]);

  const closeWithAnimation = () => {
    Animated.timing(translateY, {
      toValue: 600,
      duration: 180,
      useNativeDriver: true,
    }).start(() => {
      translateY.setValue(0);
      onCloseRef.current();
    });
  };

  const panResponder = useRef(
    PanResponder.create({
      onStartShouldSetPanResponder: () => false,
      onMoveShouldSetPanResponder: (_evt, gestureState) =>
        gestureState.dy > 6 && Math.abs(gestureState.dy) > Math.abs(gestureState.dx),
      onPanResponderMove: (_evt, gestureState) => {
        if (gestureState.dy > 0) {
          translateY.setValue(gestureState.dy);
        }
      },
      onPanResponderRelease: (_evt, gestureState) => {
        if (
          gestureState.dy > DISMISS_THRESHOLD ||
          gestureState.vy > DISMISS_VELOCITY
        ) {
          hapticLight();
          closeWithAnimation();
        } else {
          Animated.spring(translateY, {
            toValue: 0,
            tension: 70,
            friction: 11,
            useNativeDriver: true,
          }).start();
        }
      },
      onPanResponderTerminate: () => {
        Animated.spring(translateY, {
          toValue: 0,
          tension: 70,
          friction: 11,
          useNativeDriver: true,
        }).start();
      },
    })
  ).current;

  const screenHeight = Dimensions.get("window").height;
  const sheetMaxHeight = Math.round(screenHeight * heightRatio);

  return (
    <Modal
      visible={visible}
      transparent
      animationType="slide"
      statusBarTranslucent
      onRequestClose={onClose}
    >
      <KeyboardAvoidingView behavior="padding" style={styles.backdrop}>
        <Pressable
          style={StyleSheet.absoluteFill}
          onPress={() => {
            hapticLight();
            onClose();
          }}
        />

        <Animated.View
          style={[
            styles.sheet,
            {
              maxHeight: sheetMaxHeight,
              height: fillHeight ? sheetMaxHeight : undefined,
              paddingBottom: Math.max(insets.bottom, 12) + 6,
              transform: [{ translateY }],
            },
          ]}
        >
          <View {...panResponder.panHandlers} style={styles.dragZone}>
            <View style={styles.handle} />
            {header}
          </View>

          {children}
        </Animated.View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: COLORS.backdrop,
    justifyContent: "flex-end",
  },
  sheet: {
    width: "100%",
    flexShrink: 1,
    backgroundColor: COLORS.bgPrimary,
    borderTopLeftRadius: RADII.sheet,
    borderTopRightRadius: RADII.sheet,
    overflow: "hidden",
  },
  dragZone: {
    paddingTop: 10,
    paddingHorizontal: SPACING.lg,
  },
  handle: {
    alignSelf: "center",
    width: 40,
    height: 4,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    marginBottom: 10,
  },
});
