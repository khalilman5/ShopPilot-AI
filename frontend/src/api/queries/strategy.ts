import { useMutation, useQuery } from "@tanstack/react-query";

import type { ApiError } from "../errors";
import { analyzeStrategy, generateCampaign } from "../strategy";
import type { AnalyzeResponse, CampaignOptions, CampaignResponse } from "../types";
import { queryKeys } from "./keys";

export interface AnalysisParams {
  simulation_week: "2018-06-16" | "2018-06-23";
  language: "fr" | "ary" | null;
  include_insights: boolean;
}

/** One analysis per set of parameters, run only when asked (enabled) and kept in cache:
 *  coming back to the page shows it again without a new call. Ma boutique invalidates it. */
export function useStrategyAnalysis(params: AnalysisParams, { enabled }: { enabled: boolean }) {
  return useQuery<AnalyzeResponse, ApiError>({
    queryKey: queryKeys.strategy.analysis(params),
    queryFn: () => analyzeStrategy(params),
    enabled,
    retry: false,
    staleTime: Infinity,
  });
}

export function useGenerateCampaign() {
  return useMutation<CampaignResponse, ApiError, CampaignOptions>({ mutationFn: (options) => generateCampaign(options) });
}
