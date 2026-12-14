import { ProfilePostListScreen } from "@/components/profile/ProfilePostListScreen";

export default function MyPostsScreen() {
  return (
    <ProfilePostListScreen
      mode="posts"
      title="Posts"
      emptyTitle="No posts yet"
      emptySubtitle="Posts you share in the community feed will appear here."
    />
  );
}
