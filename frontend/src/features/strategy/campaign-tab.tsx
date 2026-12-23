import { AlertTriangle, CalendarDays, Clapperboard, Clock, Loader2, MessageCircle, RefreshCcw, Sparkles, Target, Wand2 } from "lucide-react";

import type { ApiError } from "@/api/errors";
import type { CampaignResponse, StrategyCampaign } from "@/api/types";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { CAMPAIGN_MODE, campaignErrorMessage, CONFIDENCE, formatPercent, FORMATS } from "./labels";
import { Panel } from "./parts";

const DAY_NAMES = ["Jour 1", "Jour 2", "Jour 3", "Jour 4", "Jour 5", "Jour 6", "Jour 7"];

export function WeekPlan({ campaign }: { campaign: StrategyCampaign }) {
  const channel = campaign.channels_executed.map((item) => item.name).join(", ") || "Instagram";
  const byDay = new Map(campaign.schedule.map((item) => [item.day, item]));
  return (
    <Panel
      title="Plan marketing sur 7 jours"
      description={`Canal : ${channel}. Temps total ${campaign.total_minutes} min, coût ${campaign.total_cost_mad} MAD (campagne organique).`}
      icon={CalendarDays}
    >
      <ol className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 2xl:grid-cols-7" aria-label="Calendrier de la campagne">
        {DAY_NAMES.map((label, index) => {
          const item = byDay.get(index + 1);
          return (
            <li
              key={label}
              className={cn(
                "flex flex-col gap-2 rounded-[var(--radius-control)] border p-3.5 text-sm",
                item ? "border-border bg-card" : "border-dashed border-border bg-surface",
              )}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="whitespace-nowrap text-xs font-semibold uppercase tracking-wide text-muted-foreground">{label}</span>
                {item && <Badge variant={item.format === "autre" ? "outline" : "available"}>{FORMATS[item.format] ?? item.format}</Badge>}
              </div>
              {item ? (
                <>
                  <p className="flex-1 leading-snug" dir="auto">{item.action}</p>
                  <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                    <Clock className="size-3.5" aria-hidden="true" /> {item.minutes} min · {channel}
                  </p>
                </>
              ) : (
                <p className="text-muted-foreground">Pas d'action prévue.</p>
              )}
            </li>
          );
        })}
      </ol>
    </Panel>
  );
}

function ContentCard({ title, day, concept, caption }: { title: string; day: number; concept: string; caption: string }) {
  return (
    <Card className="flex flex-col gap-3 p-5">
      <div className="flex items-center justify-between">
        <h4 className="font-semibold">{title}</h4>
        <Badge variant="outline">Jour {day}</Badge>
      </div>
      <p className="text-sm text-muted-foreground" dir="auto">{concept}</p>
      <div className="rounded-[var(--radius-control)] bg-surface p-3.5">
        <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Légende proposée</p>
        <p className="whitespace-pre-line text-sm" dir="auto">{caption}</p>
      </div>
    </Card>
  );
}

