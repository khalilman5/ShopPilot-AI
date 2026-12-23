import { useSearchParams } from "react-router";

import { safeNext } from "@/app/auth-paths";

/** Keeps the address to return to when switching between login and registration. */
export function useNextParam(): string {
  const [params] = useSearchParams();
  const next = params.get("next");
  return next ? `?next=${encodeURIComponent(safeNext(next))}` : "";
}
