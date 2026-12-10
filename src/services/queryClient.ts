import { QueryClient } from "@tanstack/react-query";

export const appQueryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 1000 * 60 * 10, // 10 minutes
      gcTime: 1000 * 60 * 30, // 30 minutes
      retry: 1,
    },
  },
});

export async function clearQueryCache(): Promise<void> {
  await appQueryClient.cancelQueries();
  appQueryClient.clear();
}

export function invalidateProfileDerivedQueries(): void {
  void appQueryClient.invalidateQueries({ queryKey: ["posts-feed"] });
  void appQueryClient.invalidateQueries({ queryKey: ["profile-post-list"] });
  void appQueryClient.invalidateQueries({ queryKey: ["post-comments"] });
  void appQueryClient.invalidateQueries({ queryKey: ["profile-follow-list"] });
  void appQueryClient.invalidateQueries({ queryKey: ["public-player-profile"] });
}
