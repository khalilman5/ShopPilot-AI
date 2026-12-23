import { useQueryClient } from "@tanstack/react-query";
import { CalendarDays, LayoutDashboard, Lightbulb, Loader2, Play, Radio, Store, Target } from "lucide-react";
import * as React from "react";
import { Link } from "react-router";

import type { SimulationWeek } from "@/api/business";
import { useBusinessOptions } from "@/api/queries/business";
import { queryKeys } from "@/api/queries/keys";
import { type AnalysisParams, useGenerateCampaign, useStrategyAnalysis } from "@/api/queries/strategy";
import type { AnalyzeResponse } from "@/api/types";
import { EmptyState } from "@/components/feedback/empty-state";
import { PageHeader } from "@/components/feedback/page-header";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Select } from "@/components/ui/input";
import { SkeletonBlock } from "@/components/ui/spinner";
import { TabPanel, Tabs } from "@/components/ui/tabs";
import { CampaignTab } from "./campaign-tab";
import { ChannelsTab } from "./channels-tab";
import { LANGUAGES } from "./labels";
import { OverviewTab } from "./overview-tab";
import { RecommendationsTab } from "./recommendations-tab";

const TABS = [
  { id: "overview", label: "Vue d'ensemble", icon: LayoutDashboard },
  { id: "channels", label: "Canaux", icon: Radio },
  { id: "recommendations", label: "Recommandations", icon: Lightbulb },
  { id: "campaign", label: "Campagne et plan 7 jours", icon: CalendarDays },
] as const;
type TabId = (typeof TABS)[number]["id"];

type LanguageChoice = (typeof LANGUAGES)[number]["value"];

