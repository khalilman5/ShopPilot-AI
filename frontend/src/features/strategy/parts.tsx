import type { LucideIcon } from "lucide-react";
import * as React from "react";

import type { Observation } from "@/api/types";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { BASIS } from "./labels";

export function Panel({
  title,
  description,
  icon: Icon,
  children,
  className,
  aside,
}: {
  title: string;
  description?: string;
  icon?: LucideIcon;
  children: React.ReactNode;
  className?: string;
  aside?: React.ReactNode;
}) {
  return (
    <Card className={cn("p-5 sm:p-6", className)}>
      <div className="mb-4 flex items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          {Icon && (
            <span className="inline-flex size-9 shrink-0 items-center justify-center rounded-lg bg-surface text-muted-foreground">
              <Icon className="size-[18px]" aria-hidden="true" />
            </span>
          )}
          <div>
            <h3 className="font-semibold tracking-tight">{title}</h3>
            {description && <p className="mt-0.5 text-sm text-muted-foreground">{description}</p>}
          </div>
        </div>
        {aside}
      </div>
      {children}
    </Card>
  );
}

const BASIS_STYLE: Record<Observation["basis"], string> = {
  fact: "bg-surface text-muted-foreground",
  calculated: "bg-accent text-accent-foreground",
  assumption: "bg-[var(--warning-bg)] text-foreground",
  missing: "bg-danger/10 text-danger",
};

export function BasisTag({ basis }: { basis: Observation["basis"] }) {
  return (
    <span className={cn("shrink-0 self-start whitespace-nowrap rounded-full px-2 py-0.5 text-[10.5px] font-semibold", BASIS_STYLE[basis])}>
      {BASIS[basis]}
    </span>
  );
}

/** Statements of the diagnosis, each with what it rests on (fact, calculation, assumption). */
export function StatementList({
  items,
  empty,
  tone = "neutral",
}: {
  items: readonly Observation[];
  empty: string;
  tone?: "neutral" | "positive" | "negative";
}) {
  if (items.length === 0) return <p className="text-sm text-muted-foreground">{empty}</p>;
  const dot = { neutral: "bg-subtle", positive: "bg-brand", negative: "bg-danger" }[tone];
  return (
    <ul className="space-y-3">
      {items.map((item) => (
        <li key={item.id} className="flex gap-3 text-sm leading-relaxed">
          <span aria-hidden="true" className={cn("mt-2 size-1.5 shrink-0 rounded-full", dot)} />
          <span className="flex-1" dir="auto">
            {item.statement}
          </span>
          <BasisTag basis={item.basis} />
        </li>
      ))}
    </ul>
  );
}

export function Stat({ label, value, note }: { label: string; value: React.ReactNode; note?: string }) {
  return (
    <div className="rounded-[var(--radius-control)] border border-border p-3.5">
      <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-lg font-semibold tabular-nums tracking-tight">{value}</dd>
      {note && <p className="mt-0.5 text-[11px] leading-snug text-muted-foreground">{note}</p>}
    </div>
  );
}
