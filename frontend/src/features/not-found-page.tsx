import { Compass } from "lucide-react";
import { Link } from "react-router";

import { EmptyState } from "@/components/feedback/empty-state";
import { Button } from "@/components/ui/button";

export function NotFoundPage() {
  return (
    <div className="mx-auto max-w-lg py-16">
      <EmptyState icon={Compass} title="Page introuvable">
        <p>Cette adresse ne correspond à aucune page de ShopPilot AI.</p>
        <Button asChild size="sm" className="mt-5">
          <Link to="/app">Retour au Dashboard</Link>
        </Button>
      </EmptyState>
    </div>
  );
}
