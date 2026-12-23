import { CheckCircle2, Clock, MinusCircle, Sparkles } from "lucide-react";

import type { AnalyzeResponse, CampaignBrief, StrategyInsights } from "@/api/types";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { formatMinutes, ROLES } from "./labels";
import { Panel, Stat } from "./parts";

type Channel = CampaignBrief["channels"][number];

const ROLE_ORDER: Record<Channel["role"], number> = { executed: 0, recommended_not_generated: 1, not_suitable: 2 };

function ChannelCard({ channel, explanation }: { channel: Channel; explanation?: string }) {
  const unsuitable = channel.role === "not_suitable";
  return (
    <Card className={cn("flex flex-col gap-4 p-5", unsuitable && "opacity-90")}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="font-semibold tracking-tight">{channel.name}</h3>
          <p className="mt-0.5 text-sm text-muted-foreground">{ROLES[channel.role]}</p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Badge variant={channel.role === "executed" ? "available" : unsuitable ? "soon" : "outline"}>{channel.level_label}</Badge>
          <Badge variant="outline" title="Adéquation calculée par ShopPilot (0 à 100)">
            Adéquation {channel.suitability_score} / 100
          </Badge>
        </div>
      </div>

      {explanation && (
        <p className="flex gap-2 rounded-[var(--radius-control)] bg-surface p-3 text-sm" dir="auto">
          <Sparkles className="mt-0.5 size-4 shrink-0 text-brand" aria-hidden="true" />
          <span>{explanation}</span>
        </p>
      )}

      {channel.reasons.length > 0 && (
        <div>
          <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Pourquoi</p>
          <ul className="space-y-1.5 text-sm">
            {channel.reasons.map((reason) => (
              <li key={reason} className="flex gap-2">
                <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-brand" aria-hidden="true" />
                <span dir="auto">{reason}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {channel.limitations.length > 0 && (
        <div>
          <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Limites</p>
          <ul className="space-y-1.5 text-sm">
            {channel.limitations.map((limit) => (
              <li key={limit} className="flex gap-2">
                <MinusCircle className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                <span dir="auto">{limit}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <dl className="mt-auto grid gap-2 border-t border-border pt-4 text-sm sm:grid-cols-2">
        <div>
          <dt className="text-xs text-muted-foreground">Conditions</dt>
          <dd dir="auto">{channel.feasibility_detail}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Temps estimé (hypothèse)</dt>
          <dd>{formatMinutes(channel.weekly_minutes_estimate)}</dd>
        </div>
        {channel.first_action && !unsuitable && (
          <div className="sm:col-span-2">
            <dt className="text-xs text-muted-foreground">Première action</dt>
            <dd dir="auto">{channel.first_action}</dd>
          </div>
        )}
      </dl>
    </Card>
  );
}

export function ChannelsTab({ response, insights }: { response: AnalyzeResponse; insights?: StrategyInsights | null }) {
  const report = response.report!;
  const channels = [...(report.brief?.channels ?? [])].sort(
    (a, b) => ROLE_ORDER[a.role] - ROLE_ORDER[b.role] || b.suitability_score - a.suitability_score,
  );
  const time = report.plan?.time_allocation;
  const explanations = new Map((insights?.channels ?? []).map((item) => [item.channel_id, item.explanation]));

  if (channels.length === 0) {
    return (
      <Alert tone="info" title="Aucune analyse de canal">
        Les canaux sont analysés lorsqu'un produit peut être présenté. Complétez le profil et le catalogue dans Ma boutique.
      </Alert>
    );
  }

  return (
    <div className="space-y-5">
      {time && (
        <Panel title="Temps disponible" description={time.note} icon={Clock}>
          <dl className="grid gap-3 sm:grid-cols-3">
            <Stat label="Temps déclaré" value={time.weekly_minutes_available === null ? "Non renseigné" : `${time.weekly_minutes_available} min/semaine`} />
            <Stat
              label="Canal de la campagne"
              value={formatMinutes(time.executed_channel_estimate ?? [0, 0])}
              note={time.executed_channel_fits === false ? "Dépasse le temps déclaré" : time.executed_channel_fits ? "Compatible avec le temps déclaré" : undefined}
            />
            <Stat
              label="Tous les canaux prioritaires (minimum)"
              value={`${time.priority_channels_minimum_total} min/semaine`}
              note={time.priority_channels_fit === false ? "Dépasse le temps déclaré" : time.priority_channels_fit ? "Compatible avec le temps déclaré" : undefined}
            />
          </dl>
        </Panel>
      )}
      <Alert tone="info" title="Seul Instagram est généré aujourd'hui">
        La campagne produit des contenus pour le canal utilisé. Les autres canaux recommandés n'ont pas encore de contenu généré.
      </Alert>
      <div className="grid gap-5 lg:grid-cols-2">
        {channels.map((channel) => (
          <ChannelCard key={channel.channel_id} channel={channel} explanation={explanations.get(channel.channel_id)} />
        ))}
      </div>
    </div>
  );
}
