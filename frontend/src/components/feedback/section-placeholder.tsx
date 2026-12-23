import type { LucideIcon } from "lucide-react";

import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export interface PlannedSection {
  title: string;
  description: string;
  icon: LucideIcon;
}

/** Grid of the sections a page will contain: structure only, no data. */
export function PlannedSections({ sections }: { sections: readonly PlannedSection[] }) {
  return (
    <div>
      <div className="mb-4 flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold text-muted-foreground">Sections prévues</h2>
        <span className="text-xs text-muted-foreground">Arrivent dans une prochaine version</span>
      </div>
      <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {sections.map((section) => (
          <li key={section.title}>
            <Card className="h-full">
              <CardHeader>
                <span className="mb-2 inline-flex size-9 items-center justify-center rounded-lg bg-surface text-muted-foreground">
                  <section.icon className="size-[18px]" aria-hidden="true" />
                </span>
                <CardTitle>{section.title}</CardTitle>
                <CardDescription>{section.description}</CardDescription>
              </CardHeader>
            </Card>
          </li>
        ))}
      </ul>
    </div>
  );
}
