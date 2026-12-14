import { useEffect, useState } from "react";
import {
  ActivityIndicator,
  Image,
  Platform,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import * as ImagePicker from "expo-image-picker";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ChevronRight,
  Globe,
  ImagePlus,
  Lock,
  X,
} from "lucide-react-native";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { DismissableModal } from "@/components/common/DismissableModal";
import { feedbackService } from "@/services/feedbackService";
import { getInstalledAppVersion } from "@/services/updateService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import {
  ApiErrorPayload,
  FeedbackCategoryId,
  FeedbackFlowCategory,
  FeedbackFollowUpAnswer,
  FeedbackVisibility,
} from "@/types";
import { hapticError, hapticLight, hapticSelection, hapticSuccess } from "@/utils/haptics";

export const FALLBACK_FEEDBACK_CATEGORIES: FeedbackFlowCategory[] = [
  {
    id: "feature_request",
    label: "Request a Feature",
    subtitle: "Suggest new tools, improvements, or game utilities",
    defaultVisibility: "public",
    questions: [
      {
        id: "area",
        prompt: "Which part of the app should this improve?",
        options: [
          "Home & Posts",
          "Buy & Sell",
          "Giveaways & Rewards",
          "Chat & Match Rooms",
          "Wallet & Coins",
          "Other",
        ],
      },
      {
        id: "impact",
        prompt: "How important is this feature for you?",
        options: ["Nice to have", "Improves daily use", "Urgently needed"],
      },
    ],
  },
  {
    id: "bug_report",
    label: "Report a Bug",
    subtitle: "Something crashed, froze, or worked unexpectedly",
    defaultVisibility: "public",
    questions: [
      {
        id: "area",
        prompt: "Where did the bug happen?",
        options: [
          "Login / Account",
          "Home Feed / Posts",
          "Buy & Sell / Trade Chat",
          "Giveaways / Daily Bonus",
          "Notifications",
          "Wallet / Top-Up",
          "Profile",
        ],
      },
      {
        id: "frequency",
        prompt: "How often does this happen?",
        options: ["Always happens", "Sometimes", "Happened once"],
      },
    ],
  },
  {
    id: "account_issue",
    label: "Account Issue",
    subtitle: "Login, OTP, profile update, or restriction help",
    defaultVisibility: "private",
    questions: [
      {
        id: "area",
        prompt: "What kind of account issue are you facing?",
        options: [
          "Login / Password / OTP",
          "Google Sign-In",
          "Profile Update",
          "Restriction / Ban Review",
          "Other",
        ],
      },
      {
        id: "urgency",
        prompt: "How urgent is this issue?",
        options: ["Blocked from using app", "Feature limited", "General question"],
      },
    ],
  },
  {
    id: "payment_wallet",
    label: "Wallet & Coins",
    subtitle: "Top-up, withdrawal, Sparks, or balance questions",
    defaultVisibility: "private",
    questions: [
      {
        id: "area",
        prompt: "Which wallet action does this relate to?",
        options: [
          "bKash Top-Up",
          "Coin Withdrawal",
          "Sparks / Promo Rewards",
          "Balance Mismatch",
        ],
      },
      {
        id: "urgency",
        prompt: "What best describes the situation?",
        options: ["Pending review > 24h", "Rejected / Reversed", "General help"],
      },
    ],
  },
  {
    id: "marketplace_trade",
    label: "Buy & Sell Trade",
    subtitle: "Escrow deal, offer, or listing concerns",
    defaultVisibility: "private",
    questions: [
      {
        id: "area",
        prompt: "What part of Buy & Sell needs attention?",
        options: [
          "Listing / Search",
          "Offer / Coin Escrow",
          "Delivery / 10h Timer",
          "Dispute / Report User",
        ],
      },
      {
        id: "urgency",
        prompt: "Current status of the trade?",
        options: ["Coins currently in escrow", "Completed trade", "General suggestion"],
      },
    ],
  },
  {
    id: "other",
    label: "Other Feedback",
    subtitle: "Design thoughts, moderation, or general comments",
    defaultVisibility: "public",
    questions: [
      {
        id: "area",
        prompt: "Which topic fits best?",
        options: ["App Speed & Design", "Community & Moderation", "General Suggestion"],
      },
    ],
  },
];

