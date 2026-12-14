import { ReactNode } from "react";
import {
  KeyboardAvoidingView,
  Modal,
  Pressable,
  StyleProp,
  StyleSheet,
  ViewStyle,
} from "react-native";
import { COLORS } from "@/theme/tokens";
import { hapticLight } from "@/utils/haptics";

interface DismissableModalProps {
  visible: boolean;
  onClose: () => void;
  position?: "bottom" | "center";
  dismissDisabled?: boolean;
  animationType?: "slide" | "fade" | "none";
  overlayStyle?: StyleProp<ViewStyle>;
  children: ReactNode;
}

export function DismissableModal({
  visible,
  onClose,
  position = "bottom",
  dismissDisabled = false,
  animationType,
  overlayStyle,
  children,
}: DismissableModalProps) {
  const isCenter = position === "center";

  const handleDismiss = () => {
    if (dismissDisabled) return;
    hapticLight();
    onClose();
  };

  return (
    <Modal
      visible={visible}
      transparent
      animationType={animationType ?? (isCenter ? "fade" : "slide")}
      statusBarTranslucent
      onRequestClose={() => {
        if (!dismissDisabled) onClose();
      }}
    >
      <KeyboardAvoidingView
        behavior="padding"
        style={[
          styles.backdrop,
          isCenter ? styles.center : styles.bottom,
          overlayStyle,
        ]}
      >
        <Pressable
          style={StyleSheet.absoluteFill}
          disabled={dismissDisabled}
          onPress={handleDismiss}
        />
        {children}
      </KeyboardAvoidingView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: COLORS.backdrop,
  },
  bottom: {
    justifyContent: "flex-end",
  },
  center: {
    justifyContent: "center",
  },
});
