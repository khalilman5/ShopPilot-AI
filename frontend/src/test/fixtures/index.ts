/**
 * Real backend answers, generated with the Python service (strategy/business_service.py)
 * on a temporary database and the test simulation of backend/tests: no field is invented.
 * Strategy answers come from the real /api/strategy routes with the fake simulation and fake
 * Gemini client of backend/tests (no network, no key).
 */
import type { AuthResponse, AnalyzeResponse, CampaignResponse, CatalogueResponse, ChannelsResponse, DashboardResponse, OptionsResponse, ProfileResponse } from "@/api/types";

import catalogueEmptyDb from "./catalogue-empty-db.json";
import catalogueExcluded from "./catalogue-excluded.json";
import catalogueSaved from "./catalogue-saved.json";
import channels from "./channels.json";
import dashboard from "./dashboard.json";
import dashboardEmpty from "./dashboard-empty.json";
import options from "./options.json";
import profileNotSaved from "./profile-not-saved.json";
import profileSaved from "./profile-saved.json";
import authLoginInvalid from "./auth/login-invalid.json";
import authLogout from "./auth/logout.json";
import authMe from "./auth/me.json";
import authMeUnauthorized from "./auth/me-unauthorized.json";
import authProtectedUnauthorized from "./auth/protected-unauthorized.json";
import authRegister from "./auth/register.json";
import authRegisterEmailTaken from "./auth/register-email-taken.json";
import analyze from "./strategy/analyze.json";
import analyzeInsights from "./strategy/analyze-insights.json";
import analyzeInsightsDisabled from "./strategy/analyze-insights-disabled.json";
import analyzeNoProducts from "./strategy/analyze-no-products.json";
import analyzeProfileMissing from "./strategy/analyze-profile-missing.json";
import campaignGenerated from "./strategy/campaign-generated.json";
import campaignOutdated from "./strategy/campaign-outdated.json";
import campaignRejected from "./strategy/campaign-rejected.json";
import campaignUnavailable from "./strategy/campaign-unavailable.json";

export const fixtures = {
  /** Real answers of /api/dashboard/summary (backend TestClient, temporary databases). */
  dashboard: dashboard as unknown as DashboardResponse,
  dashboardEmpty: dashboardEmpty as unknown as DashboardResponse,
  options: options as OptionsResponse,
  profileNotSaved: profileNotSaved as ProfileResponse,
  profileSaved: profileSaved as ProfileResponse,
  channels: channels as ChannelsResponse,
  catalogueEmptyDb: catalogueEmptyDb as CatalogueResponse,
  catalogueSaved: catalogueSaved as CatalogueResponse,
  catalogueExcluded: catalogueExcluded as CatalogueResponse,
  /** Real answers of /api/auth (backend TestClient, temporary databases). Error ones are envelopes. */
  auth: {
    me: authMe as unknown as AuthResponse,
    meUnauthorized: authMeUnauthorized as unknown as AuthResponse,
    register: authRegister as unknown as AuthResponse,
    registerEmailTaken: authRegisterEmailTaken as unknown as AuthResponse,
    loginInvalid: authLoginInvalid as unknown as AuthResponse,
    logout: authLogout as unknown as AuthResponse,
    /** 401 of a protected route (GET /api/business/profile without session). */
    protectedUnauthorized: authProtectedUnauthorized as unknown as AuthResponse,
  },
  strategy: {
    analyze: analyze as unknown as AnalyzeResponse,
    analyzeInsights: analyzeInsights as unknown as AnalyzeResponse,
    analyzeInsightsDisabled: analyzeInsightsDisabled as unknown as AnalyzeResponse,
    analyzeNoProducts: analyzeNoProducts as unknown as AnalyzeResponse,
    /** HTTP 409 error envelope. */
    analyzeProfileMissing: analyzeProfileMissing as unknown as AnalyzeResponse,
    campaignGenerated: campaignGenerated as unknown as CampaignResponse,
    campaignRejected: campaignRejected as unknown as CampaignResponse,
    campaignUnavailable: campaignUnavailable as unknown as CampaignResponse,
    /** HTTP 409 error envelope. */
    campaignOutdated: campaignOutdated as unknown as CampaignResponse,
  },
};

export const clone = <T,>(value: T): T => structuredClone(value);
