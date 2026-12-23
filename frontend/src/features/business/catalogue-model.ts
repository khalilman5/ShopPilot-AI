/** Catalogue table: API rows ↔ editable text values. Empty cells are sent as null, never 0. */
import type { CatalogueProduct, CatalogueRowInput } from "@/api/types";
import { parseNumber } from "./profile-model";

export const COUNT_FIELDS = ["stock_quantity", "instagram_views", "instagram_likes", "instagram_comments", "instagram_shares"] as const;
export type CountField = (typeof COUNT_FIELDS)[number];

export interface CatalogueRowValues {
  product_id: string;
  name: string;
  stock_quantity: string;
  price: string;
  instagram_views: string;
  instagram_likes: string;
  instagram_comments: string;
  instagram_shares: string;
}

const text = (value: number | null | undefined) => (value === null || value === undefined ? "" : String(value));

export function toRowValues(product: CatalogueProduct): CatalogueRowValues {
  return {
    product_id: product.product_id,
    name: product.name,
    stock_quantity: text(product.stock_quantity),
    price: text(product.price),
    instagram_views: text(product.instagram_views),
    instagram_likes: text(product.instagram_likes),
    instagram_comments: text(product.instagram_comments),
    instagram_shares: text(product.instagram_shares),
  };
}

export function sameRow(a: CatalogueRowValues, b: CatalogueRowValues): boolean {
  return (Object.keys(a) as (keyof CatalogueRowValues)[]).every((key) => a[key].trim() === b[key].trim());
}

/** Client check of one cell (format only); the backend validates the values themselves. */
export function cellError(field: keyof CatalogueRowValues, value: string): string | undefined {
  if (field === "name") return value.trim() === "" ? "Le nom est obligatoire." : undefined;
  if (field === "product_id") return undefined;
  const number = parseNumber(value);
  if (number === null) return undefined;
  if (Number.isNaN(number) || number < 0) return "Nombre positif ou nul.";
  if (field !== "price" && !Number.isInteger(number)) return "Nombre entier.";
  return undefined;
}

export function toRowInput(values: CatalogueRowValues): CatalogueRowInput {
  const count = (field: CountField) => parseNumber(values[field]);
  return {
    product_id: values.product_id,
    name: values.name.trim(),
    stock_quantity: count("stock_quantity"),
    price: parseNumber(values.price),
    instagram_views: count("instagram_views"),
    instagram_likes: count("instagram_likes"),
    instagram_comments: count("instagram_comments"),
    instagram_shares: count("instagram_shares"),
  };
}

/** "2018-06-16" → "16 juin 2018". */
export function formatWeek(week: string): string {
  const date = new Date(`${week}T00:00:00Z`);
  return Number.isNaN(date.getTime())
    ? week
    : new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(date);
}

export function formatRate(rate: number | null | undefined): string {
  return rate === null || rate === undefined
    ? "—"
    : `${new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 }).format(rate)} %`;
}
