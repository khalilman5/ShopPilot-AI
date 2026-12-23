import { RefreshCw } from "lucide-react";

import { useBusinessOptions, useBusinessProfile } from "@/api/queries/business";
import type { ProfileResponse } from "@/api/types";
import { PageHeader } from "@/components/feedback/page-header";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { SkeletonBlock, Spinner } from "@/components/ui/spinner";
import { CatalogueSection } from "./catalogue-section";
import { ProfileForm } from "./profile-form";
import { formatUpdatedAt } from "./profile-model";

const SECTIONS = [
  { href: "#informations", label: "Informations générales" },
  { href: "#activite", label: "Activité et clientèle" },
  { href: "#objectifs", label: "Objectifs et canaux" },
  { href: "#catalogue", label: "Catalogue" },
] as const;

function ProfileStatus({ profile }: { profile: ProfileResponse }) {
  if (profile.state === "saved") {
    const updated = formatUpdatedAt(profile.updated_at);
    return (
      <Alert tone="success" title="Profil enregistré">
        {updated && <p>Dernière mise à jour : {updated}.</p>}
        {profile.missing_information.length > 0 && (
          <p>Informations facultatives non renseignées : {profile.missing_information.join(", ")}.</p>
        )}
      </Alert>
    );
  }
  if (profile.state === "unreadable") {
    return (
      <Alert tone="warning" title="Profil enregistré illisible">
        {profile.message} Le formulaire est vide : enregistrez-le pour remplacer le profil illisible.
      </Alert>
    );
  }
  return (
    <Alert tone="info" title="Aucun profil enregistré">
      Renseignez les informations ci-dessous puis enregistrez-les. Aucune valeur n'est remplie à votre place.
    </Alert>
  );
}

export function BusinessPage() {
  const options = useBusinessOptions();
  const profile = useBusinessProfile();
  const loading = options.isPending || profile.isPending;
  const error = options.error ?? profile.error;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Ma boutique"
        description="Les informations de votre boutique et de votre catalogue, sur lesquelles s'appuient les recommandations."
      />

      {loading && (
        <div className="space-y-4" aria-label="Chargement">
          <Spinner label="Chargement des informations de la boutique…" />
          <SkeletonBlock className="h-16" />
          <SkeletonBlock className="h-72" />
        </div>
      )}

      {!loading && error && (
        <Alert tone="error" title="Les informations de la boutique n'ont pas pu être chargées.">
          <p>{error.message}</p>
          <Button
            variant="secondary"
            size="sm"
            className="mt-3"
            onClick={() => {
              void options.refetch();
              void profile.refetch();
            }}
          >
            <RefreshCw /> Réessayer
          </Button>
        </Alert>
      )}

      {options.isSuccess && profile.isSuccess && (
        <>
          <ProfileStatus profile={profile.data} />
          <nav aria-label="Sections de la page" className="flex flex-wrap gap-2">
            {SECTIONS.map((section, index) => (
              <a
                key={section.href}
                href={section.href}
                className="inline-flex items-center gap-2 rounded-full border border-border bg-card px-3 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:border-brand/40 hover:text-foreground"
              >
                <span className="text-brand-strong">{index + 1}</span>
                {section.label}
              </a>
            ))}
          </nav>
          <ProfileForm options={options.data} profile={profile.data} />
          <CatalogueSection options={options.data} />
        </>
      )}
    </div>
  );
}