function GeneratedCampaign({ campaign }: { campaign: StrategyCampaign }) {
  const confidence = campaign.product_confidence ? CONFIDENCE[campaign.product_confidence] : null;
  return (
    <div className="space-y-5">
      <Panel
        title={campaign.product_name ? `Campagne : ${campaign.product_name}` : "Campagne générée"}
        description={campaign.mode ? CAMPAIGN_MODE[campaign.mode] : undefined}
        icon={Sparkles}
        aside={confidence ? <Badge variant="outline">Fiabilité du produit {confidence.label}</Badge> : undefined}
      >
        <dl className="grid gap-4 text-sm md:grid-cols-3">
          <div>
            <dt className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Concept</dt>
            <dd className="mt-1" dir="auto">{campaign.concept}</dd>
          </div>
          <div>
            <dt className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Message clé</dt>
            <dd className="mt-1" dir="auto">{campaign.key_message}</dd>
          </div>
          <div>
            <dt className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Appel à l'action</dt>
            <dd className="mt-1 flex gap-1.5" dir="auto">
              <MessageCircle className="mt-0.5 size-4 shrink-0 text-brand" aria-hidden="true" />
              {campaign.call_to_action}
            </dd>
          </div>
        </dl>
        {campaign.objectives.length > 0 && (
          <div className="mt-4 flex flex-wrap gap-1.5">
            {campaign.objectives.map((item) => (
              <Badge key={item.objective} variant="outline">
                <Target className="mr-1 size-3" aria-hidden="true" />
                {item.label} · {formatPercent(item.share)}
              </Badge>
            ))}
          </div>
        )}
      </Panel>

      <WeekPlan campaign={campaign} />

      <div className="grid gap-5 md:grid-cols-2">
        {campaign.reel && <ContentCard title="Reel" day={campaign.reel.day} concept={campaign.reel.concept} caption={campaign.reel.caption} />}
        {campaign.story && <ContentCard title="Story" day={campaign.story.day} concept={campaign.story.concept} caption={campaign.story.caption} />}
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title="Mesurer les résultats" icon={Target}>
          <ul className="space-y-3 text-sm">
            {campaign.measurement.map((item) => (
              <li key={item.name}>
                <p className="font-medium" dir="auto">{item.name}</p>
                <p className="text-muted-foreground" dir="auto">{item.how_to_measure}</p>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title="Risques et limites" icon={AlertTriangle}>
          <ul className="list-disc space-y-1.5 pl-4 text-sm">
            {[...campaign.product_limitations, ...campaign.risks].map((item) => (
              <li key={item} dir="auto">{item}</li>
            ))}
          </ul>
          {campaign.channels_later.length > 0 && (
            <p className="mt-3 text-xs text-muted-foreground">
              Recommandés pour plus tard, sans contenu généré : {campaign.channels_later.map((item) => item.name).join(", ")}.
            </p>
          )}
        </Panel>
      </div>
    </div>
  );
}

/** Non-generated outcome returned with HTTP 200: rejected, unavailable or invalid input. */
function CampaignOutcome({ campaign }: { campaign: StrategyCampaign }) {
  if (campaign.status === "rejected") {
    return (
      <Alert tone="warning" title="Campagne refusée par les contrôles de qualité">
        {/* The backend message repeats the issues after its first line: they are listed below instead. */}
        <p>{campaign.message?.split("\n")[0] ?? "La campagne générée ne respectait pas votre profil ou les règles de qualité. Elle n'a pas été enregistrée."}</p>
        {campaign.issues.length > 0 && (
          <ul className="mt-2 list-disc pl-4">
            {campaign.issues.map((issue) => (
              <li key={`${issue.location}-${issue.message}`}>
                {issue.location} : {issue.message}
              </li>
            ))}
          </ul>
        )}
      </Alert>
    );
  }
  return (
    <Alert tone={campaign.status === "unavailable" ? "warning" : "info"} title={campaign.status === "unavailable" ? "Génération indisponible" : "Rien à générer pour l'instant"}>
      {campaign.message ?? "La campagne n'a pas pu être générée."}
    </Alert>
  );
}

export function CampaignTab({
  canGenerate,
  blockedReason,
  result,
  error,
  pending,
  onGenerate,
  onReanalyze,
  useInsights,
  onUseInsightsChange,
}: {
  canGenerate: boolean;
  blockedReason?: string;
  result?: CampaignResponse;
  error: ApiError | null;
  pending: boolean;
  onGenerate: () => void;
  onReanalyze: () => void;
  useInsights: boolean;
  onUseInsightsChange: (value: boolean) => void;
}) {
  const campaign = result?.campaign ?? null;
  const generated = campaign?.status === "generated";

  return (
    <div className="space-y-5">
      <Card className="flex flex-col gap-4 p-5 sm:flex-row sm:items-center sm:justify-between sm:p-6">
        <div className="flex items-start gap-3">
          <span className="inline-flex size-9 shrink-0 items-center justify-center rounded-lg bg-surface text-muted-foreground">
            <Clapperboard className="size-[18px]" aria-hidden="true" />
          </span>
          <div>
            <h3 className="font-semibold tracking-tight">Campagne Instagram et plan de 7 jours</h3>
            <p className="mt-0.5 max-w-xl text-sm text-muted-foreground">
              L'IA rédige un Reel, une Story et un calendrier de 7 jours à partir de l'analyse. Le texte est vérifié avant d'être affiché.
              Budget utilisé : 0 MAD. Cela peut prendre jusqu'à une minute.
            </p>
            <label className="mt-3 flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="size-4 accent-[var(--brand-emerald)]"
                checked={useInsights}
                onChange={(event) => onUseInsightsChange(event.target.checked)}
                disabled={pending}
              />
              Utiliser aussi les explications IA (un appel supplémentaire)
            </label>
          </div>
        </div>
        <Button onClick={onGenerate} disabled={!canGenerate || pending} className="shrink-0">
          {pending ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : generated ? <RefreshCcw className="size-4" aria-hidden="true" /> : <Wand2 className="size-4" aria-hidden="true" />}
          {pending ? "Génération en cours…" : generated ? "Générer une autre version" : "Générer la campagne"}
        </Button>
      </Card>

      {!canGenerate && blockedReason && <Alert tone="info" title="Génération impossible pour l'instant">{blockedReason}</Alert>}

      {pending && (
        <div role="status" className="flex items-center gap-3 rounded-[var(--radius-card)] border border-border bg-card p-5 text-sm">
          <Loader2 className="size-5 animate-spin text-brand" aria-hidden="true" />
          Rédaction et vérification de la campagne…
        </div>
      )}

      {!pending && error && (
        <Alert tone="error" title="La campagne n'a pas pu être générée">
          <p>{campaignErrorMessage(error)}</p>
          <div className="mt-2 flex flex-wrap gap-3">
            {error.code === "report_outdated" ? (
              <button type="button" onClick={onReanalyze} className="font-semibold underline underline-offset-4">
                Relancer l'analyse
              </button>
            ) : (
              <button type="button" onClick={onGenerate} className="font-semibold underline underline-offset-4">
                Réessayer
              </button>
            )}
          </div>
        </Alert>
      )}

      {!pending && !error && campaign && (generated ? <GeneratedCampaign campaign={campaign} /> : <CampaignOutcome campaign={campaign} />)}

      {!pending && !error && !campaign && canGenerate && (
        <div className="rounded-[var(--radius-card)] border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
          Le plan de 7 jours apparaîtra ici après la génération de la campagne. Il n'est pas calculé tant que la campagne n'est pas générée.
        </div>
      )}
    </div>
  );
}
