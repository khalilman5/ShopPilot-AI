import { AlertTriangle, CheckCircle2, Info, XCircle } from "lucide-react";
import * as React from "react";

import { cn } from "@/lib/utils";

const STYLES = {
  info: { icon: Info, box: "border-border bg-surface text-foreground", iconClass: "text-muted-foreground" },
  success: { icon: CheckCircle2, box: "border-brand/30 bg-accent text-accent-foreground", iconClass: "text-brand-strong" },
  warning: { icon: AlertTriangle, box: "border-[var(--warning-border)] bg-[var(--warning-bg)] text-foreground", iconClass: "text-[var(--warning-icon)]" },
  error: { icon: XCircle, box: "border-danger/30 bg-danger/5 text-foreground", iconClass: "text-danger" },
} as const;

export function Alert({
  tone = "info",
  title,
  children,
  className,
  role,
}: {
  tone?: keyof typeof STYLES;
  title?: string;
  children?: React.ReactNode;
  className?: string;
  role?: "status" | "alert";
}) {
  const style = STYLES[tone];
  const Icon = style.icon;
  return (
    <div
      role={role ?? (tone === "error" ? "alert" : "status")}
      className={cn("flex gap-3 rounded-[var(--radius-control)] border p-3.5 text-sm", style.box, className)}
    >
      <Icon className={cn("mt-0.5 size-4 shrink-0", style.iconClass)} aria-hidden="true" />
      <div className="min-w-0 space-y-1 leading-relaxed">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className="text-[0.84rem] opacity-90">{children}</div>}
      </div>
    </div>
  );
}
