import { useQuery } from "@tanstack/react-query";
import { legalService } from "@/services/legalService";

export const LEGAL_BUNDLE_QUERY_KEY = ["legal", "active-bundle"] as const;

export function useLegalBundle() {
  return useQuery({
    queryKey: LEGAL_BUNDLE_QUERY_KEY,
    queryFn: legalService.getActiveBundle,
    staleTime: 1000 * 60 * 10, // 10 minutes: avoid duplicate /legal hits across auth screens
    gcTime: 1000 * 60 * 30,
    retry: 1,
  });
}
