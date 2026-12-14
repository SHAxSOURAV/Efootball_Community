import { useEffect, useMemo, useState } from "react";
import {
  ActivityIndicator,
  Image,
  Keyboard,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { Calendar, Camera, Edit3, ImagePlus, Lock } from "lucide-react-native";
import { AuthInput } from "@/components/auth/AuthInput";
import { PrimaryButton } from "@/components/auth/PrimaryButton";
import { DatePickerSheet } from "@/components/profile/DatePickerSheet";
import { FullScreenImageModal } from "@/components/profile/FullScreenImageModal";
import { userService } from "@/services/userService";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import {
  GenderOption,
  PlayStyleOption,
  UpdateProfilePayload,
  UserProfileData,
} from "@/types";
import {
  formatDobInput,
  isoToDisplayDob,
  parseDisplayDob,
  validateDobClient,
} from "@/utils/dob";
import {
  hapticError,
  hapticLight,
  hapticMedium,
  hapticSelection,
  hapticSuccess,
  hapticWarning,
} from "@/utils/haptics";
import { containsEmoji } from "@/utils/textValidators";

const GENDER_OPTIONS: Array<{ value: GenderOption; label: string }> = [
  { value: "MALE", label: "Male" },
  { value: "FEMALE", label: "Female" },
  { value: "OTHER", label: "Other" },
  { value: "PREFER_NOT_TO_SAY", label: "Prefer not to say" },
];

const PLAY_STYLE_OPTIONS: Array<{ value: PlayStyleOption; label: string }> = [
  { value: "QUICK_COUNTER", label: "Quick Counter" },
  { value: "POSSESSION_GAME", label: "Possession Game" },
  { value: "LONG_BALL_COUNTER", label: "Long Ball Counter" },
  { value: "OUT_WIDE", label: "Out Wide" },
  { value: "LONG_BALL", label: "Long Ball" },
  { value: "OVERRIDE", label: "Override" },
];

const FORMATION_REGEX = /^[1-9](?:-[1-9]){1,3}$/;

function formatFormationInput(raw: string): string {
  const digits = raw.replace(/[^1-9]/g, "").slice(0, 4);
  return digits.split("").join("-");
}

export function validateFormationClient(value: string): string | null {
  const cleaned = value.trim();
  if (!cleaned) return null;
  if (!FORMATION_REGEX.test(cleaned)) {
    return "Use 2-4 single digits with hyphens (e.g. 4-3-3 or 3-3-2-2).";
  }
  const sum = cleaned.split("-").reduce((acc, d) => acc + Number(d), 0);
  if (sum !== 10) {
    return `Digits must sum to 10 (currently ${sum}).`;
  }
  return null;
}

interface ProfileFormProps {
  initialProfile?: UserProfileData | null;
  initialName?: string | null;
  emailFallback?: string | null;
  submitLabel: string;
  onSubmit: (payload: UpdateProfilePayload) => Promise<void>;
  onSkip?: () => void;
  saving?: boolean;
  serverError?: string | null;
}

export function ProfileForm({
  initialProfile,
  initialName,
  emailFallback,
  submitLabel,
  onSubmit,
  onSkip,
  saving = false,
  serverError = null,
}: ProfileFormProps) {
  const resolvedInitialName =
    initialProfile?.name?.trim() ||
    initialProfile?.authId?.name?.trim() ||
    initialName?.trim() ||
    "";
  const [name, setName] = useState(resolvedInitialName);
  const [nameEdited, setNameEdited] = useState(false);

  useEffect(() => {
    if (!nameEdited && resolvedInitialName && !name) {
      setName(resolvedInitialName);
    }
  }, [nameEdited, resolvedInitialName, name]);
  const [phoneNumber, setPhoneNumber] = useState(
    initialProfile?.phoneNumber ?? ""
  );
  const [gender, setGender] = useState<GenderOption | undefined>(
    initialProfile?.gender ?? undefined
  );
  const [dateOfBirth, setDateOfBirth] = useState(() =>
    isoToDisplayDob(initialProfile?.dateOfBirth)
  );
  const [dobEdited, setDobEdited] = useState(false);
  const [calendarOpen, setCalendarOpen] = useState(false);

  useEffect(() => {
    const initialDisplayDob = isoToDisplayDob(initialProfile?.dateOfBirth);
    if (!dobEdited && initialDisplayDob && !dateOfBirth) {
      setDateOfBirth(initialDisplayDob);
    }
  }, [dobEdited, initialProfile?.dateOfBirth, dateOfBirth]);
  const [playStyle, setPlayStyle] = useState<PlayStyleOption | undefined>(
    initialProfile?.playStyle ?? undefined
  );
  const [favoritePlayer, setFavoritePlayer] = useState(
    initialProfile?.favoritePlayer ?? ""
  );
  const [favoriteFormation, setFavoriteFormation] = useState(
    initialProfile?.favoriteFormation ?? ""
  );
  const [profileImage, setProfileImage] = useState(
    initialProfile?.profile_image ?? ""
  );
  const [gamePlanImage, setGamePlanImage] = useState(
    initialProfile?.game_plan_image ?? ""
  );

  const [uploadingAvatar, setUploadingAvatar] = useState(false);
  const [uploadingGamePlan, setUploadingGamePlan] = useState(false);
  const [fullScreenGamePlan, setFullScreenGamePlan] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const formationError = useMemo(
    () => validateFormationClient(favoriteFormation),
    [favoriteFormation]
  );

  const dobLiveError = useMemo(
    () => validateDobClient(dateOfBirth, true),
    [dateOfBirth]
  );

  const pickAndUpload = async (type: "profile_image" | "game_plan_image") => {
    hapticMedium();
    setLocalError(null);
    let ImagePicker: typeof import("expo-image-picker");
    try {
      const { requireOptionalNativeModule } = await import("expo-modules-core");
      if (!requireOptionalNativeModule("ExponentImagePicker")) {
        setLocalError(
          "Image picker native module is missing in this dev build. Rebuild the Android dev client (npx expo run:android or eas build) to pick images."
        );
        return;
      }
      ImagePicker = await import("expo-image-picker");
      if (typeof ImagePicker?.requestMediaLibraryPermissionsAsync !== "function") {
        setLocalError(
          "Image picker is unavailable in this dev build. Rebuild the Android dev client to pick images."
        );
        return;
      }
    } catch {
      setLocalError(
        "Image picker native module is not in this dev build. Rebuild the Android dev client or use Expo Go."
      );
      return;
    }

    const permission = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!permission.granted) {
      setLocalError("Media library permission is required to pick an image.");
      return;
    }

    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ["images"],
      allowsEditing: type === "profile_image",
      aspect: type === "profile_image" ? [1, 1] : undefined,
      quality: 0.9,
    });

    if (result.canceled || !result.assets?.[0]) {
      return;
    }

    const asset = result.assets[0];
    if (type === "game_plan_image" && asset.fileSize && asset.fileSize > 10 * 1024 * 1024) {
      setLocalError("Game plan picture must be 10 MB or smaller.");
      return;
    }

    const previousUri =
      type === "profile_image" ? profileImage : gamePlanImage;
    if (type === "profile_image") {
      setProfileImage(asset.uri);
    } else {
      setGamePlanImage(asset.uri);
    }

    const setBusy =
      type === "profile_image" ? setUploadingAvatar : setUploadingGamePlan;
    setBusy(true);
    try {
      const url = await userService.uploadImageToCloudinary(type, {
        uri: asset.uri,
        fileName: asset.fileName,
        mimeType: asset.mimeType,
        fileSize: asset.fileSize,
      });
      if (type === "profile_image") {
        setProfileImage(url);
      } else {
        setGamePlanImage(url);
      }
      hapticSuccess();
    } catch (err: unknown) {
      hapticError();
      if (type === "profile_image") {
        setProfileImage(previousUri);
      } else {
        setGamePlanImage(previousUri);
      }
      setLocalError(
        err instanceof Error ? err.message : "Failed to upload image."
      );
    } finally {
      setBusy(false);
    }
  };

  const handleSave = async () => {
    if (containsEmoji(name)) {
      hapticWarning();
      setLocalError("Name cannot contain emojis.");
      return;
    }
    if (name.trim().length > 24) {
      hapticWarning();
      setLocalError("Full name must be at most 24 characters.");
      return;
    }
    if (containsEmoji(favoritePlayer)) {
      hapticWarning();
      setLocalError("Favorite player cannot contain emojis.");
      return;
    }
    if (formationError) {
      hapticWarning();
      setLocalError(formationError);
      return;
    }
    const dobError = validateDobClient(dateOfBirth, false);
    if (dobError) {
      hapticWarning();
      setLocalError(dobError);
      return;
    }
    setLocalError(null);

    const payload: UpdateProfilePayload = {};
    if (name.trim()) payload.name = name.trim();
    if (phoneNumber.trim()) payload.phoneNumber = phoneNumber.trim();
    if (gender) payload.gender = gender;
    if (dateOfBirth.trim()) {
      const parsedDob = parseDisplayDob(dateOfBirth);
      if (parsedDob) {
        payload.dateOfBirth = parsedDob.iso;
      }
    }
    if (playStyle) payload.playStyle = playStyle;
    if (favoritePlayer.trim()) payload.favoritePlayer = favoritePlayer.trim();
    if (favoriteFormation.trim()) {
      payload.favoriteFormation = favoriteFormation.trim();
    }
    if (profileImage) payload.profile_image = profileImage;
    if (gamePlanImage) payload.game_plan_image = gamePlanImage;

    await onSubmit(payload);
  };

  const displayEmail = initialProfile?.email ?? emailFallback ?? "";
  const isBusy = saving || uploadingAvatar || uploadingGamePlan;

  return (
    <ScrollView
      contentContainerStyle={styles.scroll}
      keyboardShouldPersistTaps="handled"
      showsVerticalScrollIndicator={false}
    >
      {/* Avatar 512x512 Picker */}
      <View style={styles.avatarWrap}>
        <TouchableOpacity
          activeOpacity={0.85}
          onPress={() => pickAndUpload("profile_image")}
          disabled={uploadingAvatar}
          style={styles.avatarCircle}
        >
          {profileImage ? (
            <Image source={{ uri: profileImage }} style={styles.avatarImg} />
          ) : (
            <Text style={styles.avatarFallback}>
              {(name?.[0] || displayEmail?.[0] || "E").toUpperCase()}
            </Text>
          )}
          <View style={styles.cameraBadge}>
            {uploadingAvatar ? (
              <ActivityIndicator size="small" color={COLORS.white} />
            ) : (
              <Camera size={14} color={COLORS.white} strokeWidth={2} />
            )}
          </View>
        </TouchableOpacity>
      </View>

      {/* Immutable Email */}
      {displayEmail ? (
        <View style={styles.readOnlyWrap}>
          <Text style={styles.label}>Email</Text>
          <View style={styles.readOnlyBox}>
            <Text style={styles.readOnlyText} numberOfLines={1}>
              {displayEmail}
            </Text>
            <Lock size={15} color={COLORS.textMutedSpec} strokeWidth={1.75} />
          </View>
        </View>
      ) : null}

      <AuthInput
        label="Full Name"
        placeholder="Enter your full name"
        value={name}
        maxLength={24}
        onChangeText={(value) => {
          setNameEdited(true);
          setName(value.slice(0, 24));
        }}
        error={
          name.trim().length > 24
            ? "Full name must be at most 24 characters."
            : null
        }
      />

      <AuthInput
        label="Contact Number"
        placeholder="+880 1700-000000"
        value={phoneNumber}
        onChangeText={setPhoneNumber}
        keyboardType="phone-pad"
      />

      <Text style={styles.label}>Gender</Text>
      <View style={styles.genderRow}>
        {GENDER_OPTIONS.map((opt) => {
          const active = gender === opt.value;
          return (
            <TouchableOpacity
              key={opt.value}
              activeOpacity={0.8}
              onPress={() => {
                hapticSelection();
                setGender(opt.value);
              }}
              style={[styles.pill, styles.genderPill, active && styles.pillActive]}
            >
              <Text
                numberOfLines={1}
                style={[
                  styles.pillText,
                  styles.genderPillText,
                  active && styles.pillTextActive,
                ]}
              >
                {opt.label}
              </Text>
            </TouchableOpacity>
          );
        })}
      </View>

      <AuthInput
        label="Date of Birth"
        placeholder="DD/MM/YYYY"
        value={dateOfBirth}
        onChangeText={(text) => {
          setDobEdited(true);
          setDateOfBirth(formatDobInput(text));
        }}
        keyboardType="number-pad"
        maxLength={10}
        error={dobLiveError}
        rightAccessory={
          <TouchableOpacity
            onPress={() => {
              hapticLight();
              Keyboard.dismiss();
              setCalendarOpen(true);
            }}
            hitSlop={10}
            accessibilityLabel="Open calendar date picker"
            style={styles.calendarBtn}
          >
            <Calendar size={20} color={COLORS.brandPrimary} strokeWidth={1.75} />
          </TouchableOpacity>
        }
      />

      <Text style={styles.label}>Play Style</Text>
      <View style={styles.pillGroup}>
        {PLAY_STYLE_OPTIONS.map((opt) => {
          const active = playStyle === opt.value;
          return (
            <TouchableOpacity
              key={opt.value}
              activeOpacity={0.8}
              onPress={() => {
                hapticSelection();
                setPlayStyle(opt.value);
              }}
              style={[styles.pill, active && styles.pillActive]}
            >
              <Text style={[styles.pillText, active && styles.pillTextActive]}>
                {opt.label}
              </Text>
            </TouchableOpacity>
          );
        })}
      </View>

      <AuthInput
        label="Favorite Player Name"
        placeholder="e.g. Lionel Messi"
        value={favoritePlayer}
        onChangeText={setFavoritePlayer}
      />

      <AuthInput
        label="Favorite Formation"
        placeholder="e.g. 4-1-2-3"
        value={favoriteFormation}
        onChangeText={(text) => setFavoriteFormation(formatFormationInput(text))}
        keyboardType="number-pad"
        maxLength={7}
        error={formationError}
      />

      {/* Game Plan Picture */}
      <Text style={styles.label}>Game Plan Picture</Text>
      {gamePlanImage ? (
        <View style={styles.gamePlanBox}>
          <TouchableOpacity
            activeOpacity={0.9}
            onPress={() => {
              hapticLight();
              setFullScreenGamePlan(true);
            }}
            style={styles.gamePlanImgTap}
          >
            <Image
              source={{ uri: gamePlanImage }}
              style={styles.gamePlanImg}
              resizeMode="cover"
            />
          </TouchableOpacity>
          <TouchableOpacity
            activeOpacity={0.85}
            onPress={() => pickAndUpload("game_plan_image")}
            disabled={uploadingGamePlan}
            style={styles.gamePlanEditBtn}
            hitSlop={8}
            accessibilityLabel="Change game plan picture"
          >
            {uploadingGamePlan ? (
              <ActivityIndicator size="small" color={COLORS.brandPrimary} />
            ) : (
              <Edit3 size={15} color={COLORS.brandPrimary} strokeWidth={1.75} />
            )}
          </TouchableOpacity>
        </View>
      ) : (
        <TouchableOpacity
          activeOpacity={0.85}
          onPress={() => pickAndUpload("game_plan_image")}
          disabled={uploadingGamePlan}
          style={styles.gamePlanBox}
        >
          <View style={styles.gamePlanEmpty}>
            {uploadingGamePlan ? (
              <ActivityIndicator size="small" color={COLORS.brandPrimary} />
            ) : (
              <ImagePlus
                size={24}
                color={COLORS.brandPrimary}
                strokeWidth={1.75}
              />
            )}
            <Text style={styles.gamePlanText}>
              {uploadingGamePlan
                ? "Uploading to Cloudinary..."
                : "Upload squad / game plan screenshot"}
            </Text>
          </View>
        </TouchableOpacity>
      )}

      <FullScreenImageModal
        imageUri={fullScreenGamePlan ? gamePlanImage : null}
        onClose={() => setFullScreenGamePlan(false)}
      />

      <DatePickerSheet
        visible={calendarOpen}
        value={dateOfBirth}
        onSelect={(formatted) => {
          setDobEdited(true);
          setDateOfBirth(formatted);
          setLocalError(null);
        }}
        onClear={() => {
          setDobEdited(true);
          setDateOfBirth("");
        }}
        onClose={() => setCalendarOpen(false)}
      />

      {localError || serverError ? (
        <Text style={styles.errorText}>{localError || serverError}</Text>
      ) : null}

      <PrimaryButton
        title={submitLabel}
        onPress={handleSave}
        disabled={isBusy}
        loading={saving}
        style={styles.submitBtn}
      />

      {onSkip ? (
        <PrimaryButton
          title="Skip for now"
          variant="secondary"
          onPress={onSkip}
          disabled={isBusy}
          style={styles.skipBtn}
        />
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  scroll: {
    flexGrow: 1,
    paddingHorizontal: SPACING.xl,
    paddingTop: SPACING.base,
    paddingBottom: 110,
  },
  avatarWrap: {
    alignItems: "center",
    marginBottom: SPACING.lg,
  },
  avatarCircle: {
    width: 96,
    height: 96,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
    position: "relative",
  },
  avatarImg: {
    width: 96,
    height: 96,
    borderRadius: RADII.pill,
  },
  avatarFallback: {
    fontSize: 32,
    fontWeight: "800",
    color: COLORS.brandPrimary,
  },
  cameraBadge: {
    position: "absolute",
    right: 0,
    bottom: 0,
    width: 30,
    height: 30,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.brandPrimary,
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 2,
    borderColor: COLORS.bgPrimary,
  },
  readOnlyWrap: {
    marginBottom: SPACING.base,
  },
  readOnlyBox: {
    height: 52,
    borderRadius: RADII.input,
    backgroundColor: "#E5E7EB",
    opacity: 0.78,
    paddingHorizontal: SPACING.base,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  readOnlyText: {
    fontSize: 14,
    color: "#6B7280",
    flex: 1,
    marginRight: 8,
  },
  label: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textPrimary,
    marginBottom: 8,
  },
  genderRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 6,
    marginBottom: SPACING.base,
  },
  genderPill: {
    paddingHorizontal: 10,
    paddingVertical: 8,
    flexShrink: 1,
  },
  genderPillText: {
    fontSize: 12,
  },
  pillGroup: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
    marginBottom: SPACING.base,
  },
  pill: {
    paddingHorizontal: 14,
    paddingVertical: 9,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
  },
  pillActive: {
    backgroundColor: COLORS.brandTint,
  },
  pillText: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  pillTextActive: {
    color: COLORS.brandPrimary,
  },
  gamePlanBox: {
    borderRadius: RADII.lg,
    backgroundColor: COLORS.bgSurface,
    height: 150,
    overflow: "hidden",
    marginBottom: SPACING.lg,
    position: "relative",
  },
  gamePlanImgTap: {
    width: "100%",
    height: "100%",
  },
  gamePlanImg: {
    width: "100%",
    height: "100%",
  },
  gamePlanEditBtn: {
    position: "absolute",
    top: 10,
    right: 10,
    width: 32,
    height: 32,
    borderRadius: RADII.pill,
    backgroundColor: "rgba(255, 255, 255, 0.92)",
    alignItems: "center",
    justifyContent: "center",
    shadowColor: COLORS.textPrimary,
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.14,
    shadowRadius: 4,
    elevation: 4,
  },
  gamePlanEmpty: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
    paddingHorizontal: SPACING.base,
  },
  gamePlanText: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.textSecondary,
  },
  errorText: {
    fontSize: 13,
    fontWeight: "600",
    color: COLORS.brandPrimary,
    marginBottom: SPACING.md,
  },
  calendarBtn: {
    width: 38,
    height: 38,
    borderRadius: RADII.sm,
    backgroundColor: COLORS.brandTint,
    alignItems: "center",
    justifyContent: "center",
    marginLeft: SPACING.xs,
  },
  submitBtn: {
    marginTop: SPACING.xs,
  },
  skipBtn: {
    marginTop: SPACING.sm,
  },
});
