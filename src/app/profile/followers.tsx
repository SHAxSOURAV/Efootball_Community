import { ProfileFollowListScreen } from "@/components/profile/ProfileFollowListScreen";

export default function FollowersScreen() {
  return (
    <ProfileFollowListScreen
      direction="followers"
      title="Followers"
      emptyTitle="No followers yet"
      emptySubtitle="Players who follow your profile will appear here."
    />
  );
}
