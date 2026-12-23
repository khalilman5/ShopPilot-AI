import * as React from "react";

import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";

/** One numbered section of the Ma boutique page. */
export function SectionCard({
  id,
  number,
  title,
  description,
  aside,
  children,
  className,
}: {
  id: string;
  number: number;
  title: string;
  description: string;
  aside?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  const headingId = `${id}-titre`;
  return (
    <section id={id} aria-labelledby={headingId} className="scroll-mt-24">
      <Card className={cn("overflow-hidden", className)}>
        <div className="flex flex-col gap-3 border-b border-border px-5 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <div className="flex items-start gap-3">
            <span className="mt-0.5 inline-flex size-7 shrink-0 items-center justify-center rounded-full bg-accent text-xs font-semibold text-accent-foreground">
              {number}
            </span>
            <div>
              <h2 id={headingId} className="text-base font-semibold tracking-tight">
                {title}
              </h2>
              <p className="mt-0.5 text-sm text-muted-foreground">{description}</p>
            </div>
          </div>
          {aside}
        </div>
        <div className="px-5 py-5 sm:px-6 sm:py-6">{children}</div>
      </Card>
    </section>
  );
}
