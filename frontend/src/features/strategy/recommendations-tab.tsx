import { ClipboardList, Coins, ListChecks, RefreshCcw, Sparkles, Target } from "lucide-react";

import type { AnalyzeResponse, InsightsOutcome } from "@/api/types";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { BASELINES } from "./labels";
import { Panel } from "./parts";

const INSIGHT_STATUS: Record<string, string> = {
  disabled: "Explications par IA non activées.",
  invalid_input: "Il n'y a rien à expliquer pour l'instant.",
};

const MAD = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 });

/** AI explanations: shown only when generated and checked by the backend. */
function InsightsPanel({ outcome, onEnable, enabling }: { outcome?: InsightsOutcome | null; onEnable?: () => void; enabling: boolean }) {
  const insights = outcome?.status === "generated" ? outcome.insights : null;
  if (insights) {
    return (
      <Panel title="Recommandations expliquées" description="Rédigées par l'IA à partir de l'analyse ShopPilot, puis vérifiées." icon={Sparkles}>
        <div className="space-y-4">
          <p className="text-sm leading-relaxed" dir="auto">{insights.executive_summary}</p>
          {insights.diagnosis_explanation && (
            <p className="text-sm leading-relaxed text-muted-foreground" dir="auto">{insights.diagnosis_explanation}</p>
          )}
          {insights.actions.length > 0 && (
            <ol className="space-y-3">
              {[...insights.actions]
                .sort((a, b) => a.priority - b.priority)
                .map((item) => (
                  <li key={`${item.priority}-${item.action}`} className="flex gap-3 rounded-[var(--radius-control)] border border-border p-3.5">
                    <span className="inline-flex size-7 shrink-0 items-center justify-center rounded-full bg-accent text-sm font-semibold text-accent-foreground">
                      {item.priority}
                    </span>
                    <div className="text-sm">
                      <p className="font-medium" dir="auto">{item.action}</p>
                      <p className="mt-0.5 text-muted-foreground" dir="auto">{item.reason}</p>
                    </div>
                  </li>
                ))}
            </ol>
          )}
          <p className="text-xs text-muted-foreground">Le score, le classement et les canaux restent calculés par ShopPilot, pas par l'IA.</p>
        </div>
      </Panel>
    );
  }
  const message = outcome ? (INSIGHT_STATUS[outcome.status] ?? outcome.message ?? "Les explications n'ont pas pu être générées.") : null;
  return (
    <Alert tone={outcome && outcome.status !== "disabled" && outcome.status !== "invalid_input" ? "warning" : "info"} title="Explications par IA">
      <p>{message ?? "Vous pouvez demander une explication rédigée de cette analyse. Elle s'appuie uniquement sur les résultats ci-dessus."}</p>
      {onEnable && (
        <button
          type="button"
          onClick={onEnable}
          disabled={enabling}
          className="mt-2 font-semibold text-brand-strong underline underline-offset-4 disabled:opacity-60"
        >
          {enabling ? "Génération en cours…" : outcome && outcome.status !== "disabled" ? "Réessayer les explications" : "Générer les explications"}
        </button>
      )}
    </Alert>
  );
}

export function RecommendationsTab({
  response,
  onEnableInsights,
  enablingInsights,
}: {
  response: AnalyzeResponse;
  onEnableInsights?: () => void;
  enablingInsights: boolean;
}) {
  const report = response.report!;
  const plan = report.plan;
  const canExplain = report.diagnosis.products.length > 0;

  return (
    <div className="space-y-5">
      {canExplain && <InsightsPanel outcome={response.insights} onEnable={onEnableInsights} enabling={enablingInsights} />}

      {!plan ? (
        <Alert tone="info" title="Pas encore de plan de mesure">
          ShopPilot propose des indicateurs à suivre lorsqu'un produit peut être présenté.
        </Alert>
      ) : (
        <>
          <Panel title="Indicateurs à suivre" description="Comment savoir si la campagne fonctionne. Aucune cible n'est fixée sans référence mesurée." icon={Target}>
            <ul className="space-y-3">
              {plan.kpis.map((kpi) => (
                <li key={kpi.id} className="rounded-[var(--radius-control)] border border-border p-4 text-sm">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <p className="font-medium" dir="auto">{kpi.name}</p>
                    <div className="flex flex-wrap gap-1.5">
                      <Badge variant="outline">{kpi.frequency}</Badge>
                      <Badge variant={kpi.baseline.status === "available" ? "available" : "soon"}>
                        {BASELINES[kpi.baseline.status] ?? kpi.baseline.status}
                      </Badge>
                    </div>
                  </div>
                  <p className="mt-1.5 text-muted-foreground" dir="auto">{kpi.how_to_measure}</p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    Source : {kpi.measurement_source}
                    {kpi.tracked_in_shoppilot ? " · suivi dans ShopPilot" : " · suivi manuel, hors ShopPilot"}
                  </p>
                  {kpi.baseline.note && <p className="mt-1 text-xs text-muted-foreground" dir="auto">{kpi.baseline.note}</p>}
                </li>
              ))}
            </ul>
          </Panel>

          <div className="grid gap-5 lg:grid-cols-2">
            <Panel title="Quand revoir la stratégie" icon={RefreshCcw}>
              <ul className="space-y-3 text-sm">
                {plan.review_conditions.map((item) => (
                  <li key={item.id}>
                    <p className="font-medium" dir="auto">{item.trigger}</p>
                    <p className="text-muted-foreground" dir="auto">→ {item.action}</p>
                  </li>
                ))}
              </ul>
            </Panel>
            <Panel title="Budget" description={plan.budget.note} icon={Coins}>
              <dl className="grid grid-cols-2 gap-3 text-sm">
                <div className="rounded-[var(--radius-control)] border border-border p-3.5">
                  <dt className="text-xs text-muted-foreground">Budget déclaré</dt>
                  <dd className="mt-1 text-lg font-semibold tabular-nums">
                    {plan.budget.declared_mad === null ? "Non renseigné" : `${MAD.format(plan.budget.declared_mad)} MAD`}
                  </dd>
                </div>
                <div className="rounded-[var(--radius-control)] border border-border p-3.5">
                  <dt className="text-xs text-muted-foreground">Utilisé par la campagne</dt>
                  <dd className="mt-1 text-lg font-semibold tabular-nums">{MAD.format(plan.budget.campaign_mad)} MAD</dd>
                </div>
              </dl>
            </Panel>
          </div>

          {plan.data_to_collect.length > 0 && (
            <Panel title="Données à collecter" description="Elles rendront les prochaines analyses plus fiables." icon={ClipboardList}>
              <ul className="space-y-2 text-sm">
                {plan.data_to_collect.map((item) => (
                  <li key={item} className="flex gap-2">
                    <ListChecks className="mt-0.5 size-4 shrink-0 text-brand" aria-hidden="true" />
                    <span dir="auto">{item}</span>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </>
      )}
    </div>
  );
}
