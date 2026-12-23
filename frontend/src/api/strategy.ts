/**
 * Strategy Lab API (Part 3), as documented in backend/docs/STRATEGY_API.md.
 * The analysis is deterministic (Python); the AI explanations and the campaign call Gemini
 * on the server, which can take more than a minute.
 */
import { post, TIMEOUTS } from "./client";
import type { AnalyzeOptions, AnalyzeResponse, CampaignOptions, CampaignResponse } from "./types";

export const analyzeStrategy = (options: AnalyzeOptions) =>
  post<AnalyzeResponse, AnalyzeOptions>("/api/strategy/analyze", options, {
    timeout: options.include_insights ? TIMEOUTS.generation : TIMEOUTS.standard,
  });

export const generateCampaign = (options: CampaignOptions) =>
  post<CampaignResponse, CampaignOptions>("/api/strategy/campaign", options, { timeout: TIMEOUTS.generation });
