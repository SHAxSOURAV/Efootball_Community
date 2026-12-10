import { Stack } from "expo-router";

export default function ProfileActivityLayout() {
  return (
    <Stack screenOptions={{ headerShown: false, animation: "slide_from_right" }}>
      <Stack.Screen name="posts" />
      <Stack.Screen name="following" />
      <Stack.Screen name="followers" />
      <Stack.Screen name="liked-posts" />
      <Stack.Screen name="commented-posts" />
    </Stack>
  );
}