function Controls({
  weeks,
  week,
  onWeek,
  language,
  onLanguage,
  onRun,
  running,
  hasResult,
}: {
  weeks: readonly SimulationWeek[];
  week: SimulationWeek;
  onWeek: (week: SimulationWeek) => void;
  language: LanguageChoice;
  onLanguage: (language: LanguageChoice) => void;
  onRun: () => void;
  running: boolean;
  hasResult: boolean;
}) {
  return (
    <Card className="flex flex-col gap-4 p-5 sm:flex-row sm:items-end sm:justify-between">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Semaine simulée" id="strategy-week" hint="Simulation Olist : pas vos ventes réelles.">
          <Select value={week} onChange={(event) => onWeek(event.target.value as SimulationWeek)} disabled={running}>
            {weeks.map((value) => (
              <option key={value} value={value}>
                Semaine du {new Date(`${value}T00:00:00`).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" })}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Langue des textes" id="strategy-language">
          <Select value={language} onChange={(event) => onLanguage(event.target.value as LanguageChoice)} disabled={running}>
            {LANGUAGES.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <Button onClick={onRun} disabled={running} className="shrink-0">
        {running ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <Play className="size-4" aria-hidden="true" />}
        {running ? "Analyse en cours…" : hasResult ? "Relancer l'analyse" : "Lancer l'analyse"}
      </Button>
    </Card>
  );
}

function AnalysisSkeleton() {
  return (
    <div className="space-y-5" role="status" aria-label="Analyse en cours">
      <SkeletonBlock className="h-20" />
      <SkeletonBlock className="h-56" />
      <div className="grid gap-5 lg:grid-cols-2">
        <SkeletonBlock className="h-44" />
        <SkeletonBlock className="h-44" />
      </div>
    </div>
  );
}

function canGenerate(response: AnalyzeResponse): { ok: boolean; reason?: string } {
  const report = response.report;
  if (!report) return { ok: false };
  if (report.promotion_status === "no_products")
    return { ok: false, reason: "Ajoutez au moins un produit à votre catalogue dans Ma boutique pour générer une campagne." };
  return { ok: true };
}

export function StrategyPage() {
  const queryClient = useQueryClient();
  const options = useBusinessOptions();
  const weeks = (options.data?.simulation_weeks ?? ["2018-06-16", "2018-06-23"]) as SimulationWeek[];
  const [week, setWeek] = React.useState<SimulationWeek>("2018-06-16");
  const [language, setLanguage] = React.useState<LanguageChoice>("profile");
  const [includeInsights, setIncludeInsights] = React.useState(false);
  const [requested, setRequested] = React.useState(false);
  const [tab, setTab] = React.useState<TabId>("overview");
  const [useInsights, setUseInsights] = React.useState(false);

  const params: AnalysisParams = {
    simulation_week: week,
    language: language === "profile" ? null : language,
    include_insights: includeInsights,
  };
  // An analysis already in the cache (coming back to the page) is shown again without a new call.
  const [started] = React.useState(() => queryClient.getQueriesData({ queryKey: [...queryKeys.strategy.all, "analysis"] }).some(([, data]) => data));
  const active = requested || started;
  const analysis = useStrategyAnalysis(params, { enabled: active });
  const campaign = useGenerateCampaign();

  const response = analysis.data;
  const report = response?.report ?? null;
  const running = analysis.isFetching;
  // A campaign belongs to one analysis: hide it when the analysis it was made from has changed.
  const campaignResult = campaign.data && report && campaign.data.report_id === report.report_id ? campaign.data : undefined;

  const changeParams = (update: () => void) => {
    update();
    campaign.reset();
  };
  const run = () => {
    campaign.reset();
    if (!active) setRequested(true);
    else void analysis.refetch();
  };
  const reanalyze = () => {
    campaign.reset();
    void queryClient.invalidateQueries({ queryKey: queryKeys.strategy.all });
  };
  const generate = () => {
    if (!report) return;
    campaign.mutate({
      simulation_week: week,
      language: params.language,
      expected_report_id: report.report_id,
      use_insights: useInsights,
      max_attempts: 1,
    });
  };

  const profileMissing = analysis.error?.code === "profile_missing";
  const generation = response ? canGenerate(response) : { ok: false };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Strategy Lab"
        description="ShopPilot analyse votre boutique, classe vos produits, choisit les canaux et prépare une campagne. Chaque recommandation est accompagnée de ses raisons."
      />

      <Controls
        weeks={weeks}
        week={week}
        onWeek={(value) => changeParams(() => setWeek(value))}
        language={language}
        onLanguage={(value) => changeParams(() => setLanguage(value))}
        onRun={run}
        running={running}
        hasResult={Boolean(report)}
      />

      {response?.data?.simulated_demand && (
        <Alert tone="warning" title="Demande simulée">
          {response.data.demand_source} Les ventes réelles de la boutique ne sont pas encore enregistrées.
        </Alert>
      )}

      {!active && (
        <EmptyState icon={Target} title="Prêt pour l'analyse">
          <p>
            L'analyse utilise votre profil et votre catalogue enregistrés dans Ma boutique. Elle est calculée par ShopPilot, sans IA,
            en quelques secondes.
          </p>
        </EmptyState>
      )}

      {active && analysis.isPending && <AnalysisSkeleton />}

      {profileMissing && (
        <EmptyState icon={Store} title="Aucun profil enregistré">
          <p>Le Strategy Lab a besoin du profil de votre boutique. Renseignez-le dans Ma boutique, puis revenez ici.</p>
          <Button asChild className="mt-4">
            <Link to="/app/business">Aller à Ma boutique</Link>
          </Button>
        </EmptyState>
      )}

      {analysis.error && !profileMissing && (
        <Alert tone="error" title="L'analyse n'a pas pu être réalisée">
          <p>{analysis.error.message}</p>
          <button type="button" onClick={() => void analysis.refetch()} className="mt-2 font-semibold underline underline-offset-4">
            Réessayer
          </button>
        </Alert>
      )}

      {response && report && !analysis.error && (
        <div className="space-y-5">
          <Tabs items={TABS} value={tab} onChange={(id) => setTab(id as TabId)} label="Sections du Strategy Lab" />
          {report.promotion_status === "no_products" && (
            <Alert tone="info" title="Catalogue vide">
              Aucun produit n'est enregistré pour cette semaine. Ajoutez vos produits dans{" "}
              <Link to="/app/business" className="font-semibold underline underline-offset-4">
                Ma boutique
              </Link>{" "}
              pour obtenir un classement et une campagne.
            </Alert>
          )}
          <TabPanel id="overview" active={tab === "overview"}>
            <OverviewTab response={response} />
          </TabPanel>
          <TabPanel id="channels" active={tab === "channels"}>
            <ChannelsTab response={response} insights={response.insights?.status === "generated" ? response.insights.insights : null} />
          </TabPanel>
          <TabPanel id="recommendations" active={tab === "recommendations"}>
            <RecommendationsTab
              response={response}
              enablingInsights={running && includeInsights}
              onEnableInsights={() => {
                if (!includeInsights) changeParams(() => setIncludeInsights(true));
                else void analysis.refetch();
              }}
            />
          </TabPanel>
          <TabPanel id="campaign" active={tab === "campaign"}>
            <CampaignTab
              canGenerate={generation.ok && !running}
              blockedReason={generation.reason}
              result={campaignResult}
              error={campaign.error}
              pending={campaign.isPending}
              onGenerate={generate}
              onReanalyze={reanalyze}
              useInsights={useInsights}
              onUseInsightsChange={setUseInsights}
            />
          </TabPanel>
        </div>
      )}
    </div>
  );
}
