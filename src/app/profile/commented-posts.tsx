import { ProfilePostListScreen } from "@/components/profile/ProfilePostListScreen";

export default function CommentedPostsScreen() {
  return (
    <ProfilePostListScreen
      mode="commented"
      title="Commented Posts"
      emptyTitle="No commented posts yet"
      emptySubtitle="Posts you comment on will show up here with your latest reply."
    />
  );
}
