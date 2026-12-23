import { useQuery } from "@tanstack/react-query";

import { fetchHealth } from "../health";
import { queryKeys } from "./keys";

/** Local API status (GET /health), re-checked every minute. */
export function useHealth() {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: fetchHealth,
    retry: false,
    refetchInterval: 60_000,
    staleTime: 15_000,
  });
}
