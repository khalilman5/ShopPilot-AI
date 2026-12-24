import { describe, expect, it } from "vitest";

import { clone, fixtures } from "@/test/fixtures";
import { bestEngagement, engagement, greeting, kpis, leaders, priceComparison, stockDistribution } from "./dashboard-model";

// Real answer of GET /api/dashboard/summary: lip gloss (96 MAD, stock 166, 300/55/20/15)
// and Produit concealer (no price, stock 0, no Instagram statistics).
const catalogue = () => clone(fixtures.dashboard).catalogue!;

describe("dashboard figures come only from the saved catalogue", () => {
  it("computes the key metrics without inventing values", () => {
    expect(kpis(catalogue())).toEqual({
      products: 2, totalStock: 166, stockKnown: 2,
      averagePrice: null, priceKnown: 1, // One known price: no average
      views: 300, interactions: 90, statsKnown: 1,
    });
  });

  it("averages saved prices only when at least two are known", () => {
    const data = catalogue();
    data.products[1] = { ...data.products[1]!, price: 104 };
    expect(kpis(data).averagePrice).toBe(100);
  });

  it("builds chart data from saved values only", () => {
    expect(stockDistribution(catalogue())).toEqual([
      { name: "lip gloss", stock: 166, share: 1 },
      { name: "Produit concealer", stock: 0, share: 0 },
    ]);
    expect(priceComparison(catalogue())).toEqual([{ name: "lip gloss", price: 96 }]);
    expect(engagement(catalogue())).toEqual([
      { name: "lip gloss", views: 300, likes: 55, comments: 20, shares: 15, rate: 30 },
    ]);
    expect(bestEngagement(catalogue())?.name).toBe("lip gloss");
  });

  it("states leaders only when there is something to compare", () => {
    expect(leaders(catalogue())).toEqual([
      { label: "Le plus grand stock", unit: "unités", value: 166, names: ["lip gloss"] },
    ]);
    const empty = clone(fixtures.dashboardEmpty).catalogue!;
    expect(leaders(empty)).toEqual([]);
    expect(kpis(empty)).toMatchObject({ products: 0, totalStock: null, averagePrice: null, views: null, interactions: null });
  });

  it("greets by the time of day", () => {
    expect(greeting(new Date(2026, 11, 23, 9))).toBe("Bonjour");
    expect(greeting(new Date(2026, 11, 23, 21))).toBe("Bonsoir");
  });
});
