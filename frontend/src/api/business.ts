/**
 * Business Management API (Part 1), as documented in backend/docs/BUSINESS_API.md.
 * Request and response types come from the generated OpenAPI schema; nothing is added here.
 */
import { get, put } from "./client";
import type {
  CatalogueInput,
  CatalogueResponse,
  ChannelsResponse,
  OptionsResponse,
  ProfileInput,
  ProfileResponse,
} from "./types";

export type SimulationWeek = CatalogueInput["simulation_week"];

export const fetchBusinessOptions = () => get<OptionsResponse>("/api/business/options");

export const fetchBusinessProfile = () => get<ProfileResponse>("/api/business/profile");

export const saveBusinessProfile = (profile: ProfileInput) =>
  put<ProfileResponse, ProfileInput>("/api/business/profile", profile);

export const fetchBusinessChannels = () => get<ChannelsResponse>("/api/business/channels");

export const fetchBusinessCatalogue = (week: SimulationWeek) =>
  get<CatalogueResponse>("/api/business/catalogue", { params: { simulation_week: week } });

export const saveBusinessCatalogue = (catalogue: CatalogueInput) =>
  put<CatalogueResponse, CatalogueInput>("/api/business/catalogue", catalogue);
