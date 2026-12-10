import { useState } from "react";
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import { SafeAreaView } from "react-native-safe-area-context";
import { ArrowLeft } from "lucide-react-native";
import { ProfileForm } from "@/components/profile/ProfileForm";
import { invalidateProfileDerivedQueries } from "@/services/queryClient";
import { userService } from "@/services/userService";
import { useAuthStore } from "@/store/authStore";
import { COLORS, RADII, SPACING } from "@/theme/tokens";
import { UpdateProfilePayload } from "@/types";
import { hapticError, hapticLight, hapticSuccess } from "@/utils/haptics";

export default function EditProfileScreen() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const userEmail = useAuthStore((s) => s.userEmail);
  const [serverError, setServerError] = useState<string | null>(null);

  const profileQuery = useQuery({
    queryKey: ["user-profile"],
    queryFn: async () => {
      const res = await userService.getProfile();
      return res.data;
    },
  });

  const updateMutation = useMutation({
    mutationFn: userService.updateProfile,
    onSuccess: (res) => {
      hapticSuccess();
      queryClient.setQueryData(["user-profile"], res.data);
      invalidateProfileDerivedQueries();
      router.back();
    },
    onError: (err: { message?: string }) => {
      hapticError();
      setServerError(err.message || "Could not update profile.");
    },
  });

  const handleSubmit = async (payload: UpdateProfilePayload) => {
    setServerError(null);
    await updateMutation.mutateAsync(payload);
  };

  return (
    <SafeAreaView style={styles.flex} edges={["top", "bottom"]}>
      <KeyboardAvoidingView style={styles.flex} behavior="padding">
        <View style={styles.topRow}>
          <TouchableOpacity
            onPress={() => {
              hapticLight();
              router.back();
            }}
            hitSlop={10}
            style={styles.backBtn}
          >
            <ArrowLeft size={18} color={COLORS.textPrimary} strokeWidth={2} />
          </TouchableOpacity>
          <Text style={styles.heading}>Edit Profile</Text>
        </View>

        {profileQuery.isLoading ? (
          <View style={styles.center}>
            <ActivityIndicator size="small" color={COLORS.brandPrimary} />
          </View>
        ) : (
          <ProfileForm
            initialProfile={profileQuery.data}
            emailFallback={userEmail}
            submitLabel="Save Changes"
            onSubmit={handleSubmit}
            saving={updateMutation.isPending}
            serverError={serverError}
          />
        )}
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  flex: {
    flex: 1,
    backgroundColor: COLORS.bgPrimary,
  },
  topRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.md,
    paddingHorizontal: SPACING.xl,
    paddingVertical: SPACING.md,
  },
  backBtn: {
    width: 38,
    height: 38,
    borderRadius: RADII.pill,
    backgroundColor: COLORS.bgSurface,
    alignItems: "center",
    justifyContent: "center",
  },
  heading: {
    fontSize: 18,
    fontWeight: "700",
    color: COLORS.textPrimary,
  },
  center: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
  },
});
