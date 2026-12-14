import { InfiniteData, QueryClient, QueryKey } from "@tanstack/react-query";
import { PostItem } from "@/types";

type PostPage = { data: PostItem[]; meta: unknown };
type PostInfiniteData = InfiniteData<PostPage, unknown>;

export interface OptimisticLikeContext {
  snapshots: Array<[QueryKey, PostInfiniteData | undefined]>;
}

const POST_LIST_KEYS: QueryKey[] = [["posts-feed"], ["profile-post-list"]];

function mapPostsInInfiniteCache(
  old: PostInfiniteData | undefined,
  postId: string,
  updater: (post: PostItem) => PostItem
): PostInfiniteData | undefined {
  if (!old) return old;
  return {
    ...old,
    pages: old.pages.map((page) => ({
      ...page,
      data: page.data.map((p) => (p._id === postId ? updater(p) : p)),
    })),
  };
}

export async function applyOptimisticPostLike(
  queryClient: QueryClient,
  postId: string
): Promise<OptimisticLikeContext> {
  const cancelPromise = Promise.all(
    POST_LIST_KEYS.map((queryKey) => queryClient.cancelQueries({ queryKey }))
  );

  const snapshots: Array<[QueryKey, PostInfiniteData | undefined]> = [];
  for (const queryKey of POST_LIST_KEYS) {
    snapshots.push(...queryClient.getQueriesData<PostInfiniteData>({ queryKey }));
    queryClient.setQueriesData<PostInfiniteData>({ queryKey }, (old) =>
      mapPostsInInfiniteCache(old, postId, (p) => {
        const nextLiked = !p.isLiked;
        const delta = nextLiked ? 1 : -1;
        return {
          ...p,
          isLiked: nextLiked,
          likeCount: Math.max(0, (p.likeCount ?? 0) + delta),
        };
      })
    );
  }

  await cancelPromise;
  return { snapshots };
}

export function applyConfirmedPostLike(
  queryClient: QueryClient,
  postId: string,
  liked: boolean,
  likeCount: number
): void {
  for (const queryKey of POST_LIST_KEYS) {
    queryClient.setQueriesData<PostInfiniteData>({ queryKey }, (old) =>
      mapPostsInInfiniteCache(old, postId, (p) => ({
        ...p,
        isLiked: liked,
        likeCount,
      }))
    );
  }
}

export function rollbackOptimisticPostLike(
  queryClient: QueryClient,
  context?: OptimisticLikeContext
): void {
  if (!context?.snapshots) return;
  for (const [key, data] of context.snapshots) {
    queryClient.setQueryData(key, data);
  }
}

export function adjustPostCommentCount(
  queryClient: QueryClient,
  postId: string,
  delta: number
): void {
  for (const queryKey of POST_LIST_KEYS) {
    queryClient.setQueriesData<PostInfiniteData>({ queryKey }, (old) =>
      mapPostsInInfiniteCache(old, postId, (p) => ({
        ...p,
        commentCount: Math.max(0, (p.commentCount ?? 0) + delta),
      }))
    );
  }
}
