import { ProfilePostListScreen } from "@/components/profile/ProfilePostListScreen";

export default function LikedPostsScreen() {
  return (
    <ProfilePostListScreen
      mode="liked"
      title="Liked Posts"
      emptyTitle="No liked posts yet"
      emptySubtitle="Posts you like on the Home feed will be collected here."
    />
  );
}
