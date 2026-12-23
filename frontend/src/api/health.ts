import { z } from "zod";

import { get } from "./client";
import { ApiError } from "./errors";

/**
 * GET /health. Its response is not typed in openapi.json (a plain dict), so it is parsed
 * here against the fields that backend/api/main.py returns.
 */
export const healthSchema = z.object({
  status: z.literal("ok"),
  service: z.string(),
  version: z.string(),
  database: z.enum(["available", "missing"]),
  mode: z.enum(["main", "demo"]),
  llm: z.enum(["configured", "not_configured"]),
  authentication: z.string(),
});

export type Health = z.infer<typeof healthSchema>;

export async function fetchHealth(): Promise<Health> {
  const parsed = healthSchema.safeParse(await get<unknown>("/health", { timeout: 5_000 }));
  if (!parsed.success) throw new ApiError("unexpected_response", "Réponse inattendue du service.");
  return parsed.data;
}
