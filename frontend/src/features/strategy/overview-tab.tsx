import * as React from "react";
import { AlertTriangle, BarChart3, CheckCircle2, Database, Gauge, Lightbulb, ShieldAlert, TrendingDown, TrendingUp } from "lucide-react";

import type { AnalyzeResponse, Indicator, ProductAssessment, StrategyReport } from "@/api/types";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { SkeletonBlock } from "@/components/ui/spinner";
import { cn } from "@/lib/utils";
import { CONFIDENCE, CRITERIA, DATA_STATUS, formatPercent, formatScore, MISSING_REASONS, productName, PROMOTION, READINESS } from "./labels";
import { Panel, Stat, StatementList } from "./parts";

// Recharts (~300 kB) is loaded only when a ranking is shown, not with the route:
// the page opens without waiting for it.
const RankingChart = React.lazy(() => import("./ranking-chart").then((module) => ({ default: module.RankingChart })));

const INDICATORS: Record<string, string> = {
  known_criteria_score: "Score sur les critères mesurés",
  data_coverage: "Couverture des données",
  demand_score: "Potentiel de demande",
  trend_score: "Tendance récente",
  engagement_rate: "Taux d'engagement Instagram",
  units_previous_7d: "Unités, 7 jours précédents",
  projected_units_next_7d: "Projection, 7 jours suivants",
};
const SOURCES: Record<string, string> = {
  olist_simulation: "simulation Olist",
  strategy_agent: "calcul ShopPilot",
  merchant_input: "saisie de la boutique",
};

function indicatorValue(indicator: Indicator): string {
  if (indicator.value === null || indicator.value === undefined) return "Non disponible";
  const value = Number(indicator.value);
  switch (indicator.unit) {
    case "score_0_100":
      return `${formatScore(value)} / 100`;
    case "share_0_1":
      return formatPercent(value);
    case "percent":
      return `${formatScore(value)} %`;
    case "units":
      return `${formatScore(value)} unités`;
    default:
      return formatScore(value);
  }
}

function SelectedProduct({ report, product }: { report: StrategyReport; product: ProductAssessment }) {
  const confidence = CONFIDENCE[product.confidence];
  const indicators = Object.entries(report.brief?.product.indicators ?? {}).filter(([key]) => key in INDICATORS);
  return (
    <Panel
      title={product.selected ? `Produit recommandé : ${productName(product)}` : `Produit présenté : ${productName(product)}`}
      description={product.explanation}
      icon={Gauge}
      aside={
        <Badge variant={product.eligible_for_promotion ? "available" : "soon"}>
          {product.eligible_for_promotion ? "Éligible à la promotion" : "Non éligible"}
        </Badge>
      }
    >
      <div className="grid gap-5 lg:grid-cols-[minmax(0,14rem)_1fr]">
        <div className="flex flex-col items-start justify-center rounded-[var(--radius-control)] bg-accent p-5 text-accent-foreground">
          <span className="text-xs font-semibold uppercase tracking-wide opacity-80">Indice stratégique</span>
          <span className="mt-1 text-4xl font-semibold tabular-nums tracking-tight">{formatScore(product.strategic_score)}</span>
          <span className="text-sm opacity-80">sur 100</span>
          <span className="mt-3 text-xs leading-relaxed opacity-80">Indice relatif aux produits comparés, pas une probabilité de vente.</span>
        </div>
        <div className="space-y-4">
          <p className={cn("text-sm", product.confidence === "high" ? "text-foreground" : "font-medium")}>
            Fiabilité du score : <strong>{confidence.label}</strong> — {confidence.help} ({formatPercent(product.data_coverage)} du poids
            mesuré).
          </p>
          <p className="text-sm text-muted-foreground">{DATA_STATUS[product.data_status]}</p>
          {indicators.length > 0 && (
            <dl className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              {indicators.map(([key, indicator]) => (
                <Stat
                  key={key}
                  label={INDICATORS[key] ?? key}
                  value={indicatorValue(indicator)}
                  note={indicator.note ?? `Source : ${SOURCES[indicator.source] ?? indicator.source}`}
                />
              ))}
            </dl>
          )}
        </div>
      </div>
    </Panel>
  );
}

