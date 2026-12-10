import { useState } from "react";
import { KeyboardAvoidingView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocalSearchParams, useRouter } from "expo-router";
import { ProfileForm } from "@/components/profile/ProfileForm";
import { invalidateProfileDerivedQueries } from "@/services/queryClient";
import { userService } from "@/services/userService";
import { useAuthStore } from "@/store/authStore";
import { COLORS, SPACING } from "@/theme/tokens";
import { UpdateProfilePayload } from "@/types";
import { hapticError, hapticSuccess } from "@/utils/haptics";

export default function CompleteProfileScreen() {
  const router = useRouter();
  const params = useLocalSearchParams<{ name?: string }>();
  const queryClient = useQueryClient();
  const userEmail = useAuthStore((s) => s.userEmail);
  const [serverError, setServerError] = useState<string | null>(null);

  const profileQuery = useQuery({
    queryKey: ["user-profile"],
    queryFn: async () => (await userService.getProfile()).data,
  });

  const saveMutation = useMutation({
    mutationFn: userService.updateProfile,
    onSuccess: (res) => {
      hapticSuccess();
      queryClient.setQueryData(["user-profile"], res.data);
      invalidateProfileDerivedQueries();
      router.replace("/(tabs)");
    },
    onError: (err: { message?: string }) => {
      hapticError();
      setServerError(err.message || "Could not save profile.");
    },
  });

  const handleSubmit = async (payload: UpdateProfilePayload) => {
    setServerError(null);
    await saveMutation.mutateAsync(payload);
  };

  return (
    <SafeAreaView style={styles.safe}>
      <KeyboardAvoidingView style={styles.flex} behavior="padding">
        <View style={styles.header}>
          <Text style={styles.title}>Complete Your Profile</Text>
          <Text style={styles.subtitle}>
            Personalize your eFootball card, play style, and game plan. You can edit
            or skip anytime.
          </Text>
        </View>

        <ProfileForm
          initialProfile={profileQuery.data}
          initialName={params.name}
          emailFallback={userEmail}
          submitLabel="Save & Continue"
          onSubmit={handleSubmit}
          onSkip={() => router.replace("/(tabs)")}
          saving={saveMutation.isPending}
          serverError={serverError}
        />
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: {
    flex: 1,
    backgroundColor: COLORS.bgPrimary,
  },
  flex: {
    flex: 1,
  },
  header: {
    paddingHorizontal: SPACING.xl,
    paddingTop: SPACING.base,
    paddingBottom: SPACING.sm,
  },
  title: {
    fontSize: 26,
    fontWeight: "800",
    color: COLORS.textPrimary,
    letterSpacing: -0.4,
  },
  subtitle: {
    marginTop: 6,
    fontSize: 14,
    lineHeight: 20,
    color: COLORS.textSecondary,
  },
});
