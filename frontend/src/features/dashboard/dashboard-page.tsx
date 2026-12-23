import { ArrowRight, ClipboardList, Gauge, LayoutDashboard, Store, Target } from "lucide-react";
import { Link } from "react-router";

import { EmptyState } from "@/components/feedback/empty-state";
import { PageHeader } from "@/components/feedback/page-header";
import { PlannedSections } from "@/components/feedback/section-placeholder";
import { Button } from "@/components/ui/button";

const SECTIONS = [
  { title: "État de la boutique", description: "Profil complété ou non, informations manquantes à renseigner.", icon: Store },
  { title: "Dernière stratégie", description: "Produit recommandé et canaux retenus lors de la dernière analyse.", icon: Target },
  { title: "Prochaines actions", description: "Les étapes du plan en cours, dans l'ordre.", icon: ClipboardList },
] as const;

export function DashboardPage() {
  return (
    <div className="space-y-8">
      <PageHeader
        title="Dashboard"
        description="La vue d'ensemble de votre boutique et de votre stratégie, construite à partir de vos informations."
      />
      <EmptyState icon={LayoutDashboard} title="Le tableau de bord arrive bientôt">
        <p>
          Il résumera les informations de Ma boutique et les résultats du Strategy Lab. Aucun chiffre n'est affiché
          tant que ces données ne sont pas réellement chargées.
        </p>
        <Button asChild variant="secondary" size="sm" className="mt-5">
          <Link to="/app/business">
            Voir Ma boutique
            <ArrowRight />
          </Link>
        </Button>
      </EmptyState>
      <PlannedSections sections={SECTIONS} />
      <p className="flex items-center gap-2 text-xs text-muted-foreground">
        <Gauge className="size-4" aria-hidden="true" />
        Les ventes utilisées pour la démonstration proviennent d'une simulation Olist : ce ne sont pas vos ventes réelles.
      </p>
    </div>
  );
}
