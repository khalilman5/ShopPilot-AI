import { Laptop, Moon, RefreshCw, Server, Sun, UserRound } from "lucide-react";

import { useCurrentUser } from "@/api/queries/auth";
import { useHealth } from "@/api/queries/health";
import { type ThemeChoice, useTheme } from "@/app/providers/theme";
import { PageHeader } from "@/components/feedback/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

const THEMES: { value: ThemeChoice; label: string; icon: typeof Sun }[] = [
  { value: "light", label: "Clair", icon: Sun },
  { value: "dark", label: "Sombre", icon: Moon },
  { value: "system", label: "Système", icon: Laptop },
];

function Appearance() {
  const { choice, setChoice } = useTheme();
  return (
    <Card>
      <CardHeader>
        <CardTitle>Apparence</CardTitle>
        <CardDescription>Le thème est enregistré dans ce navigateur uniquement.</CardDescription>
      </CardHeader>
      <CardContent>
        <div role="radiogroup" aria-label="Thème" className="grid grid-cols-3 gap-2 sm:max-w-md">
          {THEMES.map((theme) => {
            const active = choice === theme.value;
            return (
              <button
                key={theme.value}
                type="button"
                role="radio"
                aria-checked={active}
                onClick={() => setChoice(theme.value)}
                className={cn(
                  "flex flex-col items-center gap-2 rounded-[var(--radius-control)] border px-3 py-3 text-sm font-medium transition-colors",
                  active
                    ? "border-brand bg-accent text-accent-foreground"
                    : "border-border text-muted-foreground hover:bg-surface hover:text-foreground",
                )}
              >
                <theme.icon className="size-5" aria-hidden="true" />
                {theme.label}
              </button>
            );
          })}
        </div>
      </CardContent>
    </Card>
  );
}

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 py-2.5 text-sm">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="text-right font-medium">{value}</dd>
    </div>
  );
}

function ServiceStatus() {
  const health = useHealth();
  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between gap-3">
          <CardTitle className="flex items-center gap-2">
            <Server className="size-4 text-muted-foreground" aria-hidden="true" /> État du service
          </CardTitle>
          <Button variant="ghost" size="sm" onClick={() => void health.refetch()} disabled={health.isFetching}>
            <RefreshCw className={cn(health.isFetching && "animate-spin")} /> Vérifier
          </Button>
        </div>
        <CardDescription>Informations renvoyées par l'API locale (GET /health).</CardDescription>
      </CardHeader>
      <CardContent>
        {health.isPending && <p className="text-sm text-muted-foreground">Vérification en cours…</p>}
        {health.isError && (
          <div role="status" className="rounded-[var(--radius-control)] border border-border bg-surface p-4 text-sm">
            <p className="font-medium">L'API locale est injoignable.</p>
            <p className="mt-1 text-muted-foreground">
              Démarrez-la depuis le dossier backend avec la commande uvicorn indiquée dans le README.
            </p>
          </div>
        )}
        {health.isSuccess && (
          <dl className="divide-y divide-border">
            <Row label="Service" value={<Badge variant="available">Connecté</Badge>} />
            <Row label="Mode" value={health.data.mode === "demo" ? "Démonstration" : "Principal"} />
            <Row label="Base de données" value={health.data.database === "available" ? "Disponible" : "Absente"} />
            <Row label="Modèle de langage" value={health.data.llm === "configured" ? "Configuré" : "Non configuré"} />
            <Row label="Version de l'API" value={health.data.version} />
          </dl>
        )}
      </CardContent>
    </Card>
  );
}

function Account() {
  const { data: user } = useCurrentUser();
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <UserRound className="size-4 text-muted-foreground" aria-hidden="true" /> Compte
        </CardTitle>
        <CardDescription>
          Session conservée par un cookie sécurisé du navigateur. La modification du nom, de l'email ou du mot de
          passe n'est pas encore disponible.
        </CardDescription>
      </CardHeader>
      {user && (
        <CardContent>
          <dl className="divide-y divide-border">
            <Row label="Nom" value={user.name} />
            <Row label="Email" value={user.email} />
          </dl>
        </CardContent>
      )}
    </Card>
  );
}

export function SettingsPage() {
  return (
    <div className="space-y-8">
      <PageHeader title="Paramètres" description="Apparence de l'interface et état du service local." />
      <div className="grid gap-5 lg:grid-cols-2">
        <Appearance />
        <ServiceStatus />
        <Account />
      </div>
    </div>
  );
}
