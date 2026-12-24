import type { DashboardProduct, DashboardResponse } from "@/api/types";

/**
 * Dashboard figures, computed only from what GET /api/dashboard/summary returns: the products
 * the merchant saved in Ma boutique (names, prices, stocks, Instagram statistics) and the
 * engagement rate Ma boutique already computes. No sale, revenue, conversion or history is
 * derived here, and nothing comes from the Olist simulation.
 */

export type Catalogue = NonNullable<DashboardResponse["catalogue"]>;

export const productName = (product: DashboardProduct) => product.name ?? "Produit sans nom";

const known = (values: (number | null | undefined)[]) =>
  values.filter((value): value is number => typeof value === "number");

const sum = (values: number[]) => values.reduce((total, value) => total + value, 0);

export interface Kpis {
  products: number;
  totalStock: number | null;
  stockKnown: number;
  averagePrice: number | null;
  priceKnown: number;
  views: number | null;
  interactions: number | null;
  statsKnown: number;
}

export function kpis(catalogue: Catalogue): Kpis {
  const prices = known(catalogue.products.map((p) => p.price));
  const withStats = catalogue.products.filter((p) => !p.missing.includes("statistiques Instagram"));
  const views = known(withStats.map((p) => p.instagram_views));
  const interactions = known(withStats.flatMap((p) => [p.instagram_likes, p.instagram_comments, p.instagram_shares]));
  return {
    products: catalogue.saved_products,
    totalStock: catalogue.total_stock,
    stockKnown: known(catalogue.products.map((p) => p.stock_quantity)).length,
    // A mean of the saved prices only: meaningful with at least two known prices.
    averagePrice: prices.length >= 2 ? sum(prices) / prices.length : null,
    priceKnown: prices.length,
    views: views.length ? sum(views) : null,
    interactions: interactions.length ? sum(interactions) : null,
    statsKnown: withStats.length,
  };
}

export interface StockSlice {
  name: string;
  stock: number;
  share: number; // Share of the known total stock, 0-1
}

export function stockDistribution(catalogue: Catalogue): StockSlice[] {
  const rows = catalogue.products
    .filter((p) => typeof p.stock_quantity === "number")
    .map((p) => ({ name: productName(p), stock: p.stock_quantity as number }));
  const total = sum(rows.map((row) => row.stock));
  return rows.map((row) => ({ ...row, share: total ? row.stock / total : 0 }));
}

export function priceComparison(catalogue: Catalogue): { name: string; price: number }[] {
  return catalogue.products
    .filter((p) => typeof p.price === "number")
    .map((p) => ({ name: productName(p), price: p.price as number }))
    .sort((a, b) => b.price - a.price);
}

export interface EngagementRow {
  name: string;
  views: number | null;
  likes: number | null;
  comments: number | null;
  shares: number | null;
  rate: number | null;
}

export function engagement(catalogue: Catalogue): EngagementRow[] {
  return catalogue.products
    .filter((p) => !p.missing.includes("statistiques Instagram"))
    .map((p) => ({
      name: productName(p),
      views: p.instagram_views,
      likes: p.instagram_likes,
      comments: p.instagram_comments,
      shares: p.instagram_shares,
      rate: p.engagement_rate,
    }));
}

export interface Leader {
  label: string;
  names: string[];
  value: number;
  unit: string;
}

const LEADERS = [
  { key: "views", label: "Le plus de vues", unit: "vues" },
  { key: "likes", label: "Le plus de j'aime", unit: "j'aime" },
  { key: "comments", label: "Le plus de commentaires", unit: "commentaires" },
  { key: "shares", label: "Le plus de partages", unit: "partages" },
] as const;

/** Facts read from the saved statistics (who has the most views, likes…), never an estimate. */
export function leaders(catalogue: Catalogue): Leader[] {
  const rows = engagement(catalogue);
  const facts: Leader[] = [];
  for (const { key, label, unit } of LEADERS) {
    const values = rows.filter((row) => typeof row[key] === "number");
    if (values.length < 2) continue;
    const best = Math.max(...values.map((row) => row[key] as number));
    facts.push({ label, unit, value: best, names: values.filter((row) => row[key] === best).map((row) => row.name) });
  }
  const stocks = stockDistribution(catalogue);
  if (stocks.length >= 2) {
    const best = Math.max(...stocks.map((row) => row.stock));
    facts.push({ label: "Le plus grand stock", unit: "unités", value: best, names: stocks.filter((row) => row.stock === best).map((row) => row.name) });
  }
  return facts;
}

export function bestEngagement(catalogue: Catalogue): EngagementRow | undefined {
  return engagement(catalogue)
    .filter((row) => typeof row.rate === "number")
    .sort((a, b) => (b.rate as number) - (a.rate as number))[0];
}

export function greeting(now: Date = new Date()): string {
  const hour = now.getHours();
  return hour < 5 || hour >= 18 ? "Bonsoir" : "Bonjour";
}
