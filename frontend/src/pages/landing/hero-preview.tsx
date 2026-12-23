import { CheckCircle2, Lightbulb, Sparkles } from "lucide-react";

import { NAV_ITEMS } from "@/app/modules";
import { LogoMark } from "@/components/brand/logo";
import { cn } from "@/lib/utils";

/** Bars standing for content that does not exist yet: no number, no metric. */
function Skeleton({ className }: { className?: string }) {
  return <div className={cn("h-2 rounded-full bg-surface", className)} aria-hidden="true" />;
}

const STEPS = ["Diagnostic de la boutique", "Produit à mettre en avant", "Canaux adaptés", "Plan d'action sur 7 jours"];

/** Abstract preview of the application, drawn with the real interface components.
 *  It shows the structure of the product only: every value is a placeholder. */
export function HeroPreview() {
  return (
    <div
      role="img"
      aria-label="Aperçu schématique de l'interface ShopPilot AI, sans données"
      className="relative overflow-hidden rounded-[18px] border border-border bg-card shadow-[var(--shadow-raised)]"
    >
      <div className="flex items-center gap-1.5 border-b border-border px-4 py-3">
        <span className="size-2.5 rounded-full bg-border" />
        <span className="size-2.5 rounded-full bg-border" />
        <span className="size-2.5 rounded-full bg-border" />
        <span className="ml-3 text-xs font-medium text-muted-foreground">ShopPilot AI · Strategy Lab</span>
      </div>
      <div className="flex">
        <div className="hidden w-44 shrink-0 flex-col gap-1 border-r border-border p-3 sm:flex">
          <div className="mb-2 flex items-center gap-2 px-2">
            <LogoMark className="size-6" />
            <Skeleton className="w-16" />
          </div>
          {NAV_ITEMS.slice(0, 6).map((item) => (
            <div
              key={item.id}
              className={cn(
                "flex items-center gap-2 rounded-lg px-2 py-1.5 text-[11px] font-medium",
                item.id === "strategy" ? "bg-accent text-accent-foreground" : "text-muted-foreground",
              )}
            >
              <item.icon className="size-3.5" aria-hidden="true" />
              {item.label}
            </div>
          ))}
        </div>
        <div className="flex-1 space-y-3 p-4">
          <div className="flex items-center justify-between">
            <div className="space-y-1.5">
              <div className="text-sm font-semibold">Votre stratégie de la semaine</div>
              <Skeleton className="w-40" />
            </div>
            <span className="inline-flex items-center gap-1 rounded-full bg-accent px-2 py-0.5 text-[10px] font-semibold text-accent-foreground">
              <Sparkles className="size-3" aria-hidden="true" /> Expliquée
            </span>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-xl border border-border p-3">
              <div className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold">
                <Lightbulb className="size-3.5 text-brand" aria-hidden="true" /> Pourquoi cette recommandation
              </div>
              <div className="space-y-1.5">
                <Skeleton className="w-full" />
                <Skeleton className="w-5/6" />
                <Skeleton className="w-2/3" />
              </div>
            </div>
            <div className="rounded-xl border border-border p-3">
              <div className="mb-2 text-[11px] font-semibold">Étapes</div>
              <ul className="space-y-1.5">
                {STEPS.map((step) => (
                  <li key={step} className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                    <CheckCircle2 className="size-3.5 shrink-0 text-brand" aria-hidden="true" />
                    {step}
                  </li>
                ))}
              </ul>
            </div>
          </div>
          <div className="rounded-xl border border-border p-3">
            <div className="mb-2 text-[11px] font-semibold">Campagne guidée sur 7 jours</div>
            <div className="grid grid-cols-7 gap-1.5">
              {["J1", "J2", "J3", "J4", "J5", "J6", "J7"].map((day) => (
                <div key={day} className="space-y-1.5 rounded-lg bg-surface/70 p-1.5">
                  <div className="text-[10px] font-semibold text-muted-foreground">{day}</div>
                  <Skeleton className="w-full bg-border" />
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
