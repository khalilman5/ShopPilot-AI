import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as businessApi from "@/api/business";
import { ApiError } from "@/api/errors";
import * as api from "@/api/strategy";
import { clone, fixtures } from "@/test/fixtures";
import { renderRoute } from "@/test/render";

vi.mock("@/api/strategy", () => ({ analyzeStrategy: vi.fn(), generateCampaign: vi.fn() }));
vi.mock("@/api/business", () => ({
  fetchBusinessOptions: vi.fn(),
  fetchBusinessProfile: vi.fn(),
  saveBusinessProfile: vi.fn(),
  fetchBusinessChannels: vi.fn(),
  fetchBusinessCatalogue: vi.fn(),
  saveBusinessCatalogue: vi.fn(),
}));

const mocked = vi.mocked(api);
const s = fixtures.strategy;
const envelopeError = (body: unknown, status: number) => {
  const error = (body as { error: { code: never; message: string; field: string | null } }).error;
  return new ApiError(error.code, error.message, { field: error.field, status });
};

beforeEach(() => {
  vi.mocked(businessApi).fetchBusinessOptions.mockResolvedValue(clone(fixtures.options));
  mocked.analyzeStrategy.mockResolvedValue(clone(s.analyze));
});

async function openAnalysis() {
  const user = userEvent.setup();
  renderRoute("/app/strategy");
  await user.click(await screen.findByRole("button", { name: "Lancer l'analyse" }));
  await screen.findByRole("tablist", { name: "Sections du Strategy Lab" });
  return user;
}

