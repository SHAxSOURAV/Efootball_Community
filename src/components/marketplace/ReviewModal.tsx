import { useEffect, useState } from "react";
import {
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Star, X } from "lucide-react-native";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { DismissableModal } from "@/components/common/DismissableModal";
import { marketplaceService } from "@/services/marketplaceService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { ApiErrorPayload, MarketplaceReview } from "@/types";
import { hapticError, hapticSelection, hapticSuccess } from "@/utils/haptics";

interface ReviewModalProps {
  visible: boolean;
  targetAuthId: string;
  targetName: string;
  existingReview?: MarketplaceReview | null;
  onClose: () => void;
}

export function ReviewModal({
  visible,
  targetAuthId,
  targetName,
  existingReview,
  onClose,
}: ReviewModalProps) {
  const queryClient = useQueryClient();
  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (visible) {
      setRating(existingReview?.rating ?? 5);
      setComment(existingReview?.comment ?? "");
      setErrorMsg(null);
    }
  }, [visible, existingReview]);

  const mutation = useMutation({
    mutationFn: () =>
      marketplaceService.upsertReview(targetAuthId, {
        rating,
        comment: comment.trim(),
      }),
    onSuccess: () => {
      hapticSuccess();
      void queryClient.invalidateQueries({ queryKey: ["marketplace-reviews", targetAuthId] });
      void queryClient.invalidateQueries({ queryKey: ["marketplace-listings"] });
      onClose();
    },
    onError: (err: ApiErrorPayload) => {
      hapticError();
      setErrorMsg(err.message || "Could not save review");
    },
  });

  return (
    <DismissableModal visible={visible} onClose={onClose}>
      <SafeAreaView style={styles.sheet} edges={["bottom"]}>
        <ScrollView
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
          bounces={false}
        >
          <View style={styles.header}>
            <Text style={styles.title}>
              {existingReview ? `Edit review for ${targetName}` : `Review ${targetName}`}
            </Text>
            <TouchableOpacity onPress={onClose} hitSlop={10} style={styles.closeBtn}>
              <X size={18} color={COLORS.textPrimary} strokeWidth={2} />
            </TouchableOpacity>
          </View>

          <Text style={styles.subtext}>
            One lifetime review per trader. You can update this anytime after a trade.
          </Text>

          <View style={styles.starsRow}>
            {[1, 2, 3, 4, 5].map((n) => (
              <TouchableOpacity
                key={n}
                onPress={() => {
                  hapticSelection();
                  setRating(n);
                }}
                hitSlop={6}
                style={styles.starBtn}
              >
                <Star
                  size={28}
                  color={n <= rating ? COLORS.brandPrimary : COLORS.textMutedSpec}
                  fill={n <= rating ? COLORS.brandPrimary : "transparent"}
                  strokeWidth={1.75}
                />
              </TouchableOpacity>
            ))}
          </View>

          <TextInput
            style={styles.input}
            placeholder="Share trade speed, ID accuracy, and communication"
            placeholderTextColor={COLORS.textMutedSpec}
            value={comment}
            onChangeText={setComment}
            multiline
            maxLength={500}
          />

          {errorMsg ? <Text style={styles.errorText}>{errorMsg}</Text> : null}

          <PrimaryButton
            title={existingReview ? "Update Review" : "Submit Review"}
            onPress={() => mutation.mutate()}
            loading={mutation.isPending}
            disabled={comment.trim().length < 3}
          />
        </ScrollView>
      </SafeAreaView>
    </DismissableModal>
  );
}

const styles = StyleSheet.create({
  sheet: {
    width: "100%",
    maxHeight: "88%",
    backgroundColor: COLORS.bgPrimary,
    borderTopLeftRadius: RADII.sheet,
    borderTopRightRadius: RADII.sheet,
    padding: SPACING.lg,
  },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: 6,
  },
  title: {
    fontSize: 17,
    fontWeight: "700",
    color: COLORS.textPrimary,
    flex: 1,
    paddingRight: 8,
  },
  closeBtn: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  subtext: {
    fontSize: 12,
    color: COLORS.textSecondary,
    marginBottom: SPACING.base,
  },
  starsRow: {
    flexDirection: "row",
    justifyContent: "center",
    gap: SPACING.md,
    marginBottom: SPACING.base,
  },
  starBtn: {
    padding: 4,
  },
  input: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.input,
    padding: SPACING.md,
    minHeight: 96,
    textAlignVertical: "top",
    fontSize: 14,
    color: COLORS.textPrimary,
    marginBottom: SPACING.base,
  },
  errorText: {
    fontSize: 13,
    color: COLORS.brandPrimary,
    marginBottom: SPACING.sm,
  },
});
