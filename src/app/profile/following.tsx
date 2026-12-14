import { ProfileFollowListScreen } from "@/components/profile/ProfileFollowListScreen";

export default function FollowingScreen() {
  return (
    <ProfileFollowListScreen
      direction="following"
      title="Following"
      emptyTitle="Not following anyone yet"
      emptySubtitle="Follow players from the community feed to keep up with their posts."
    />
  );
}
