import { Clock, Compass, Info } from "lucide-react";

import { useBusinessChannels } from "@/api/queries/business";
import type { ChannelOut } from "@/api/types";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { SkeletonBlock } from "@/components/ui/spinner";
import { cn } from "@/lib/utils";

const LEVEL_STYLE: Record<ChannelOut["level"], string> = {
  prioritaire: "border-transparent bg-primary text-primary-foreground",
  recommande: "border-transparent bg-accent text-accent-foreground",
  a_verifier: "border-[var(--warning-border)] bg-[var(--warning-bg)] text-foreground",
  secondaire: "border-border bg-surface text-muted-foreground",
  non_adapte: "border-border text-muted-foreground",
};

function minutes([minimum, typical]: ChannelOut["weekly_minutes_estimate"]) {
  return minimum === typical ? `${minimum} min/semaine` : `${minimum} à ${typical} min/semaine`;
}

function ChannelCard({ channel }: { channel: ChannelOut }) {
  const muted = channel.level === "non_adapte" || channel.level === "secondaire";
  return (
    <li className={cn("rounded-[var(--radius-control)] border border-border bg-card p-4", muted && "bg-transparent")}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="font-semibold">{channel.name}</h4>
        <Badge className={LEVEL_STYLE[channel.level]}>{channel.level_label}</Badge>
      </div>
      <p className="mt-1 text-xs text-muted-foreground">
        {channel.usage_label} · {channel.feasibility_detail}
      </p>
      {channel.reasons.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm">
          {channel.reasons.slice(0, 3).map((reason) => (
            <li key={reason} className="flex gap-2">
              <span aria-hidden="true" className="mt-2 size-1.5 shrink-0 rounded-full bg-brand" />
              <span>{reason}</span>
            </li>
          ))}
        </ul>
      )}
      {channel.limitations.length > 0 && (
        <p className="mt-2 text-xs leading-relaxed text-muted-foreground">Limite : {channel.limitations[0]}</p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-border pt-3 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1">
          <Clock className="size-3.5" aria-hidden="true" /> {minutes(channel.weekly_minutes_estimate)} (estimation)
        </span>
        <span>Première action : {channel.first_action}</span>
      </div>
    </li>
  );
}

/** Channels recommended by the backend (select_channels) for the saved profile. Read-only. */
export function ChannelsPanel({ profileSaved }: { profileSaved: boolean }) {
  const channels = useBusinessChannels({ enabled: profileSaved });

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2">
        <Compass className="size-4 text-brand" aria-hidden="true" />
        <h3 className="text-sm font-semibold">Canaux recommandés pour votre profil</h3>
      </div>
      {!profileSaved && (
        <Alert tone="info">Enregistrez le profil : les canaux recommandés sont calculés à partir des informations enregistrées.</Alert>
      )}
      {profileSaved && channels.isPending && (
        <div className="grid gap-3 md:grid-cols-2" aria-label="Chargement des canaux">
          <SkeletonBlock className="h-36" />
          <SkeletonBlock className="h-36" />
        </div>
      )}
      {profileSaved && channels.isError && (
        <Alert tone="error" title="Les canaux recommandés n'ont pas pu être chargés.">
          {channels.error.message}
        </Alert>
      )}
      {channels.isSuccess && (
        <>
          <ul className="grid gap-3 md:grid-cols-2">
            {channels.data.channels.map((channel) => (
              <ChannelCard key={channel.channel_id} channel={channel} />
            ))}
          </ul>
          {channels.data.notes.length > 0 && (
            <div className="space-y-1">
              {channels.data.notes.map((note) => (
                <p key={note} className="flex gap-2 text-xs leading-relaxed text-muted-foreground">
                  <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" /> {note}
                </p>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