interface FeedbackWizardModalProps {
  visible: boolean;
  categories: FeedbackFlowCategory[];
  onClose: () => void;
  onSubmitted?: (visibility: FeedbackVisibility) => void;
}

export function FeedbackWizardModal({
  visible,
  categories,
  onClose,
  onSubmitted,
}: FeedbackWizardModalProps) {
  const queryClient = useQueryClient();
  const activeCategories =
    categories.length > 0 ? categories : FALLBACK_FEEDBACK_CATEGORIES;

  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [selectedCategoryId, setSelectedCategoryId] =
    useState<FeedbackCategoryId | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [visibility, setVisibility] = useState<FeedbackVisibility>("public");
  const [subject, setSubject] = useState("");
  const [details, setDetails] = useState("");
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!visible) return;
    setStep(1);
    setSelectedCategoryId(null);
    setAnswers({});
    setVisibility("public");
    setSubject("");
    setDetails("");
    setImageUrl(null);
    setUploading(false);
    setErrorMsg(null);
  }, [visible]);

  const currentCategory =
    activeCategories.find((c) => c.id === selectedCategoryId) ?? null;

  const submitMutation = useMutation({
    mutationFn: feedbackService.createFeedback,
    onSuccess: (res) => {
      hapticSuccess();
      const vis = res.data?.visibility ?? visibility;
      void queryClient.invalidateQueries({ queryKey: ["public-feedbacks"] });
      void queryClient.invalidateQueries({ queryKey: ["my-feedbacks"] });
      onSubmitted?.(vis);
      onClose();
    },
    onError: (err: ApiErrorPayload) => {
      hapticError();
      setErrorMsg(err.message || "Could not submit feedback.");
    },
  });

  const handleSelectCategory = (cat: FeedbackFlowCategory) => {
    hapticSelection();
    setSelectedCategoryId(cat.id);
    setAnswers({});
    setVisibility(cat.defaultVisibility);
    setErrorMsg(null);
    setStep(cat.questions.length > 0 ? 2 : 3);
  };

  const handlePickImage = async () => {
    const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) {
      setErrorMsg("Photo permission is required to attach a picture.");
      return;
    }
    const res = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ["images"],
      quality: 0.85,
    });
    if (res.canceled || !res.assets?.[0]) return;
    const asset = res.assets[0];
    setUploading(true);
    setErrorMsg(null);
    try {
      const url = await feedbackService.uploadImage({
        uri: asset.uri,
        fileName: asset.fileName,
        mimeType: asset.mimeType,
        fileSize: asset.fileSize,
      });
      setImageUrl(url);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Image upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleNextFromStep2 = () => {
    if (!currentCategory) return;
    const missing = currentCategory.questions.find((q) => !answers[q.id]);
    if (missing) {
      hapticError();
      setErrorMsg(`Please answer: ${missing.prompt}`);
      return;
    }
    hapticLight();
    setErrorMsg(null);
    setStep(3);
  };

  const handleSubmit = () => {
    if (!currentCategory) return;
    if (subject.trim().length < 3) {
      hapticError();
      setErrorMsg("Please enter a short summary title (min 3 characters).");
      return;
    }
    if (details.trim().length < 5) {
      hapticError();
      setErrorMsg("Please describe your feedback (min 5 characters).");
      return;
    }
    if (uploading) {
      setErrorMsg("Please wait for the picture upload to finish.");
      return;
    }

    const followUpAnswers: FeedbackFollowUpAnswer[] = currentCategory.questions
      .filter((q) => answers[q.id])
      .map((q) => ({ question: q.prompt, answer: answers[q.id] }));

    const installed = getInstalledAppVersion();
    setErrorMsg(null);
    submitMutation.mutate({
      category: currentCategory.id,
      visibility,
      subject: subject.trim(),
      feedback: details.trim(),
      followUpAnswers,
      imageUrl,
      appVersion: `${installed.versionName} (${installed.versionCode})`,
      platform: Platform.OS,
    });
  };

  return (
    <DismissableModal visible={visible} onClose={onClose}>
      <View style={styles.sheet}>
          <View style={styles.topRow}>
            <View style={styles.topLeft}>
              {step > 1 ? (
                <TouchableOpacity
                  onPress={() => {
                    hapticLight();
                    setErrorMsg(null);
                    if (step === 3 && (currentCategory?.questions.length ?? 0) === 0) {
                      setStep(1);
                    } else {
                      setStep((prev) => (prev === 3 ? 2 : 1));
                    }
                  }}
                  style={styles.iconCircle}
                  accessibilityLabel="Previous step"
                >
                  <ArrowLeft size={17} color={COLORS.textPrimary} strokeWidth={2} />
                </TouchableOpacity>
              ) : null}
              <View>
                <Text style={styles.title}>Send Feedback</Text>
                <Text style={styles.stepSubtitle}>Step {step} of 3</Text>
              </View>
            </View>
            <TouchableOpacity
              onPress={onClose}
              style={styles.iconCircle}
              accessibilityLabel="Close"
            >
              <X size={17} color={COLORS.textPrimary} strokeWidth={2} />
            </TouchableOpacity>
          </View>

          <View style={styles.progressTrack}>
            <View
              style={[
                styles.progressFill,
                { width: step === 1 ? "33%" : step === 2 ? "66%" : "100%" },
              ]}
            />
          </View>

          <ScrollView
            showsVerticalScrollIndicator={false}
            keyboardShouldPersistTaps="handled"
            contentContainerStyle={styles.scrollBody}
          >
            {step === 1 ? (
              <View style={styles.stepSection}>
                <Text style={styles.stepHeading}>What is your feedback about?</Text>
                {activeCategories.map((cat) => (
                  <TouchableOpacity
                    key={cat.id}
                    activeOpacity={0.85}
                    onPress={() => handleSelectCategory(cat)}
                    style={[
                      styles.catCard,
                      selectedCategoryId === cat.id && styles.catCardActive,
                    ]}
                  >
                    <View style={styles.catTextWrap}>
                      <Text style={styles.catLabel}>{cat.label}</Text>
                      <Text style={styles.catSub}>{cat.subtitle}</Text>
                    </View>
                    <ChevronRight size={17} color={COLORS.textMutedSpec} />
                  </TouchableOpacity>
                ))}
              </View>
            ) : null}

            {step === 2 && currentCategory ? (
              <View style={styles.stepSection}>
                <Text style={styles.stepHeading}>{currentCategory.label}</Text>
                {currentCategory.questions.map((q) => (
                  <View key={q.id} style={styles.questionBlock}>
                    <Text style={styles.questionPrompt}>{q.prompt}</Text>
                    <View style={styles.optionsWrap}>
                      {q.options.map((opt) => {
                        const active = answers[q.id] === opt;
                        return (
                          <TouchableOpacity
                            key={opt}
                            activeOpacity={0.8}
                            onPress={() => {
                              hapticSelection();
                              setErrorMsg(null);
                              setAnswers((prev) => ({ ...prev, [q.id]: opt }));
                            }}
                            style={[
                              styles.optionChip,
                              active && styles.optionChipActive,
                            ]}
                          >
                            <Text
                              style={[
                                styles.optionText,
                                active && styles.optionTextActive,
                              ]}
                            >
                              {opt}
                            </Text>
                          </TouchableOpacity>
                        );
                      })}
                    </View>
                  </View>
                ))}
              </View>
            ) : null}

            {step === 3 && currentCategory ? (
              <View style={styles.stepSection}>
                <Text style={styles.fieldLabel}>Visibility</Text>
                <View style={styles.visRow}>
                  <TouchableOpacity
                    activeOpacity={0.85}
                    onPress={() => {
                      hapticSelection();
                      setVisibility("public");
                    }}
                    style={[
                      styles.visBtn,
                      visibility === "public" && styles.visBtnActive,
                    ]}
                  >
                    <Globe
                      size={15}
                      color={
                        visibility === "public"
                          ? COLORS.brandPrimary
                          : COLORS.textSecondary
                      }
                    />
                    <Text
                      style={[
                        styles.visText,
                        visibility === "public" && styles.visTextActive,
                      ]}
                    >
                      Public
                    </Text>
                  </TouchableOpacity>

                  <TouchableOpacity
                    activeOpacity={0.85}
                    onPress={() => {
                      hapticSelection();
                      setVisibility("private");
                    }}
                    style={[
                      styles.visBtn,
                      visibility === "private" && styles.visBtnActive,
                    ]}
                  >
                    <Lock
                      size={15}
                      color={
                        visibility === "private"
                          ? COLORS.brandPrimary
                          : COLORS.textSecondary
                      }
                    />
                    <Text
                      style={[
                        styles.visText,
                        visibility === "private" && styles.visTextActive,
                      ]}
                    >
                      Private
                    </Text>
                  </TouchableOpacity>
                </View>
                <Text style={styles.visHint}>
                  {visibility === "public"
                    ? "Visible on the Public Board so other players can vote on it. Avoid sharing private emails or TrxIDs."
                    : "Sent privately only to Admin support for review."}
                </Text>

                <Text style={styles.fieldLabel}>Summary Title</Text>
                <TextInput
                  value={subject}
                  onChangeText={setSubject}
                  placeholder="Short title (e.g. Add formation filter)"
                  placeholderTextColor={COLORS.textMutedSpec}
                  maxLength={120}
                  style={styles.input}
                />

                <Text style={styles.fieldLabel}>Details</Text>
                <TextInput
                  value={details}
                  onChangeText={setDetails}
                  placeholder="Write exact details, steps, or suggestions..."
                  placeholderTextColor={COLORS.textMutedSpec}
                  maxLength={2000}
                  multiline
                  textAlignVertical="top"
                  style={styles.textarea}
                />

                <Text style={styles.fieldLabel}>Screenshot / Picture (Max 1)</Text>
                {imageUrl ? (
                  <View style={styles.previewWrap}>
                    <Image source={{ uri: imageUrl }} style={styles.previewImg} />
                    <TouchableOpacity
                      onPress={() => {
                        hapticLight();
                        setImageUrl(null);
                      }}
                      style={styles.removeImgBtn}
                      accessibilityLabel="Remove picture"
                    >
                      <X size={14} color={COLORS.white} />
                    </TouchableOpacity>
                  </View>
                ) : (
                  <TouchableOpacity
                    activeOpacity={0.85}
                    onPress={handlePickImage}
                    disabled={uploading}
                    style={styles.uploadBox}
                  >
                    {uploading ? (
                      <ActivityIndicator size="small" color={COLORS.brandPrimary} />
                    ) : (
                      <>
                        <ImagePlus size={18} color={COLORS.textSecondary} />
                        <Text style={styles.uploadText}>Attach 1 Picture (Optional)</Text>
                      </>
                    )}
                  </TouchableOpacity>
                )}
              </View>
            ) : null}

            {errorMsg ? <Text style={styles.errorText}>{errorMsg}</Text> : null}
          </ScrollView>

          {step === 2 ? (
            <View style={styles.footer}>
              <PrimaryButton title="Continue" onPress={handleNextFromStep2} />
            </View>
          ) : null}
          {step === 3 ? (
            <View style={styles.footer}>
              <PrimaryButton
                title="Submit Feedback"
                loading={submitMutation.isPending}
                onPress={handleSubmit}
              />
            </View>
          ) : null}
      </View>
    </DismissableModal>
  );
}

