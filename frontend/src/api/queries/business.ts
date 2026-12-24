import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  fetchBusinessCatalogue,
  fetchBusinessChannels,
  fetchBusinessOptions,
  fetchBusinessProfile,
  saveBusinessCatalogue,
  saveBusinessProfile,
  type SimulationWeek,
} from "../business";
import type { ApiError } from "../errors";
import type { CatalogueInput, CatalogueResponse, ProfileInput, ProfileResponse } from "../types";
import { queryKeys } from "./keys";

export function useBusinessOptions() {
  return useQuery({ queryKey: queryKeys.business.options, queryFn: fetchBusinessOptions, staleTime: Infinity });
}

export function useBusinessProfile() {
  return useQuery({ queryKey: queryKeys.business.profile, queryFn: fetchBusinessProfile });
}

/** Channels recommended for the saved profile (409 profile_missing while none is saved). */
export function useBusinessChannels({ enabled }: { enabled: boolean }) {
  return useQuery({
    queryKey: queryKeys.business.channels,
    queryFn: fetchBusinessChannels,
    enabled,
    retry: false,
  });
}

export function useSaveBusinessProfile() {
  const client = useQueryClient();
  return useMutation<ProfileResponse, ApiError, ProfileInput>({
    mutationFn: saveBusinessProfile,
    onSuccess: async (saved) => {
      client.setQueryData(queryKeys.business.profile, saved);
      // Recommended channels depend on the profile; analyses will too (Strategy Lab).
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.business.profile }),
        client.invalidateQueries({ queryKey: queryKeys.business.channels }),
        client.invalidateQueries({ queryKey: queryKeys.strategy.all }),
        client.invalidateQueries({ queryKey: queryKeys.dashboard }),
      ]);
    },
  });
}

export function useBusinessCatalogue(week: SimulationWeek) {
  return useQuery({
    queryKey: queryKeys.business.catalogue(week),
    queryFn: () => fetchBusinessCatalogue(week),
    // The catalogue runs the Olist simulation: no automatic retry on a 503.
    retry: false,
  });
}

export function useSaveBusinessCatalogue() {
  const client = useQueryClient();
  return useMutation<CatalogueResponse, ApiError, CatalogueInput>({
    mutationFn: saveBusinessCatalogue,
    onSuccess: async (saved, sent) => {
      client.setQueryData(queryKeys.business.catalogue(sent.simulation_week), saved);
      await Promise.all([
        client.invalidateQueries({ queryKey: ["business", "catalogue"] }),
        client.invalidateQueries({ queryKey: queryKeys.strategy.all }),
        client.invalidateQueries({ queryKey: queryKeys.dashboard }),
      ]);
    },
  });
}
