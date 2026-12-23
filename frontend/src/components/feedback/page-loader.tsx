import { LogoMark } from "@/components/brand/logo";

/** Shown while a page's code is loading (first visit only). */
export function PageLoader() {
  return (
    <div role="status" aria-live="polite" className="flex min-h-[50dvh] flex-col items-center justify-center gap-3">
      <LogoMark className="size-10 animate-pulse" />
      <span className="text-sm text-muted-foreground">Chargement…</span>
    </div>
  );
}
