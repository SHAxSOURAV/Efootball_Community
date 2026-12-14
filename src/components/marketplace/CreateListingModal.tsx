import { useState } from "react";
import {
  ActivityIndicator,
  Image,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import * as ImagePicker from "expo-image-picker";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ImagePlus, X } from "lucide-react-native";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { DismissableModal } from "@/components/common/DismissableModal";
import { marketplaceService } from "@/services/marketplaceService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { ApiErrorPayload } from "@/types";
import { hapticError, hapticSelection, hapticSuccess } from "@/utils/haptics";

interface CreateListingModalProps {
  visible: boolean;
  onClose: () => void;
  onCreated?: () => void;
}

const TOTAL_STEPS = 3;

export function CreateListingModal({
  visible,
  onClose,
  onCreated,
}: CreateListingModalProps) {
  const queryClient = useQueryClient();
  const [step, setStep] = useState(1);

  const [title, setTitle] = useState("");
  const [tagsInput, setTagsInput] = useState("");
  const [division, setDivision] = useState("");
  const [loginTypes, setLoginTypes] = useState<string[]>(["Konami ID"]);
  const [teamStrength, setTeamStrength] = useState("");

  const [gamePlanImage, setGamePlanImage] = useState("");
  const [uploading, setUploading] = useState(false);
  const [description, setDescription] = useState("");

  const [priceType, setPriceType] = useState<"FIXED" | "NEGOTIABLE">("FIXED");
  const [priceText, setPriceText] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const resetForm = () => {
    setStep(1);
    setTitle("");
    setTagsInput("");
    setDivision("");
    setLoginTypes(["Konami ID"]);
    setTeamStrength("");
    setGamePlanImage("");
    setDescription("");
    setPriceType("FIXED");
    setPriceText("");
    setErrorMsg(null);
  };

  const handleClose = () => {
    resetForm();
    onClose();
  };

  const createMutation = useMutation({
    mutationFn: marketplaceService.createListing,
    onSuccess: () => {
      hapticSuccess();
      void queryClient.invalidateQueries({ queryKey: ["marketplace-listings"] });
      void queryClient.invalidateQueries({ queryKey: ["my-marketplace-listings"] });
      resetForm();
      onCreated?.();
      onClose();
    },
    onError: (err: ApiErrorPayload) => {
      hapticError();
      setErrorMsg(err.message || "Could not publish listing");
    },
  });

  const handlePickImage = async () => {
    const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) {
      setErrorMsg("Photo permission is required to upload gameplan.");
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
      const url = await marketplaceService.uploadImage({
        uri: asset.uri,
        fileName: asset.fileName,
        mimeType: asset.mimeType,
        fileSize: asset.fileSize,
      });
      setGamePlanImage(url);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Image upload failed");
    } finally {
      setUploading(false);
    }
  };

  const parsedTags = tagsInput
    .split(",")
    .map((t) => t.trim().replace(/^#/, "").replace(/\s+/g, " ").toLowerCase())
    .filter(Boolean)
    .slice(0, 8);

  const toggleLoginType = (opt: string) => {
    hapticSelection();
    setLoginTypes((prev) =>
      prev.includes(opt) ? prev.filter((item) => item !== opt) : [...prev, opt]
    );
  };

  const handleNext = () => {
    setErrorMsg(null);
    if (step === 1) {
      if (title.trim().length < 3) {
        setErrorMsg("Account name must be at least 3 characters.");
        return;
      }
      if (parsedTags.length === 0) {
        setErrorMsg("Add at least 1 tag separated by commas (e.g. messi 10, 7 paid card).");
        return;
      }
      if (loginTypes.length === 0) {
        setErrorMsg("Select at least 1 link type.");
        return;
      }
      setStep(2);
      return;
    }
    if (step === 2) {
      if (!gamePlanImage) {
        setErrorMsg("Upload your gameplan screenshot.");
        return;
      }
      if (description.trim().length < 10) {
        setErrorMsg("Description must be at least 10 characters.");
        return;
      }
      setStep(3);
    }
  };

  const handleSubmit = () => {
    setErrorMsg(null);
    const priceCoins = Number(priceText);
    if (!Number.isInteger(priceCoins) || priceCoins < 10 || priceCoins % 10 !== 0) {
      setErrorMsg("Price must be a multiple of 10 COIN (e.g. 30, 450).");
      return;
    }
    const strengthNum = teamStrength.trim() ? Number(teamStrength.trim()) : undefined;
    if (
      strengthNum !== undefined &&
      (!Number.isInteger(strengthNum) || strengthNum < 1000 || strengthNum > 5000)
    ) {
      setErrorMsg("Team strength must be between 1000 and 5000.");
      return;
    }
    createMutation.mutate({
      title: title.trim(),
      tags: parsedTags,
      gamePlanImage,
      description: description.trim(),
      priceType,
      priceCoins,
      teamStrength: strengthNum,
      division: division.trim() || undefined,
      loginTypes,
      loginType: loginTypes.join(", "),
    });
  };

  const progressPct = `${Math.round((step / TOTAL_STEPS) * 100)}%` as const;

  return (
    <DismissableModal visible={visible} onClose={handleClose}>
      <SafeAreaView style={[styles.sheet, styles.kbWrap]} edges={["bottom"]}>
            <View style={styles.header}>
              <View>
                <Text style={styles.title}>List eFootball Account</Text>
                <Text style={styles.stepLabel}>
                  Step {step} of {TOTAL_STEPS}
                </Text>
              </View>
              <TouchableOpacity onPress={handleClose} hitSlop={10} style={styles.closeBtn}>
                <X size={18} color={COLORS.textPrimary} strokeWidth={2} />
              </TouchableOpacity>
            </View>

            <View style={styles.progressTrack}>
              <View style={[styles.progressFill, { width: progressPct }]} />
            </View>

            <ScrollView
              showsVerticalScrollIndicator={false}
              keyboardShouldPersistTaps="handled"
              contentContainerStyle={styles.body}
            >
              {step === 1 ? (
                <>
                  <Text style={styles.label}>Account Name</Text>
                  <TextInput
                    style={styles.input}
                    placeholder="e.g. Epic Messi 3150 Squad"
                    placeholderTextColor={COLORS.textMutedSpec}
                    value={title}
                    onChangeText={setTitle}
                    maxLength={80}
                  />

                  <Text style={styles.label}>Tags</Text>
                  <TextInput
                    style={styles.input}
                    placeholder="messi 10, 7 paid card"
                    placeholderTextColor={COLORS.textMutedSpec}
                    value={tagsInput}
                    onChangeText={setTagsInput}
                    autoCapitalize="none"
                  />

                  <View style={styles.row2}>
                    <View style={styles.col}>
                      <Text style={styles.label}>Team Strength</Text>
                      <TextInput
                        style={styles.input}
                        placeholder="3150"
                        placeholderTextColor={COLORS.textMutedSpec}
                        value={teamStrength}
                        onChangeText={setTeamStrength}
                        keyboardType="number-pad"
                        maxLength={4}
                      />
                    </View>
                    <View style={styles.col}>
                      <Text style={styles.label}>Division</Text>
                      <TextInput
                        style={styles.input}
                        placeholder="Div 1"
                        placeholderTextColor={COLORS.textMutedSpec}
                        value={division}
                        onChangeText={setDivision}
                        maxLength={40}
                      />
                    </View>
                  </View>

                  <Text style={styles.label}>Link Type (select one or more)</Text>
                  <View style={styles.chipRow}>
                    {["Konami ID", "Google Play", "Game Center", "G-Lost"].map((opt) => {
                      const selected = loginTypes.includes(opt);
                      return (
                        <TouchableOpacity
                          key={opt}
                          onPress={() => toggleLoginType(opt)}
                          style={[
                            styles.choiceChip,
                            selected && styles.choiceChipActive,
                          ]}
                        >
                          <Text
                            style={[
                              styles.choiceText,
                              selected && styles.choiceTextActive,
                            ]}
                          >
                            {opt}
                          </Text>
                        </TouchableOpacity>
                      );
                    })}
                  </View>
                  {loginTypes.includes("G-Lost") ? (
                    <Text style={styles.hint}>
                      G-Lost marks Google Play access lost. Disclose recovery details in description.
                    </Text>
                  ) : null}
                </>
              ) : null}

              {step === 2 ? (
                <>
                  <Text style={styles.label}>Gameplan Screenshot</Text>
                  <TouchableOpacity
                    onPress={handlePickImage}
                    disabled={uploading}
                    style={styles.uploadBox}
                  >
                    {uploading ? (
                      <ActivityIndicator color={COLORS.brandPrimary} />
                    ) : gamePlanImage ? (
                      <Image source={{ uri: gamePlanImage }} style={styles.previewImg} />
                    ) : (
                      <View style={styles.uploadEmpty}>
                        <ImagePlus size={24} color={COLORS.textSecondary} strokeWidth={1.75} />
                        <Text style={styles.uploadText}>Tap to upload gameplan</Text>
                      </View>
                    )}
                  </TouchableOpacity>

                  <Text style={styles.label}>Description</Text>
                  <TextInput
                    style={[styles.input, styles.textArea]}
                    placeholder="Key epics, boosters, managers, coins, email change ready"
                    placeholderTextColor={COLORS.textMutedSpec}
                    value={description}
                    onChangeText={setDescription}
                    multiline
                    maxLength={1000}
                  />
                </>
              ) : null}

              {step === 3 ? (
                <>
                  <Text style={styles.label}>Price Mode</Text>
                  <View style={styles.chipRow}>
                    {(["FIXED", "NEGOTIABLE"] as const).map((mode) => (
                      <TouchableOpacity
                        key={mode}
                        onPress={() => {
                          hapticSelection();
                          setPriceType(mode);
                        }}
                        style={[
                          styles.choiceChip,
                          priceType === mode && styles.choiceChipActive,
                        ]}
                      >
                        <Text
                          style={[
                            styles.choiceText,
                            priceType === mode && styles.choiceTextActive,
                          ]}
                        >
                          {mode === "FIXED" ? "Fixed Price" : "Negotiable"}
                        </Text>
                      </TouchableOpacity>
                    ))}
                  </View>
                  <Text style={styles.hint}>
                    {priceType === "FIXED"
                      ? "Only buyers with balance >= listing price can start chat."
                      : "Any buyer can message and negotiate before your offer."}
                  </Text>

                  <Text style={styles.label}>Price in COIN (1 COIN = 1 BDT, multiple of 10)</Text>
                  <TextInput
                    style={styles.input}
                    placeholder="e.g. 450"
                    placeholderTextColor={COLORS.textMutedSpec}
                    value={priceText}
                    onChangeText={setPriceText}
                    keyboardType="number-pad"
                    maxLength={7}
                  />
                  <Text style={styles.hint}>
                    Seller posts in COIN; buyer pays COIN through escrow.
                  </Text>

                  <View style={styles.summaryBox}>
                    <Text style={styles.summaryTitle}>{title.trim()}</Text>
                    <Text style={styles.summaryMeta}>
                      {parsedTags.map((t) => `#${t}`).join("  ")}
                    </Text>
                    <Text style={styles.summaryMeta}>
                      Escrow releases when buyer confirms OK or after 10h.
                    </Text>
                  </View>
                </>
              ) : null}

              {errorMsg ? <Text style={styles.errorText}>{errorMsg}</Text> : null}
            </ScrollView>

            <View style={styles.footerRow}>
              {step > 1 ? (
                <PrimaryButton
                  title="Back"
                  variant="secondary"
                  onPress={() => {
                    setErrorMsg(null);
                    setStep((s) => s - 1);
                  }}
                  style={styles.backBtn}
                />
              ) : null}
              {step < TOTAL_STEPS ? (
                <PrimaryButton title="Next" onPress={handleNext} style={styles.nextBtn} />
              ) : (
                <PrimaryButton
                  title="Publish Listing"
                  onPress={handleSubmit}
                  loading={createMutation.isPending}
                  style={styles.nextBtn}
                />
              )}
            </View>
          </SafeAreaView>
    </DismissableModal>
  );
}

const styles = StyleSheet.create({
  kbWrap: {
    width: "100%",
    maxHeight: "90%",
  },
  sheet: {
    backgroundColor: COLORS.bgPrimary,
    borderTopLeftRadius: RADII.sheet,
    borderTopRightRadius: RADII.sheet,
    padding: SPACING.lg,
  },
  header: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    marginBottom: SPACING.md,
  },
  title: {
    fontSize: 18,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  stepLabel: {
    fontSize: 12,
    color: COLORS.textSecondary,
    marginTop: 2,
    fontVariant: ["tabular-nums"],
  },
  closeBtn: {
    width: 34,
    height: 34,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  progressTrack: {
    height: 6,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    overflow: "hidden",
    marginBottom: SPACING.base,
  },
  progressFill: {
    height: "100%",
    backgroundColor: COLORS.brandPrimary,
    borderRadius: RADII.pill,
  },
  body: {
    paddingBottom: SPACING.md,
  },
  label: {
    fontSize: 12,
    fontWeight: "600",
    color: COLORS.textSecondary,
    marginBottom: 6,
  },
  input: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.input,
    paddingHorizontal: SPACING.md,
    paddingVertical: 12,
    fontSize: 14,
    color: COLORS.textPrimary,
    marginBottom: SPACING.md,
  },
  textArea: {
    minHeight: 100,
    textAlignVertical: "top",
  },
  row2: {
    flexDirection: "row",
    gap: SPACING.md,
  },
  col: {
    flex: 1,
  },
  chipRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: SPACING.sm,
    marginBottom: SPACING.md,
  },
  choiceChip: {
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
  },
  choiceChipActive: {
    backgroundColor: COLORS.brandTint,
  },
  choiceText: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  choiceTextActive: {
    color: COLORS.brandPrimary,
  },
  uploadBox: {
    height: 170,
    borderRadius: RADII.lg,
    backgroundColor: COLORS.bgSurface,
    overflow: "hidden",
    justifyContent: "center",
    alignItems: "center",
    marginBottom: SPACING.md,
  },
  uploadEmpty: {
    alignItems: "center",
    gap: 8,
  },
  uploadText: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  previewImg: {
    width: "100%",
    height: "100%",
    resizeMode: "cover",
  },
  hint: {
    fontSize: 12,
    color: COLORS.textSecondary,
    marginBottom: SPACING.md,
  },
  summaryBox: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.sm,
    padding: SPACING.md,
    gap: 4,
    marginBottom: SPACING.md,
  },
  summaryTitle: {
    fontSize: 14,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  summaryMeta: {
    fontSize: 12,
    color: COLORS.textSecondary,
  },
  errorText: {
    fontSize: 13,
    color: COLORS.brandPrimary,
    fontWeight: "600",
    marginBottom: SPACING.sm,
  },
  footerRow: {
    flexDirection: "row",
    gap: SPACING.md,
    paddingTop: SPACING.sm,
  },
  backBtn: {
    flex: 1,
  },
  nextBtn: {
    flex: 2,
  },
});
