/**
 * Backend types, generated from backend/docs/openapi.json (npm run api:types).
 * Never edit schema.d.ts by hand: regenerate it when the backend contract changes.
 */
import type { components, paths } from "./schema";

export type { components, paths };
export type Schemas = components["schemas"];

export type ServiceError = Schemas["ServiceError"];
export type ErrorCode = ServiceError["code"];

// Part 1 — Business Management (/api/business/*)
export type OptionsResponse = Schemas["OptionsResponse"];
export type ProfileResponse = Schemas["ProfileResponse"];
export type ProfileInput = Schemas["ProfileInput"];
export type ChannelsResponse = Schemas["ChannelsResponse"];
export type ChannelOut = Schemas["ChannelOut"];
export type ProfileData = Schemas["ProfileData"];
export type CatalogueResponse = Schemas["CatalogueResponse"];
export type CatalogueInput = Schemas["CatalogueInput"];
export type CatalogueRowInput = Schemas["CatalogueRowInput"];
export type CatalogueProduct = Schemas["CatalogueProduct"];

// Part 3 — Strategy Lab (/api/strategy/*)
export type AnalyzeOptions = Schemas["AnalyzeOptions"];
export type AnalyzeResponse = Schemas["AnalyzeResponse"];
export type CampaignOptions = Schemas["CampaignOptions"];
export type CampaignResponse = Schemas["CampaignResponse"];
export type StrategyReport = Schemas["StrategyReport"];
export type Diagnosis = Schemas["Diagnosis"];
export type ProductAssessment = Schemas["ProductAssessment"];
export type Observation = Schemas["Observation"];
export type Contribution = Schemas["Contribution"];
export type MeasurementPlan = Schemas["MeasurementPlan"];
export type ChannelPlan = Schemas["ChannelPlan"];
export type ChannelRole = Schemas["ChannelRole"];
export type CampaignBrief = Schemas["CampaignBrief"];
export type Indicator = Schemas["Indicator"];
export type MissingItem = Schemas["MissingItem"];
export type DataNotice = Schemas["DataNotice"];
export type InsightsOutcome = Schemas["InsightsOutcome"];
export type StrategyInsights = Schemas["StrategyInsights"];
export type StrategyCampaign = Schemas["StrategyCampaign"];
export type CampaignScheduleItem = Schemas["strategy__campaign_service__ScheduleItem"];

// Accounts (/api/auth). The session is an HttpOnly cookie: the frontend never sees the token.
export type AuthResponse = Schemas["AuthResponse"];
export type AuthUser = Schemas["AuthUser"];
export type AuthErrorCode = Schemas["AuthError"]["code"];
export type RegisterInput = Schemas["RegisterInput"];
export type LoginInput = Schemas["LoginInput"];

// Dashboard (/api/dashboard/summary): read-only overview of the connected shop
export type DashboardResponse = Schemas["DashboardResponse"];
export type DashboardProduct = Schemas["DashboardProduct"];
