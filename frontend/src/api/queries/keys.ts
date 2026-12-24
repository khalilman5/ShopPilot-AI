/** TanStack Query keys, one per backend resource (see backend/docs). */
export const queryKeys = {
  health: ["health"] as const,
  dashboard: ["dashboard"] as const,
  auth: { me: ["auth", "me"] as const },
  business: {
    options: ["business", "options"] as const,
    profile: ["business", "profile"] as const,
    channels: ["business", "channels"] as const,
    catalogue: (week: string) => ["business", "catalogue", week] as const,
  },
  /** Strategy Lab: invalidated when the profile or the catalogue changes (Ma boutique). */
  strategy: {
    all: ["strategy"] as const,
    analysis: (params: { simulation_week: string; language: string | null; include_insights: boolean }) =>
      ["strategy", "analysis", params.simulation_week, params.language ?? "profile", params.include_insights] as const,
  },
} as const;
