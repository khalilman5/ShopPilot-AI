/**
 * Business profile form: conversion between the API schemas and the form values.
 * Only the shape and the obvious limits are checked here (required name, lengths, numbers);
 * every business rule stays in Python and its French message is shown as it comes.
 */
import { z } from "zod";

import type { OptionsResponse, ProfileData, ProfileInput } from "@/api/types";

export type Objective = ProfileInput["objectives"][number];
export type Channel = NonNullable<ProfileInput["available_channels"]>[number];
export type BusinessType = NonNullable<ProfileInput["business_type"]>;
export type Language = ProfileInput["preferred_language"];
export type YesNo = "unknown" | "yes" | "no";

export const WEIGHT_MIN = 1;
export const WEIGHT_MAX = 10;
/** Importance given to a newly selected objective (as in the Streamlit page). */
export const WEIGHT_DEFAULT = 5;

export interface ProfileFormValues {
  business_name: string;
  city: string;
  business_type: BusinessType | "";
  sector: string;
  description: string;
  preferred_language: Language;
  has_physical_store: YesNo;
  has_customer_contacts: YesNo;
  target_customers: string;
  target_customers_real: boolean;
  objectives: Objective[];
  weights: Partial<Record<Objective, number>>;
  /** Kept as text: an empty field is "not entered", never 0. */
  budget_mad: string;
  available_minutes: string;
  no_channel: boolean;
  channels: Channel[];
}

const yesNo = (value: boolean | null | undefined): YesNo => (value === true ? "yes" : value === false ? "no" : "unknown");
const fromYesNo = (value: YesNo): boolean | null => (value === "yes" ? true : value === "no" ? false : null);
const optionalText = (value: string): string | null => (value.trim() === "" ? null : value.trim());

export function parseNumber(text: string): number | null {
  const normalized = text.trim().replace(/\s/g, "").replace(",", ".");
  if (normalized === "") return null;
  const value = Number(normalized);
  return Number.isFinite(value) ? value : Number.NaN;
}

/** A saved weight is shown as is when it is a whole number from 1 to 10, otherwise 5. */
function displayedWeight(weight: number | undefined): number {
  return weight !== undefined && Number.isInteger(weight) && weight >= WEIGHT_MIN && weight <= WEIGHT_MAX
    ? weight
    : WEIGHT_DEFAULT;
}

/** Form values from the saved profile, or an empty form when nothing is saved:
 *  no budget, time or objective is pre-filled for the merchant.
 *  Every objective of `allObjectives` gets an importance (shown once it is selected),
 *  so that a slider never starts from the browser's own default position. */
export function toFormValues(
  profile: ProfileData | null | undefined,
  allObjectives: readonly string[] = [],
): ProfileFormValues {
  const defaults: Partial<Record<Objective, number>> = {};
  for (const objective of allObjectives) defaults[objective as Objective] = WEIGHT_DEFAULT;
  if (!profile) {
    return {
      business_name: "", city: "", business_type: "", sector: "", description: "", preferred_language: "fr",
      has_physical_store: "unknown", has_customer_contacts: "unknown", target_customers: "",
      target_customers_real: false, objectives: [], weights: defaults, budget_mad: "", available_minutes: "",
      no_channel: false, channels: [],
    };
  }
  const weights: Partial<Record<Objective, number>> = { ...defaults };
  for (const objective of profile.objectives) weights[objective] = displayedWeight(profile.objective_weights[objective]);
  return {
    business_name: profile.business_name,
    city: profile.city ?? "",
    business_type: profile.business_type ?? "",
    sector: profile.sector ?? "",
    description: profile.description ?? "",
    preferred_language: profile.preferred_language,
    has_physical_store: yesNo(profile.has_physical_store),
    has_customer_contacts: yesNo(profile.has_customer_contacts),
    target_customers: profile.target_customers ?? "",
    target_customers_real: profile.target_customers_basis === "customer_data",
    objectives: [...profile.objectives],
    weights,
    budget_mad: String(profile.budget_mad),
    available_minutes: String(profile.available_minutes),
    no_channel: profile.available_channels !== null && profile.available_channels.length === 0,
    channels: [...(profile.available_channels ?? [])],
  };
}

