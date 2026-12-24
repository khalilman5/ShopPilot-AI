import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as dashboardApi from "@/api/dashboard";
import { ApiError } from "@/api/errors";
import { fetchHealth } from "@/api/health";
import { queryKeys } from "@/api/queries/keys";
import { clone, fixtures } from "@/test/fixtures";
import { renderRoute } from "@/test/render";
import { setReducedMotion } from "@/test/setup";

vi.mock("@/api/dashboard", () => ({ fetchDashboard: vi.fn() }));
const mocked = vi.mocked(dashboardApi);

const section = async (name: string) => screen.findByRole("region", { name });
/** Row text with French narrow no-break spaces ("100 %") written as plain spaces. */
const rowsOf = (table: HTMLElement) =>
  within(table).getAllByRole("row").map((row) => (row.textContent ?? "").replace(/[\u202f\u00a0]/g, " "));

beforeEach(() => {
  setReducedMotion(true); // Counters show their final value at once
  mocked.fetchDashboard.mockResolvedValue(clone(fixtures.dashboard));
});

describe("Dashboard", () => {
  it("greets the shop with its real profile", async () => {
    renderRoute("/app");
    expect(await screen.findByRole("heading", { level: 1, name: "Dashboard" })).toBeInTheDocument();
    const welcome = await screen.findByRole("region", { name: /Boutique Amal/ });
    expect(within(welcome).getByRole("heading", { level: 2 })).toHaveTextContent(/^(Bonjour|Bonsoir), Boutique Amal$/);
    expect(within(welcome).getByText("Berkane")).toBeInTheDocument();
    expect(within(welcome).getByText("À compléter : secteur, description, clientèle visée.")).toBeInTheDocument();
    expect(within(welcome).getByRole("link", { name: /Modifier dans Ma boutique/ })).toHaveAttribute("href", "/app/business");
  });

  it("shows key metrics computed from saved data, and an honest empty value", async () => {
    renderRoute("/app");
    const metrics = await section("Indicateurs clés");
    const card = (label: string) => within(metrics).getByText(label).closest("div.group") as HTMLElement;
    expect(within(card("Produits enregistrés")).getAllByText("2").length).toBeGreaterThan(0);
    expect(within(card("Stock total")).getAllByText("166 u.").length).toBeGreaterThan(0);
    expect(within(card("Stock total")).getByText(/1 en rupture/)).toBeInTheDocument();
    // Only one price is saved: no average is invented.
    expect(within(card("Prix moyen")).getByText("—")).toBeInTheDocument();
    expect(within(card("Prix moyen")).getByText("Un seul prix renseigné : pas de moyenne")).toBeInTheDocument();
    expect(within(card("Vues Instagram")).getAllByText("300").length).toBeGreaterThan(0);
    expect(within(card("Vues Instagram")).getByText(/90 interactions/)).toBeInTheDocument();
  });

  it("gives every chart its real data as an accessible table", async () => {
    renderRoute("/app");
    const analyses = await section("Analyses");
    const table = (caption: string) => within(analyses).getByRole("table", { name: caption });
    expect(rowsOf(table("Répartition du stock par produit")))
      .toEqual(["lip gloss166 unités (100 %)", "Produit concealer0 unités (0 %)"]);
    expect(rowsOf(table("Prix par produit"))).toEqual(["lip gloss96 MAD"]);
    expect(rowsOf(table("Statistiques Instagram par produit")))
      .toEqual(["ProduitVuesJ'aimeCommentairesPartagesTaux d'engagement", "lip gloss300552015" + "30 %"]);
    expect(within(analyses).getByText(/ne sont pas des ventes/)).toBeInTheDocument();
    await userEvent.setup().click(within(analyses).getByRole("button", { name: "Vues" }));
    expect(within(analyses).getByRole("button", { name: "Vues" })).toHaveAttribute("aria-pressed", "true");
  });

  it("lists the saved products and the facts read from them", async () => {
    renderRoute("/app");
    const products = await screen.findByRole("table", { name: "Produits enregistrés dans Ma boutique" });
    const rows = rowsOf(products);
    expect(rows[1]).toBe("lip gloss96 MAD166300552015" + "30 %");
    expect(rows[2]).toContain("Produit concealer");
    expect(rows[2]).toContain("Rupture");
    const insights = await section("Recommandations");
    expect(within(insights).getByText("Le plus grand stock")).toBeInTheDocument();
    expect(within(insights).getByText("Meilleur taux d'engagement")).toBeInTheDocument();
    expect(within(insights).getByText("1 conversation(s) avec le Copilot")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/chiffre d'affaires réalisé|ventes réalisées|taux de conversion/i);
  });

  it("shows the Strategy Agent's last analysis of the session, or says there is none", async () => {
    const { client } = renderRoute("/app");
    const insights = await section("Recommandations");
    expect(within(insights).getByText(/Aucune analyse dans cette session/)).toBeInTheDocument();
    expect(within(insights).getByText(/Gemini\) : configurée/)).toBeInTheDocument();
    client.setQueryData(queryKeys.strategy.analysis({ simulation_week: "2018-06-16", language: null, include_insights: false }),
      clone(fixtures.strategy.analyze));
    await userEvent.setup().click(screen.getByRole("button", { name: "Actualiser" }));
    expect(await within(insights).findByText("Produit recommandé")).toBeInTheDocument();
    expect(within(insights).getByText("Sac rose")).toBeInTheDocument();
  });

  it("links the quick actions to the modules", async () => {
    const user = userEvent.setup();
    const { router } = renderRoute("/app");
    const actions = await section("Accès rapides");
    expect(within(actions).getByRole("link", { name: /Ma boutique/ })).toHaveAttribute("href", "/app/business");
    expect(within(actions).getByRole("link", { name: /Marketing Copilot/ })).toHaveAttribute("href", "/app/copilot");
    await user.click(within(actions).getByRole("link", { name: /Strategy Lab/ }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/app/strategy"));
  });

  it("explains empty states for a new account", async () => {
    mocked.fetchDashboard.mockResolvedValue(clone(fixtures.dashboardEmpty));
    renderRoute("/app");
    expect(await screen.findByText(/Renseignez votre boutique dans Ma boutique/)).toBeInTheDocument();
    expect(screen.getByText("Aucun produit enregistré")).toBeInTheDocument();
    expect(screen.getByText("Aucun stock renseigné")).toBeInTheDocument();
    expect(screen.getByText("Aucune statistique Instagram enregistrée")).toBeInTheDocument();
    expect(screen.getByText(/Gemini\) : non configurée/)).toBeInTheDocument();
    expect(screen.getByText(/GEMINI_API_KEY dans backend\/.env/)).toBeInTheDocument();
    expect(screen.queryByRole("table", { name: "Produits enregistrés dans Ma boutique" })).toBeNull();
  });

  it("shows the backend error instead of figures", async () => {
    mocked.fetchDashboard.mockRejectedValue(new ApiError("network_error", "Le service ShopPilot est injoignable."));
    renderRoute("/app");
    expect(await screen.findByRole("alert")).toHaveTextContent("Le service ShopPilot est injoignable.");
    expect(screen.queryByRole("region", { name: "Indicateurs clés" })).toBeNull();
  });

  it("warns when accounts are not isolated", async () => {
    vi.mocked(fetchHealth).mockResolvedValue({ status: "ok", service: "shoppilot-strategy", version: "0.1.0",
      database: "available", mode: "main", llm: "configured", authentication: "disabled" });
    renderRoute("/app");
    expect(await screen.findByText("Comptes non isolés")).toBeInTheDocument();
  });
});
