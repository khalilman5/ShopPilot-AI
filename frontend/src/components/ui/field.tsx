import * as React from "react";

import { cn } from "@/lib/utils";

/** Label, control, hint and error message, linked for screen readers. */
export function Field({
  id,
  label,
  hint,
  error,
  optional,
  className,
  children,
}: {
  id: string;
  label: string;
  hint?: React.ReactNode;
  error?: string;
  optional?: boolean;
  className?: string;
  children: React.ReactElement<Record<string, unknown>>;
}) {
  const hintId = hint ? `${id}-hint` : undefined;
  const errorId = error ? `${id}-error` : undefined;
  const control = React.cloneElement(children, {
    id,
    "aria-invalid": error ? true : undefined,
    "aria-describedby": [hintId, errorId].filter(Boolean).join(" ") || undefined,
  });
  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      <label htmlFor={id} className="text-sm font-medium text-foreground">
        {label}
        {optional && <span className="ml-1.5 text-xs font-normal text-muted-foreground">(facultatif)</span>}
      </label>
      {control}
      {hint && !error && (
        <p id={hintId} className="text-xs leading-relaxed text-muted-foreground">
          {hint}
        </p>
      )}
      {error && (
        <p id={errorId} role="alert" className="text-xs font-medium text-danger">
          {error}
        </p>
      )}
    </div>
  );
}

/** A group of choices (radios or checkboxes) with a visible legend. */
export function FieldSet({
  legend,
  hint,
  error,
  children,
  className,
}: {
  legend: string;
  hint?: React.ReactNode;
  error?: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <fieldset className={cn("flex flex-col gap-2", className)} aria-invalid={error ? true : undefined}>
      <legend className="mb-1 text-sm font-medium text-foreground">{legend}</legend>
      {children}
      {hint && !error && <p className="text-xs leading-relaxed text-muted-foreground">{hint}</p>}
      {error && (
        <p role="alert" className="text-xs font-medium text-danger">
          {error}
        </p>
      )}
    </fieldset>
  );
}

/** Selectable chip (checkbox or radio) used for objectives, channels and yes/no answers. */
export const ChoiceChip = React.forwardRef<
  HTMLInputElement,
  Omit<React.InputHTMLAttributes<HTMLInputElement>, "type"> & { type?: "checkbox" | "radio"; label: string; icon?: React.ReactNode }
>(({ label, icon, className, type = "checkbox", ...props }, ref) => (
  <label
    className={cn(
      "relative inline-flex cursor-pointer select-none items-center gap-2 rounded-[var(--radius-control)] border border-border bg-card px-3 py-2 text-sm font-medium text-muted-foreground transition-colors duration-150 hover:border-brand/40 hover:text-foreground has-[:checked]:border-brand has-[:checked]:bg-accent has-[:checked]:text-accent-foreground has-[:disabled]:cursor-not-allowed has-[:disabled]:opacity-50 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-ring",
      className,
    )}
  >
    <input ref={ref} type={type} className="sr-only" {...props} />
    {icon}
    {label}
  </label>
));
ChoiceChip.displayName = "ChoiceChip";
