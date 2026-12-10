import { useEffect, useState } from "react";
import {
  ActivityIndicator,
  Image,
  KeyboardAvoidingView,
  Modal,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { ImagePlus, Plus, X } from "lucide-react-native";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { postService } from "@/services/postService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { CreatePostPayload, PostItem } from "@/types";
import {
  hapticError,
  hapticLight,
  hapticSelection,
  hapticSuccess,
} from "@/utils/haptics";

interface PostComposerModalProps {
  visible: boolean;
  initialPost?: PostItem | null;
  autoPickPhoto?: boolean;
  submitting?: boolean;
  onClose: () => void;
  onSubmit: (payload: CreatePostPayload) => Promise<void>;
}

export function PostComposerModal({
  visible,
  initialPost,
  autoPickPhoto = false,
  submitting = false,
  onClose,
  onSubmit,
}: PostComposerModalProps) {
  const [headline, setHeadline] = useState("");
  const [body, setBody] = useState("");
  const [tagInput, setTagInput] = useState("");
  const [tags, setTags] = useState<string[]>([]);
  const [photos, setPhotos] = useState<string[]>([]);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!visible) return;
    setHeadline(initialPost?.headline ?? "");
    setBody(initialPost?.body ?? "");
    setTags(initialPost?.tags ?? []);
    setPhotos(initialPost?.photos ?? []);
    setTagInput("");
    setError(null);
  }, [visible, initialPost]);

  const pickPhotos = async () => {
    setError(null);
    const remaining = 2 - photos.length;
    if (remaining <= 0) {
      setError("You can attach up to 2 photos.");
      return;
    }

    let ImagePicker: typeof import("expo-image-picker");
    try {
      const { requireOptionalNativeModule } = await import("expo-modules-core");
      if (!requireOptionalNativeModule("ExponentImagePicker")) {
        setError("Image picker is unavailable in this build.");
        return;
      }
      ImagePicker = await import("expo-image-picker");
    } catch {
      setError("Image picker is unavailable in this build.");
      return;
    }

    const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) {
      setError("Media library permission is required.");
      return;
    }

    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ["images"],
      allowsMultipleSelection: remaining > 1,
      selectionLimit: remaining,
      quality: 0.9,
    });

    if (result.canceled || !result.assets?.length) return;

    const selected = result.assets.slice(0, remaining);
    setUploading(true);
    try {
      const uploadedUrls = await Promise.all(
        selected.map((asset) =>
          postService.uploadPostPhoto({
            uri: asset.uri,
            fileName: asset.fileName,
            mimeType: asset.mimeType,
            fileSize: asset.fileSize,
          })
        )
      );
      setPhotos((prev) => [...prev, ...uploadedUrls].slice(0, 2));
      hapticSuccess();
    } catch (err: unknown) {
      hapticError();
      setError(
        err instanceof Error ? err.message : "Failed to upload photo."
      );
    } finally {
      setUploading(false);
    }
  };

  useEffect(() => {
    if (visible && autoPickPhoto && !initialPost && photos.length === 0) {
      pickPhotos();
    }
  }, [visible, autoPickPhoto]);

  const addTag = () => {
    const cleaned = tagInput.trim().replace(/^#/, "").toLowerCase();
    if (!cleaned) return;
    if (tags.length >= 10) {
      setError("Maximum 10 tags allowed.");
      return;
    }
    if (!tags.includes(cleaned)) {
      hapticSelection();
      setTags((prev) => [...prev, cleaned]);
    }
    setTagInput("");
    setError(null);
  };

  const handlePublish = async () => {
    if (!body.trim()) {
      hapticError();
      setError("Write something for your post.");
      return;
    }
    setError(null);
    await onSubmit({
      headline: headline.trim() || undefined,
      body: body.trim(),
      tags,
      photos,
    });
    hapticSuccess();
  };

  return (
    <Modal
      visible={visible}
      animationType="slide"
      presentationStyle="pageSheet"
      onRequestClose={onClose}
    >
      <SafeAreaView style={styles.safe} edges={["top", "bottom"]}>
        <KeyboardAvoidingView style={styles.flex} behavior="padding">
          <View style={styles.header}>
            <TouchableOpacity
              onPress={() => {
                hapticLight();
                onClose();
              }}
              hitSlop={10}
              style={styles.iconBtn}
            >
              <X size={20} color={COLORS.textPrimary} strokeWidth={2} />
            </TouchableOpacity>
            <Text style={styles.title}>
              {initialPost ? "Edit Post" : "Create Post"}
            </Text>
            <View style={styles.headerSpacer} />
          </View>

          <ScrollView
            contentContainerStyle={styles.scroll}
            keyboardShouldPersistTaps="handled"
            showsVerticalScrollIndicator={false}
          >
            <Text style={styles.label}>Headline (Optional)</Text>
            <TextInput
              value={headline}
              onChangeText={setHeadline}
              placeholder="Give your post a headline..."
              placeholderTextColor={COLORS.textMutedSpec}
              maxLength={160}
              style={styles.input}
            />

            <Text style={styles.label}>Post</Text>
            <TextInput
              value={body}
              onChangeText={setBody}
              placeholder="What's on your mind?"
              placeholderTextColor={COLORS.textMutedSpec}
              multiline
              textAlignVertical="top"
              maxLength={5000}
              style={[styles.input, styles.textArea]}
            />

            <Text style={styles.label}>Tags (Optional)</Text>
            <View style={styles.tagInputRow}>
              <TextInput
                value={tagInput}
                onChangeText={setTagInput}
                onSubmitEditing={addTag}
                placeholder="e.g. 4-1-2-3, messi"
                placeholderTextColor={COLORS.textMutedSpec}
                returnKeyType="done"
                maxLength={30}
                style={[styles.input, styles.tagField]}
              />
              <TouchableOpacity
                onPress={addTag}
                activeOpacity={0.8}
                style={styles.addTagBtn}
              >
                <Plus size={18} color={COLORS.brandPrimary} strokeWidth={2} />
              </TouchableOpacity>
            </View>

            {tags.length > 0 ? (
              <View style={styles.tagList}>
                {tags.map((tag) => (
                  <TouchableOpacity
                    key={tag}
                    onPress={() =>
                      setTags((prev) => prev.filter((t) => t !== tag))
                    }
                    style={styles.tagChip}
                  >
                    <Text style={styles.tagChipText}>#{tag}</Text>
                    <X size={12} color={COLORS.brandPrimary} strokeWidth={2.2} />
                  </TouchableOpacity>
                ))}
              </View>
            ) : null}

            <View style={styles.photoHeader}>
              <Text style={styles.label}>Photos ({photos.length}/2)</Text>
              {photos.length < 2 ? (
                <TouchableOpacity
                  onPress={pickPhotos}
                  disabled={uploading}
                  style={styles.pickBtn}
                >
                  {uploading ? (
                    <ActivityIndicator size="small" color={COLORS.brandPrimary} />
                  ) : (
                    <>
                      <ImagePlus
                        size={16}
                        color={COLORS.brandPrimary}
                        strokeWidth={2}
                      />
                      <Text style={styles.pickBtnText}>Add Photo</Text>
                    </>
                  )}
                </TouchableOpacity>
              ) : null}
            </View>

            {photos.length > 0 ? (
              <View style={styles.photoGrid}>
                {photos.map((uri, idx) => (
                  <View key={`${uri}-${idx}`} style={styles.photoThumbWrap}>
                    <Image
                      source={{ uri }}
                      style={styles.photoThumb}
                      resizeMode="cover"
                    />
                    <TouchableOpacity
                      onPress={() =>
                        setPhotos((prev) => prev.filter((_, i) => i !== idx))
                      }
                      style={styles.removePhotoBtn}
                    >
                      <X size={14} color={COLORS.white} strokeWidth={2.2} />
                    </TouchableOpacity>
                  </View>
                ))}
              </View>
            ) : null}

            {error ? <Text style={styles.errorText}>{error}</Text> : null}

            <PrimaryButton
              title={initialPost ? "Save Post" : "Post"}
              onPress={handlePublish}
              disabled={submitting || uploading}
              loading={submitting}
              style={styles.submitBtn}
            />
          </ScrollView>
        </KeyboardAvoidingView>
      </SafeAreaView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: COLORS.bgPrimary },
  flex: { flex: 1 },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: SPACING.xl,
    paddingVertical: SPACING.md,
  },
  iconBtn: {
    width: 38,
    height: 38,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  title: { fontSize: 17, fontWeight: "700", color: COLORS.textPrimary },
  headerSpacer: { width: 38 },
  scroll: {
    paddingHorizontal: SPACING.xl,
    paddingTop: SPACING.sm,
    paddingBottom: 40,
  },
  label: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textPrimary,
    marginBottom: 8,
  },
  input: {
    backgroundColor: COLORS.bgSurface,
    borderRadius: RADII.input,
    paddingHorizontal: SPACING.base,
    height: 48,
    fontSize: 14,
    color: COLORS.textPrimary,
    marginBottom: SPACING.base,
  },
  textArea: {
    height: 130,
    paddingTop: 14,
    paddingBottom: 14,
  },
  tagInputRow: {
    flexDirection: "row",
    gap: 8,
    alignItems: "center",
    marginBottom: SPACING.sm,
  },
  tagField: { flex: 1, marginBottom: 0 },
  addTagBtn: {
    width: 48,
    height: 48,
    borderRadius: RADII.input,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
  },
  tagList: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
    marginBottom: SPACING.base,
  },
  tagChip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: RADII.pill,
  },
  tagChipText: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  photoHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginTop: 4,
    marginBottom: 8,
  },
  pickBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    backgroundColor: COLORS.brandTint,
    paddingHorizontal: 12,
    paddingVertical: 7,
    borderRadius: RADII.pill,
  },
  pickBtnText: {
    fontSize: 12,
    fontWeight: "700",
    color: COLORS.brandPrimary,
  },
  photoGrid: {
    flexDirection: "row",
    gap: 10,
    marginBottom: SPACING.base,
  },
  photoThumbWrap: {
    flex: 1,
    height: 150,
    borderRadius: RADII.input,
    overflow: "hidden",
    backgroundColor: COLORS.bgSurface,
    position: "relative",
  },
  photoThumb: { width: "100%", height: "100%" },
  removePhotoBtn: {
    position: "absolute",
    top: 8,
    right: 8,
    width: 26,
    height: 26,
    borderRadius: RADII.pill,
    backgroundColor: "rgba(17,17,17,0.72)",
    alignItems: "center",
    justifyContent: "center",
  },
  errorText: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.brandPrimary,
    marginBottom: SPACING.md,
  },
  submitBtn: { marginTop: SPACING.sm },
});
