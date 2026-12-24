import { useQuery } from "@tanstack/react-query";

import { fetchDashboard } from "../dashboard";
import type { ApiError } from "../errors";
import type { DashboardResponse } from "../types";
import { queryKeys } from "./keys";

/** Always read again when the Dashboard opens: it reflects the latest saved profile,
 *  catalogue and Copilot activity (no stale figures). */
export function useDashboard() {
  return useQuery<DashboardResponse, ApiError>({
    queryKey: queryKeys.dashboard,
    queryFn: fetchDashboard,
    staleTime: 0,
    refetchOnMount: "always",
    retry: false,
  });
}