describe("Strategy Lab · analysis", () => {
  it("does not call the API before the merchant asks for the analysis", async () => {
    renderRoute("/app/strategy");
    expect(await screen.findByText("Prêt pour l'analyse")).toBeInTheDocument();
    expect(mocked.analyzeStrategy).not.toHaveBeenCalled();
  });

  it("shows a loading state, then the real diagnosis of the backend", async () => {
    let resolve!: (value: typeof s.analyze) => void;
    mocked.analyzeStrategy.mockReturnValue(new Promise((done) => (resolve = done)));
    const user = userEvent.setup();
    renderRoute("/app/strategy");
    await user.click(await screen.findByRole("button", { name: "Lancer l'analyse" }));
    expect(screen.getByRole("status", { name: "Analyse en cours" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Analyse en cours…" })).toBeDisabled();
    resolve(clone(s.analyze));

    expect(await screen.findByRole("heading", { name: "Produit recommandé : Sac rose" })).toBeInTheDocument();
    expect(mocked.analyzeStrategy).toHaveBeenCalledWith({ simulation_week: "2018-06-16", language: null, include_insights: false });
    const report = s.analyze.report!;
    // The index is the backend's per-product score, labelled as relative, not a global invented score.
    expect(screen.getAllByText("88,3").length).toBeGreaterThan(0);
    expect(screen.getByText("Indice relatif aux produits comparés, pas une probabilité de vente.")).toBeInTheDocument();
    expect(screen.getByText(/Recommandations possibles, avec des limites/)).toBeInTheDocument();
    for (const item of report.diagnosis.situation) expect(screen.getByText(item.statement)).toBeInTheDocument();
    for (const item of report.diagnosis.opportunities) expect(screen.getByText(item.statement)).toBeInTheDocument();
    for (const item of report.diagnosis.risks) expect(screen.getByText(item.statement)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Classement des produits" })).toBeInTheDocument();
    expect(screen.getByText("Sac noir")).toBeInTheDocument();
    expect(screen.getByText("Demande simulée")).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Détail du score de Sac rose" })).toBeInTheDocument();
  });

  it("sends the chosen week and language", async () => {
    const user = userEvent.setup();
    renderRoute("/app/strategy");
    await user.selectOptions(await screen.findByLabelText("Semaine simulée"), "2018-06-23");
    await user.selectOptions(screen.getByLabelText("Langue des textes"), "ary");
    await user.click(screen.getByRole("button", { name: "Lancer l'analyse" }));
    await waitFor(() =>
      expect(mocked.analyzeStrategy).toHaveBeenCalledWith({ simulation_week: "2018-06-23", language: "ary", include_insights: false }),
    );
  });

  it("asks for the profile when none is saved", async () => {
    mocked.analyzeStrategy.mockRejectedValue(envelopeError(s.analyzeProfileMissing, 409));
    renderRoute("/app/strategy");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Lancer l'analyse" }));
    expect(await screen.findByText("Aucun profil enregistré")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Aller à Ma boutique" })).toHaveAttribute("href", "/app/business");
  });

  it("shows a network error with a retry that calls the API again", async () => {
    mocked.analyzeStrategy.mockRejectedValueOnce(new ApiError("network_error", "Le service ShopPilot est injoignable."));
    const user = userEvent.setup();
    renderRoute("/app/strategy");
    await user.click(await screen.findByRole("button", { name: "Lancer l'analyse" }));
    expect(await screen.findByText("L'analyse n'a pas pu être réalisée")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Réessayer" }));
    expect(await screen.findByRole("heading", { name: "Produit recommandé : Sac rose" })).toBeInTheDocument();
    expect(mocked.analyzeStrategy).toHaveBeenCalledTimes(2);
  });

  it("explains an empty catalogue and does not offer a campaign", async () => {
    mocked.analyzeStrategy.mockResolvedValue(clone(s.analyzeNoProducts));
    const user = await openAnalysis();
    expect(screen.getByText("Catalogue vide")).toBeInTheDocument();
    expect(screen.getByText(/Informations insuffisantes/)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: /Canaux/ }));
    expect(screen.getByText("Aucune analyse de canal")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: /Campagne/ }));
    expect(screen.getByRole("button", { name: "Générer la campagne" })).toBeDisabled();
    expect(screen.getByText(/Ajoutez au moins un produit/)).toBeInTheDocument();
  });
});

describe("Strategy Lab · channels and recommendations", () => {
  it("lists the backend's channels with their reasons, limits and conditions", async () => {
    const user = await openAnalysis();
    await user.click(screen.getByRole("tab", { name: /Canaux/ }));
    const channels = s.analyze.report!.brief!.channels;
    for (const channel of channels) expect(screen.getByRole("heading", { name: channel.name })).toBeInTheDocument();
    const instagram = channels.find((item) => item.channel_id === "instagram")!;
    const card = screen.getByRole("heading", { name: "Instagram" }).closest("div.flex-col") as HTMLElement;
    for (const reason of instagram.reasons) expect(within(card).getByText(reason)).toBeInTheDocument();
    for (const limit of instagram.limitations) expect(within(card).getByText(limit)).toBeInTheDocument();
    expect(within(card).getByText(instagram.feasibility_detail)).toBeInTheDocument();
    expect(screen.getAllByText("Utilisé par la campagne").length).toBe(1);
  });

  it("shows KPIs, review conditions and the 0 MAD campaign budget", async () => {
    const user = await openAnalysis();
    await user.click(screen.getByRole("tab", { name: "Recommandations" }));
    const plan = s.analyze.report!.plan!;
    for (const kpi of plan.kpis) expect(screen.getByText(kpi.name)).toBeInTheDocument();
    for (const item of plan.review_conditions) expect(screen.getByText(item.trigger)).toBeInTheDocument();
    expect(screen.getByText("0 MAD")).toBeInTheDocument();
    expect(screen.getByText("Générer les explications")).toBeInTheDocument();
  });

  it("requests the AI explanations on demand and shows the prioritized actions", async () => {
    const user = await openAnalysis();
    mocked.analyzeStrategy.mockResolvedValue(clone(s.analyzeInsights));
    await user.click(screen.getByRole("tab", { name: "Recommandations" }));
    await user.click(screen.getByRole("button", { name: "Générer les explications" }));
    expect(await screen.findByRole("heading", { name: "Recommandations expliquées" })).toBeInTheDocument();
    expect(mocked.analyzeStrategy).toHaveBeenLastCalledWith({ simulation_week: "2018-06-16", language: null, include_insights: true });
    const insights = s.analyzeInsights.insights!.insights!;
    for (const action of insights.actions) {
      expect(screen.getByText(action.action)).toBeInTheDocument();
      expect(screen.getByText(action.reason)).toBeInTheDocument();
    }
  });

  it("says plainly when the AI explanations are disabled", async () => {
    mocked.analyzeStrategy.mockResolvedValue(clone(s.analyzeInsightsDisabled));
    const user = await openAnalysis();
    await user.click(screen.getByRole("tab", { name: "Recommandations" }));
    expect(screen.getByText("Explications par IA non activées.")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Recommandations expliquées" })).not.toBeInTheDocument();
  });
});

describe("Strategy Lab · campaign and 7-day plan", () => {
  it("explains that the plan only exists after generation", async () => {
    const user = await openAnalysis();
    await user.click(screen.getByRole("tab", { name: /Campagne/ }));
    expect(screen.getByText(/Le plan de 7 jours apparaîtra ici après la génération/)).toBeInTheDocument();
    expect(mocked.generateCampaign).not.toHaveBeenCalled();
  });

  it("generates the campaign for the current analysis and shows the 7-day plan", async () => {
    let resolve!: (value: typeof s.campaignGenerated) => void;
    mocked.generateCampaign.mockReturnValue(new Promise((done) => (resolve = done)));
    const user = await openAnalysis();
    await user.click(screen.getByRole("tab", { name: /Campagne/ }));
    await user.click(screen.getByRole("button", { name: "Générer la campagne" }));
    expect(screen.getByText("Rédaction et vérification de la campagne…")).toBeInTheDocument();
    expect(mocked.generateCampaign).toHaveBeenCalledWith({
      simulation_week: "2018-06-16",
      language: null,
      expected_report_id: s.analyze.report!.report_id,
      use_insights: false,
      max_attempts: 1,
    });
    resolve(clone(s.campaignGenerated));

    const calendar = await screen.findByRole("list", { name: "Calendrier de la campagne" });
    const campaign = s.campaignGenerated.campaign!;
    const days = within(calendar).getAllByRole("listitem");
    expect(days).toHaveLength(7);
    for (const item of campaign.schedule) expect(within(days[item.day - 1]!).getByText(item.action)).toBeInTheDocument();
    expect(screen.getByText(campaign.key_message!)).toBeInTheDocument();
    expect(screen.getByText(/Temps total 240 min, coût 0 MAD/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Générer une autre version" })).toBeEnabled();
  });

  it("shows the quality issues of a rejected campaign", async () => {
    mocked.generateCampaign.mockResolvedValue(clone(s.campaignRejected));
    const user = await openAnalysis();
    await user.click(screen.getByRole("tab", { name: /Campagne/ }));
    await user.click(screen.getByRole("button", { name: "Générer la campagne" }));
    expect(await screen.findByText("Campagne refusée par les contrôles de qualité")).toBeInTheDocument();
    expect(screen.getByText(/mode de paiement non confirmé/)).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Calendrier de la campagne" })).not.toBeInTheDocument();
  });

  it("shows the backend's message when generation is not configured", async () => {
    mocked.generateCampaign.mockResolvedValue(clone(s.campaignUnavailable));
    const user = await openAnalysis();
    await user.click(screen.getByRole("tab", { name: /Campagne/ }));
    await user.click(screen.getByRole("button", { name: "Générer la campagne" }));
    expect(await screen.findByText("Génération indisponible")).toBeInTheDocument();
    expect(screen.getByText(s.campaignUnavailable.campaign!.message!)).toBeInTheDocument();
  });

  it("asks to rerun the analysis when it is outdated", async () => {
    mocked.generateCampaign.mockRejectedValue(envelopeError(s.campaignOutdated, 409));
    const user = await openAnalysis();
    await user.click(screen.getByRole("tab", { name: /Campagne/ }));
    await user.click(screen.getByRole("button", { name: "Générer la campagne" }));
    const alert = (await screen.findByText(/Vos données ont changé depuis cette analyse/)).closest("[role=alert]") as HTMLElement;
    await user.click(within(alert).getByRole("button", { name: "Relancer l'analyse" }));
    await waitFor(() => expect(mocked.analyzeStrategy).toHaveBeenCalledTimes(2));
  });

  it("offers a retry after a network error", async () => {
    mocked.generateCampaign
      .mockRejectedValueOnce(new ApiError("timeout", "Le service met trop de temps à répondre."))
      .mockResolvedValueOnce(clone(s.campaignGenerated));
    const user = await openAnalysis();
    await user.click(screen.getByRole("tab", { name: /Campagne/ }));
    await user.click(screen.getByRole("button", { name: "Générer la campagne" }));
    expect(await screen.findByText("Le service met trop de temps à répondre.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Réessayer" }));
    expect(await screen.findByRole("list", { name: "Calendrier de la campagne" })).toBeInTheDocument();
  });
});
