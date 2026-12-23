import { cn } from "@/lib/utils";

/** ShopPilot AI mark: an original "S" path with a guiding point. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true" className={cn("size-8 shrink-0", className)}>
      <rect width="32" height="32" rx="9" fill="var(--brand-forest)" />
      <path
        d="M9 20.5c2.2 1.7 4.6 2.5 7 2.5 3.4 0 5.5-1.7 5.5-4.1 0-5.3-11.6-3-11.6-8.3C9.9 8.3 12 7 15.3 7c2.1 0 4.1.6 5.9 1.8"
        fill="none"
        stroke="var(--brand-mint)"
        strokeWidth="2.6"
        strokeLinecap="round"
      />
      <circle cx="23" cy="9" r="2.2" fill="var(--brand-emerald)" />
    </svg>
  );
}

export function Logo({ className, compact = false }: { className?: string; compact?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark />
      {!compact && (
        <span className="text-[1.05rem] font-semibold tracking-tight text-foreground">
          ShopPilot <span className="text-brand-strong">AI</span>
        </span>
      )}
    </span>
  );
}
