import * as React from "react";

import { Badge } from "@/components/ui/badge";

export function PageHeader({
  title,
  description,
  status,
  actions,
}: {
  title: string;
  description: string;
  status?: "soon";
  actions?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="max-w-2xl">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-semibold tracking-tight sm:text-[1.7rem]">{title}</h1>
          {status === "soon" && <Badge variant="soon">À venir</Badge>}
        </div>
        <p className="mt-2 text-sm leading-relaxed text-muted-foreground sm:text-base">{description}</p>
      </div>
      {actions && <div className="flex shrink-0 gap-2">{actions}</div>}
    </div>
  );
}