const styles = StyleSheet.create({
  sheet: {
    width: "100%",
    backgroundColor: COLORS.bgPrimary,
    borderTopLeftRadius: RADII.sheet,
    borderTopRightRadius: RADII.sheet,
    paddingHorizontal: SPACING.lg,
    paddingTop: SPACING.md,
    paddingBottom: SPACING.xl,
    maxHeight: "90%",
  },
  topRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: 10,
  },
  topLeft: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  title: {
    fontSize: 17,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  stepSubtitle: {
    fontSize: 12,
    color: COLORS.textSecondary,
  },
  iconCircle: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  progressTrack: {
    height: 4,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    overflow: "hidden",
    marginBottom: 14,
  },
  progressFill: {
    height: "100%",
    backgroundColor: COLORS.brandPrimary,
    borderRadius: RADII.pill,
  },
  scrollBody: {
    paddingBottom: 12,
  },
  stepSection: {
    gap: 10,
  },
  stepHeading: {
    fontSize: 15,
    fontWeight: "700",
    color: COLORS.textPrimary,
    marginBottom: 2,
  },
  catCard: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    paddingHorizontal: 14,
    paddingVertical: 12,
    borderWidth: 1,
    borderColor: "transparent",
  },
  catCardActive: {
    borderColor: COLORS.brandPrimary,
    backgroundColor: COLORS.brandTint,
  },
  catTextWrap: {
    flex: 1,
    gap: 2,
    paddingRight: 8,
  },
  catLabel: {
    fontSize: 14,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  catSub: {
    fontSize: 12,
    color: COLORS.textSecondary,
  },
  questionBlock: {
    gap: 8,
    marginTop: 4,
  },
  questionPrompt: {
    fontSize: 13.5,
    fontWeight: "600",
    color: COLORS.textPrimary,
  },
  optionsWrap: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
  },
  optionChip: {
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    borderWidth: 1,
    borderColor: "#E5E7EB",
  },
  optionChipActive: {
    backgroundColor: COLORS.brandTint,
    borderColor: COLORS.brandPrimary,
  },
  optionText: {
    fontSize: 12.5,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  optionTextActive: {
    color: COLORS.brandPrimary,
  },
  fieldLabel: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textPrimary,
    marginTop: 4,
  },
  visRow: {
    flexDirection: "row",
    gap: 10,
  },
  visBtn: {
    flex: 1,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    paddingVertical: 10,
    borderRadius: RADII.sm,
    backgroundColor: COLORS.bgSurface,
    borderWidth: 1,
    borderColor: "#E5E7EB",
  },
  visBtnActive: {
    backgroundColor: COLORS.brandTint,
    borderColor: COLORS.brandPrimary,
  },
  visText: {
    fontSize: 13.5,
    fontWeight: "700",
    color: COLORS.textSecondary,
  },
  visTextActive: {
    color: COLORS.brandPrimary,
  },
  visHint: {
    fontSize: 11.5,
    lineHeight: 16,
    color: COLORS.textSecondary,
  },
  input: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.input,
    paddingHorizontal: 14,
    paddingVertical: 11,
    fontSize: 14,
    color: COLORS.textPrimary,
  },
  textarea: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.input,
    paddingHorizontal: 14,
    paddingVertical: 12,
    fontSize: 14,
    minHeight: 100,
    maxHeight: 160,
    color: COLORS.textPrimary,
  },
  uploadBox: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
    paddingVertical: 14,
    borderRadius: RADII.sm,
    borderWidth: 1,
    borderStyle: "dashed",
    borderColor: "#CBD5E1",
    backgroundColor: COLORS.bgSurface,
  },
  uploadText: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  previewWrap: {
    position: "relative",
    width: "100%",
    height: 150,
    borderRadius: RADII.sm,
    overflow: "hidden",
    backgroundColor: COLORS.bgSurface,
  },
  previewImg: {
    width: "100%",
    height: "100%",
    resizeMode: "cover",
  },
  removeImgBtn: {
    position: "absolute",
    top: 8,
    right: 8,
    width: 26,
    height: 26,
    borderRadius: RADII.pill,
    backgroundColor: "rgba(17, 17, 17, 0.72)",
    alignItems: "center",
    justifyContent: "center",
  },
  errorText: {
    marginTop: 8,
    fontSize: 12.5,
    fontWeight: "600",
    color: COLORS.brandPrimary,
  },
  footer: {
    paddingTop: 10,
  },
});