/** The PUT /api/business/profile body. Validated values only (see profileFormSchema). */
export function toProfileInput(values: ProfileFormValues): ProfileInput {
  const weights: Record<string, number> = {};
  for (const objective of values.objectives) weights[objective] = values.weights[objective] ?? WEIGHT_DEFAULT;
  return {
    business_name: values.business_name.trim(),
    city: optionalText(values.city),
    business_type: values.business_type === "" ? null : values.business_type,
    sector: optionalText(values.sector),
    description: optionalText(values.description),
    preferred_language: values.preferred_language,
    objectives: values.objectives,
    objective_weights: weights,
    budget_mad: parseNumber(values.budget_mad) as number,
    available_minutes: parseNumber(values.available_minutes) as number,
    // No choice and "no channel" unticked = not provided (null); "no channel" = [].
    available_channels: values.no_channel ? [] : values.channels.length > 0 ? values.channels : null,
    target_customers: optionalText(values.target_customers),
    target_customers_basis: values.target_customers_real ? "customer_data" : "assumption",
    has_physical_store: fromYesNo(values.has_physical_store),
    has_customer_contacts: fromYesNo(values.has_customer_contacts),
  };
}

export function profileFormSchema(limits: OptionsResponse["text_limits"]) {
  const text = (field: string, label: string) =>
    z.string().max(limits[field] ?? 500, `${label} : ${limits[field] ?? 500} caractères maximum.`);
  return z.object({
    business_name: z
      .string()
      .refine((value) => value.trim() !== "", "Le nom de la boutique est obligatoire.")
      .pipe(text("business_name", "Nom de la boutique")),
    city: text("city", "Ville"),
    business_type: z.string(),
    sector: text("sector", "Secteur"),
    description: text("description", "Description"),
    preferred_language: z.enum(["fr", "ary"]),
    has_physical_store: z.enum(["unknown", "yes", "no"]),
    has_customer_contacts: z.enum(["unknown", "yes", "no"]),
    target_customers: text("target_customers", "Clientèle visée"),
    target_customers_real: z.boolean(),
    objectives: z.array(z.string()).min(1, "Sélectionnez au moins un objectif."),
    weights: z.record(z.string(), z.number().int().min(WEIGHT_MIN).max(WEIGHT_MAX)),
    budget_mad: z.string().superRefine((value, ctx) => {
      const number = parseNumber(value);
      if (number === null) ctx.addIssue({ code: "custom", message: "Indiquez votre budget (0 si vous n'avez pas de budget)." });
      else if (Number.isNaN(number) || number < 0) ctx.addIssue({ code: "custom", message: "Le budget doit être un nombre positif ou nul." });
    }),
    available_minutes: z.string().superRefine((value, ctx) => {
      const number = parseNumber(value);
      if (number === null) ctx.addIssue({ code: "custom", message: "Indiquez le temps dont vous disposez chaque semaine." });
      else if (Number.isNaN(number) || number < 0 || !Number.isInteger(number))
        ctx.addIssue({ code: "custom", message: "Le temps disponible doit être un nombre entier de minutes, positif ou nul." });
    }),
    no_channel: z.boolean(),
    channels: z.array(z.string()),
  });
}

/** Form field that shows a backend error, from the API's error.field. */
export function formFieldFor(apiField: string | null): keyof ProfileFormValues | null {
  if (!apiField) return null;
  const root = apiField.split(".")[0] ?? "";
  const mapping: Record<string, keyof ProfileFormValues> = {
    objective_weights: "weights",
    available_channels: "channels",
    target_customers_basis: "target_customers_real",
  };
  if (root in mapping) return mapping[root] ?? null;
  const fields: (keyof ProfileFormValues)[] = [
    "business_name", "city", "business_type", "sector", "description", "preferred_language",
    "has_physical_store", "has_customer_contacts", "target_customers", "objectives", "budget_mad",
    "available_minutes",
  ];
  return (fields as string[]).includes(root) ? (root as keyof ProfileFormValues) : null;
}

/** "2026-12-23 14:02:11" (SQLite, UTC) shown in the merchant's local time. */
export function formatUpdatedAt(value: string | null | undefined): string | null {
  if (!value) return null;
  const date = new Date(`${value.replace(" ", "T")}Z`);
  if (Number.isNaN(date.getTime())) return null;
  return new Intl.DateTimeFormat("fr-FR", { dateStyle: "long", timeStyle: "short" }).format(date);
}
