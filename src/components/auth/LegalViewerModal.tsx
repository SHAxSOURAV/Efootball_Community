import {
  ActivityIndicator,
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { X } from "lucide-react-native";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { LegalDocumentData } from "@/types";
import { hapticLight } from "@/utils/haptics";

interface LegalViewerModalProps {
  visible: boolean;
  document: LegalDocumentData | null;
  loading?: boolean;
  error?: string | null;
  onRetry?: () => void;
  onClose: () => void;
  onAccept?: () => void;
  acceptLabel?: string;
}

function renderMarkdownBlocks(markdown: string) {
  return markdown.split("\n").map((rawLine, index) => {
    const line = rawLine.trim();
    if (!line) {
      return <View key={index} style={styles.spacer} />;
    }
    if (line.startsWith("## ") || line.startsWith("# ")) {
      return (
        <Text key={index} style={styles.heading}>
          {line.replace(/^#+\s+/, "")}
        </Text>
      );
    }
    if (line.startsWith("- ") || line.startsWith("* ")) {
      const clean = line.slice(2).replace(/\*\*/g, "");
      return (
        <Text key={index} style={styles.bullet}>
          • {clean}
        </Text>
      );
    }
    const clean = line.replace(/\*\*/g, "").replace(/\[([^\]]+)\]\([^)]+\)/g, "$1");
    return (
      <Text key={index} style={styles.paragraph}>
        {clean}
      </Text>
    );
  });
}

export function LegalViewerModal({
  visible,
  document,
  loading = false,
  error = null,
  onRetry,
  onClose,
  onAccept,
  acceptLabel = "Accept & Continue",
}: LegalViewerModalProps) {
  const effectiveLabel = document?.effective_date
    ? document.effective_date.slice(0, 10)
    : "2026-12-07";

  return (
    <Modal
      visible={visible}
      animationType="slide"
      transparent
      onRequestClose={onClose}
    >
      <View style={styles.overlay}>
        <Pressable
          style={styles.backdrop}
          onPress={() => {
            hapticLight();
            onClose();
          }}
        />
        <SafeAreaView edges={["bottom"]} style={styles.sheet}>
          <View style={styles.handle} />
          <View style={styles.header}>
            <View style={styles.headerTextWrap}>
              <Text style={styles.title}>
                {document?.title ?? "Legal Policy"}
              </Text>
              {document ? (
                <View style={styles.badge}>
                  <Text style={styles.badgeText}>
                    v{document.version} &bull; Effective {effectiveLabel}
                  </Text>
                </View>
              ) : null}
            </View>
            <TouchableOpacity
              onPress={() => {
                hapticLight();
                onClose();
              }}
              hitSlop={10}
              accessibilityLabel="Close legal document"
              style={styles.closeBtn}
            >
              <X size={20} color={COLORS.textPrimary} strokeWidth={2} />
            </TouchableOpacity>
          </View>

          <ScrollView
            style={styles.body}
            contentContainerStyle={styles.bodyContent}
            showsVerticalScrollIndicator={false}
          >
            {loading ? (
              <View style={styles.centerBox}>
                <ActivityIndicator size="small" color={COLORS.brandPrimary} />
                <Text style={styles.muted}>Loading policy...</Text>
              </View>
            ) : error ? (
              <View style={styles.centerBox}>
                <Text style={styles.errorText}>{error}</Text>
                {onRetry ? (
                  <PrimaryButton
                    title="Retry"
                    variant="secondary"
                    onPress={onRetry}
                    style={styles.retryBtn}
                  />
                ) : null}
              </View>
            ) : document ? (
              renderMarkdownBlocks(document.content)
            ) : null}
          </ScrollView>

          <View style={styles.footer}>
            {onAccept ? (
              <PrimaryButton title={acceptLabel} onPress={onAccept} />
            ) : (
              <PrimaryButton
                title="Close"
                variant="secondary"
                onPress={onClose}
              />
            )}
          </View>
        </SafeAreaView>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  overlay: {
    flex: 1,
    justifyContent: "flex-end",
    backgroundColor: COLORS.backdrop,
  },
  backdrop: {
    flex: 1,
  },
  sheet: {
    maxHeight: "86%",
    backgroundColor: COLORS.bgPrimary,
    borderTopLeftRadius: RADII.sheet,
    borderTopRightRadius: RADII.sheet,
    paddingHorizontal: SPACING.lg,
    paddingTop: SPACING.md,
  },
  handle: {
    alignSelf: "center",
    width: 40,
    height: 4,
    borderRadius: RADII.pill,
    backgroundColor: "#D1D5DB",
    marginBottom: SPACING.md,
  },
  header: {
    flexDirection: "row",
    alignItems: "flex-start",
    justifyContent: "space-between",
    paddingBottom: SPACING.md,
    borderBottomWidth: 1,
    borderBottomColor: COLORS.bgSurface,
  },
  headerTextWrap: {
    flex: 1,
    paddingRight: SPACING.md,
  },
  title: {
    fontSize: 20,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  badge: {
    alignSelf: "flex-start",
    marginTop: 6,
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: RADII.pill,
  },
  badgeText: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.brandPrimary,
  },
  closeBtn: {
    width: 36,
    height: 36,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  body: {
    flexGrow: 0,
  },
  bodyContent: {
    paddingVertical: SPACING.base,
  },
  heading: {
    fontSize: 16,
    fontWeight: "700",
    color: COLORS.textPrimary,
    marginTop: 14,
    marginBottom: 6,
  },
  paragraph: {
    fontSize: 14,
    lineHeight: 22,
    color: COLORS.textSecondary,
    marginBottom: 8,
  },
  bullet: {
    fontSize: 14,
    lineHeight: 22,
    color: COLORS.textSecondary,
    paddingLeft: 8,
    marginBottom: 6,
  },
  spacer: {
    height: 6,
  },
  centerBox: {
    paddingVertical: 32,
    alignItems: "center",
  },
  muted: {
    marginTop: 8,
    fontSize: 13,
    color: COLORS.textSecondary,
  },
  errorText: {
    fontSize: 14,
    color: COLORS.brandPrimary,
    textAlign: "center",
    marginBottom: 12,
  },
  retryBtn: {
    height: 44,
  },
  footer: {
    paddingTop: SPACING.md,
    paddingBottom: SPACING.base,
  },
});