function Breakdown({ product }: { product: ProductAssessment }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[34rem] text-sm">
        <caption className="sr-only">Détail du score de {productName(product)}</caption>
        <thead>
          <tr className="text-left text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            <th scope="col" className="py-2 pr-3">Critère</th>
            <th scope="col" className="px-3 py-2">Valeur retenue</th>
            <th scope="col" className="px-3 py-2">Poids</th>
            <th scope="col" className="py-2 pl-3 text-right">Points</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {product.contributions.map((item) => (
            <tr key={`${item.criterion}-${item.objective}`}>
              <td className="py-2.5 pr-3">{CRITERIA[item.criterion]}</td>
              <td className="px-3 py-2.5 tabular-nums">
                {formatScore(item.value_used)}
                {item.status !== "known" && (
                  <span className="ml-2 text-xs text-muted-foreground">
                    (valeur neutre, {MISSING_REASONS[item.missing_reason ?? ""] ?? "non mesuré"})
                  </span>
                )}
              </td>
              <td className="px-3 py-2.5 tabular-nums">{formatPercent(item.weight)}</td>
              <td className="py-2.5 pl-3 text-right font-medium tabular-nums">{formatScore(item.contribution)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr className="border-t border-border font-semibold">
            <td className="py-2.5 pr-3" colSpan={3}>Indice stratégique</td>
            <td className="py-2.5 pl-3 text-right tabular-nums">{formatScore(product.strategic_score)}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  );
}

function Ranking({ products }: { products: readonly ProductAssessment[] }) {
  const sorted = [...products].sort((a, b) => a.rank - b.rank);
  return (
    <Panel title="Classement des produits" description="Indice de chaque produit, calculé par ShopPilot." icon={BarChart3}>
      {sorted.length > 1 && (
        <React.Suspense fallback={<SkeletonBlock className="h-40" />}>
          <RankingChart products={sorted} />
        </React.Suspense>
      )}
      <ol className="mt-4 divide-y divide-border">
        {sorted.map((product) => (
          <li key={product.product_id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0">
              <p className="font-medium">
                <span className="mr-2 tabular-nums text-muted-foreground">{product.rank}.</span>
                {productName(product)}
                {product.selected && <Badge variant="available" className="ml-2">Retenu</Badge>}
              </p>
              <p className="mt-0.5 text-sm text-muted-foreground" dir="auto">{product.explanation}</p>
            </div>
            <div className="flex shrink-0 flex-wrap items-center gap-2 text-sm">
              <span className="font-semibold tabular-nums">{formatScore(product.strategic_score)} / 100</span>
              <Badge variant={product.eligible_for_promotion ? "outline" : "soon"}>
                {product.eligible_for_promotion ? "Éligible" : "Non éligible"}
              </Badge>
              <Badge variant="outline">Fiabilité {CONFIDENCE[product.confidence].label}</Badge>
            </div>
          </li>
        ))}
      </ol>
    </Panel>
  );
}

export function OverviewTab({ response }: { response: AnalyzeResponse }) {
  const report = response.report!;
  const diagnosis = report.diagnosis;
  const readiness = READINESS[diagnosis.readiness.level];
  const shown = report.presented_product_id ?? report.selected_product_id;
  const product = diagnosis.products.find((item) => item.product_id === shown);
  const strengths = diagnosis.products.flatMap((item) => item.strengths);
  const weaknesses = diagnosis.products.flatMap((item) => item.weaknesses);
  const quality = diagnosis.data_quality;

  return (
    <div className="space-y-5">
      <Alert
        tone={diagnosis.readiness.level === "sufficient" ? "success" : diagnosis.readiness.level === "limited" ? "warning" : "error"}
        title={`${PROMOTION[report.promotion_status]} · ${readiness.title}`}
      >
        <p>{readiness.text}</p>
        {diagnosis.readiness.blocking.length > 0 && <p>Bloquant : {diagnosis.readiness.blocking.join(" ; ")}.</p>}
        {diagnosis.readiness.limiting.length > 0 && <p>Limites : {diagnosis.readiness.limiting.join(" ; ")}.</p>}
      </Alert>

      {product && <SelectedProduct report={report} product={product} />}

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title="Diagnostic" description="La situation de la boutique, telle que ShopPilot la comprend." icon={Lightbulb}>
          <StatementList items={diagnosis.situation} empty="Aucun élément de situation." />
        </Panel>
        <Panel title="Points forts et points faibles" description="Comparaison des produits entre eux." icon={TrendingUp}>
          <div className="space-y-4">
            <StatementList items={strengths} empty="Aucun point fort relevé." tone="positive" />
            {weaknesses.length > 0 && (
              <div className="border-t border-border pt-4">
                <p className="mb-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  <TrendingDown className="size-3.5" aria-hidden="true" /> Points faibles
                </p>
                <StatementList items={weaknesses} empty="" tone="negative" />
              </div>
            )}
          </div>
        </Panel>
        <Panel title="Opportunités" icon={CheckCircle2}>
          <StatementList items={diagnosis.opportunities} empty="Aucune opportunité relevée." tone="positive" />
        </Panel>
        <Panel title="Risques et limites" icon={ShieldAlert}>
          <StatementList items={diagnosis.risks} empty="Aucun risque relevé." tone="negative" />
        </Panel>
      </div>

      {diagnosis.products.length > 0 && <Ranking products={diagnosis.products} />}

      {product && product.contributions.length > 0 && (
        <Panel title={`Détail du score : ${productName(product)}`} description="Chaque critère pondéré et sa part dans l'indice." icon={Gauge}>
          <Breakdown product={product} />
        </Panel>
      )}

      <Panel title="Qualité des données" description="Ce sur quoi l'analyse a pu s'appuyer." icon={Database}>
        <dl className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <Stat label="Produits analysés" value={quality.products_analysed} />
          <Stat label="Éligibles à la promotion" value={quality.eligible_products} />
          <Stat label="Stock renseigné" value={`${quality.stock_known} / ${quality.products_analysed}`} />
          <Stat label="Prix confirmé (MAD)" value={`${quality.price_confirmed} / ${quality.products_analysed}`} />
          <Stat label="Engagement connu" value={`${quality.engagement_known} / ${quality.products_analysed}`} />
        </dl>
        {quality.notes.length > 0 && (
          <div className="mt-4">
            <StatementList items={quality.notes} empty="" />
          </div>
        )}
        {report.context.missing.length > 0 && (
          <details className="mt-4 rounded-[var(--radius-control)] border border-border p-3.5">
            <summary className="cursor-pointer text-sm font-medium">
              <AlertTriangle className="mr-1.5 inline size-4 text-[var(--warning-icon)]" aria-hidden="true" />
              {report.context.missing.length} information(s) manquante(s) et leur effet
            </summary>
            <ul className="mt-3 space-y-2 text-sm">
              {report.context.missing.map((item) => (
                <li key={item.id}>
                  <span className="font-medium">{item.statement}</span>{" "}
                  <span className="text-muted-foreground">
                    {item.impact} ({MISSING_REASONS[item.reason] ?? item.reason})
                  </span>
                </li>
              ))}
            </ul>
          </details>
        )}
      </Panel>
    </div>
  );
}
