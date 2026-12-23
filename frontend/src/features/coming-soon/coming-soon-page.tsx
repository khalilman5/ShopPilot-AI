import { Clock } from "lucide-react";

import { NAV_ITEMS } from "@/app/modules";
import { PageHeader } from "@/components/feedback/page-header";
import { Card } from "@/components/ui/card";

const DETAILS: Record<string, { description: string; waiting: string }> = {
  copilot: {
    description: "Une conversation pour comprendre vos besoins marketing et préparer votre brief.",
    waiting: "Ce module est développé par un autre membre de l'équipe. Il sera intégré ici dès que son interface d'échange (API) sera définie.",
  },
  creative: {
    description: "La préparation des contenus créatifs de vos campagnes.",
    waiting: "Ce module n'est pas encore relié à ShopPilot AI. Il recevra la stratégie sous forme de brief de campagne.",
  },
  "ml-xai": {
    description: "Les prévisions et l'explication des résultats des modèles.",
    waiting: "Ce module existe séparément et n'est pas encore relié à cette application.",
  },
  learning: {
    description: "La mesure des résultats et l'amélioration des stratégies au fil du temps.",
    waiting: "Ce module n'est pas encore développé.",
  },
};

/** Honest placeholder for a module that is not available: no button, no fake interaction. */
export function ComingSoonPage({ moduleId }: { moduleId: keyof typeof DETAILS & string }) {
  const item = NAV_ITEMS.find((entry) => entry.id === moduleId);
  const details = DETAILS[moduleId];
  if (!item || !details) return null;
  return (
    <div className="space-y-8">
      <PageHeader title={item.label} description={details.description} status="soon" />
      <Card className="relative overflow-hidden p-8 sm:p-10">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -right-16 -top-16 size-56 rounded-full bg-accent opacity-70 blur-2xl"
        />
        <div className="relative flex flex-col items-start gap-5 sm:flex-row">
          <span className="inline-flex size-14 shrink-0 items-center justify-center rounded-2xl bg-accent text-accent-foreground">
            <item.icon className="size-7" aria-hidden="true" />
          </span>
          <div>
            <p className="inline-flex items-center gap-1.5 text-sm font-semibold text-brand-strong">
              <Clock className="size-4" aria-hidden="true" /> À venir
            </p>
            <h2 className="mt-2 text-xl font-semibold tracking-tight">{item.label} n'est pas encore disponible</h2>
            <p className="mt-2 max-w-xl text-sm leading-relaxed text-muted-foreground">{details.waiting}</p>
          </div>
        </div>
      </Card>
    </div>
  );
}
