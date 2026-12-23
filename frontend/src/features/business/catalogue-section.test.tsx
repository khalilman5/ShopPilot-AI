import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api/business";
import { ApiError } from "@/api/errors";
import { clone, fixtures } from "@/test/fixtures";
import { renderRoute } from "@/test/render";

vi.mock("@/api/business", () => ({
  fetchBusinessOptions: vi.fn(),
  fetchBusinessProfile: vi.fn(),
  saveBusinessProfile: vi.fn(),
  fetchBusinessChannels: vi.fn(),
  fetchBusinessCatalogue: vi.fn(),
  saveBusinessCatalogue: vi.fn(),
}));

const mocked = vi.mocked(api);
const A = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const B = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";

beforeEach(() => {
  mocked.fetchBusinessOptions.mockResolvedValue(clone(fixtures.options));
  mocked.fetchBusinessProfile.mockResolvedValue(clone(fixtures.profileSaved));
  mocked.fetchBusinessChannels.mockResolvedValue(clone(fixtures.channels));
  mocked.fetchBusinessCatalogue.mockResolvedValue(clone(fixtures.catalogueSaved));
});

const catalogue = async () => {
  const heading = await screen.findByRole("heading", { level: 2, name: "Catalogue de produits" });
  return heading.closest("section")!;
};

describe("Ma boutique · catalogue", () => {
  it("shows a loading state, then the products of the week from the API", async () => {
    let resolve: (value: typeof fixtures.catalogueSaved) => void = () => undefined;
    mocked.fetchBusinessCatalogue.mockReturnValue(new Promise((done) => (resolve = done)));
    renderRoute("/app/business");
    const section = await catalogue();
    expect(within(section).getByText("Chargement du catalogue…")).toBeInTheDocument();
    resolve(clone(fixtures.catalogueSaved));
    expect(await within(section).findByText("2 produits pour la semaine du 16 juin 2018")).toBeInTheDocument();
    expect(mocked.fetchBusinessCatalogue).toHaveBeenCalledWith("2018-06-16");
    expect(within(section).getByLabelText(`Nom du produit ${A.slice(0, 8)}…`)).toHaveValue("Sac rose");
    expect(within(section).getByLabelText("Stock de Sac rose")).toHaveValue("6");
    expect(within(section).getByLabelText("Prix (MAD) de Sac rose")).toHaveValue("180");
    expect(within(section).getByLabelText("Stock de Sac noir")).toHaveValue("0"); // confirmed stock-out
    expect(within(section).getByText("10 %")).toBeInTheDocument(); // engagement computed by the backend
  });

  it("labels the simulation and never shows a simulated price", async () => {
    mocked.fetchBusinessCatalogue.mockResolvedValue(clone(fixtures.catalogueEmptyDb));
    renderRoute("/app/business");
    const section = await catalogue();
    expect(await within(section).findByText("Liste de produits issue d'une simulation")).toBeInTheDocument();
    expect(within(section).getByText(/aucun prix de la simulation n'est affiché ni repris/)).toBeInTheDocument();
    // The test simulation has Olist prices of 100 and 200: none of them appears.
    for (const input of within(section).getAllByLabelText(/^Prix \(MAD\) de/)) expect(input).toHaveValue("");
    expect(within(section).getAllByText("À compléter")).toHaveLength(2);
  });

  it("sends only the changed rows, with empty cells as null, then refreshes", async () => {
    const user = userEvent.setup();
    const saved = clone(fixtures.catalogueSaved);
    saved.products[1] = { ...saved.products[1]!, stock_quantity: 3 };
    mocked.saveBusinessCatalogue.mockResolvedValue(saved);
    renderRoute("/app/business");
    const section = await catalogue();
    const stock = await within(section).findByLabelText("Stock de Sac noir");
    await user.clear(stock);
    await user.type(stock, "3");
    expect(within(section).getByText("1 produit modifié, non enregistré.")).toBeInTheDocument();
    mocked.fetchBusinessCatalogue.mockResolvedValue(saved);
    await user.click(within(section).getByRole("button", { name: "Enregistrer le catalogue" }));
    await waitFor(() => expect(mocked.saveBusinessCatalogue).toHaveBeenCalledTimes(1));
    expect(mocked.saveBusinessCatalogue.mock.calls[0]![0]).toEqual({
      simulation_week: "2018-06-16",
      rows: [
        {
          product_id: B,
          name: "Sac noir",
          stock_quantity: 3,
          price: null,
          instagram_views: null,
          instagram_likes: null,
          instagram_comments: null,
          instagram_shares: null,
        },
      ],
    });
    expect(await within(section).findByText("Catalogue enregistré.")).toBeInTheDocument();
    expect(within(section).getByLabelText("Stock de Sac noir")).toHaveValue("3");
    await waitFor(() => expect(mocked.fetchBusinessCatalogue.mock.calls.length).toBeGreaterThanOrEqual(2));
  });

  it("blocks a cell that is not a valid number before sending", async () => {
    const user = userEvent.setup();
    renderRoute("/app/business");
    const section = await catalogue();
    const stock = await within(section).findByLabelText("Stock de Sac rose");
    await user.clear(stock);
    await user.type(stock, "1,5");
    expect(within(section).getByText("Nombre entier.")).toBeInTheDocument();
    expect(within(section).getByRole("button", { name: "Enregistrer le catalogue" })).toBeDisabled();
    await user.clear(stock);
    await user.type(stock, "-2");
    expect(within(section).getByText("Nombre positif ou nul.")).toBeInTheDocument();
    expect(mocked.saveBusinessCatalogue).not.toHaveBeenCalled();
  });

  it("shows the backend's refusal on the product it concerns, and keeps the edits", async () => {
    const user = userEvent.setup();
    mocked.saveBusinessCatalogue.mockRejectedValue(
      new ApiError("invalid_input", "Sac rose : le total des likes, commentaires et partages dépasse le nombre de vues. Vérifiez les statistiques Instagram.", {
        field: "rows.0",
        status: 422,
      }),
    );
    renderRoute("/app/business");
    const section = await catalogue();
    const likes = await within(section).findByLabelText("J'aime de Sac rose");
    await user.clear(likes);
    await user.type(likes, "5000");
    await user.click(within(section).getByRole("button", { name: "Enregistrer le catalogue" }));
    const alerts = await within(section).findAllByText(/dépasse le nombre de vues/);
    expect(alerts.length).toBeGreaterThanOrEqual(1);
    expect(within(section).getByLabelText("J'aime de Sac rose")).toHaveValue("5000");
    expect(within(section).queryByText("Catalogue enregistré.")).toBeNull();
  });

  it("reports an unavailable simulation and retries on request", async () => {
    const user = userEvent.setup();
    mocked.fetchBusinessCatalogue.mockRejectedValueOnce(
      new ApiError("simulation_unavailable", "La simulation des ventes est indisponible pour le moment.", { status: 503 }),
    );
    renderRoute("/app/business");
    const section = await catalogue();
    expect(await within(section).findByText("La simulation des ventes est indisponible pour le moment.")).toBeInTheDocument();
    await user.click(within(section).getByRole("button", { name: "Réessayer" }));
    expect(await within(section).findByLabelText("Stock de Sac rose")).toBeInTheDocument();
  });

  it("lists saved products without forecast sale apart, read-only", async () => {
    mocked.fetchBusinessCatalogue.mockResolvedValue(clone(fixtures.catalogueExcluded));
    renderRoute("/app/business");
    const section = await catalogue();
    expect(await within(section).findByText("1 produit enregistré sans vente prévue cette semaine")).toBeInTheDocument();
    expect(within(section).queryByLabelText("Stock de Sac noir")).toBeNull();
  });

  it("has an empty state and loads another simulated week", async () => {
    const user = userEvent.setup();
    mocked.fetchBusinessCatalogue.mockResolvedValue({ ...clone(fixtures.catalogueSaved), products: [], excluded: [] });
    renderRoute("/app/business");
    const section = await catalogue();
    expect(await within(section).findByText("Aucun produit pour cette semaine")).toBeInTheDocument();
    await user.selectOptions(within(section).getByLabelText("Semaine simulée"), "2018-06-23");
    await waitFor(() => expect(mocked.fetchBusinessCatalogue).toHaveBeenCalledWith("2018-06-23"));
  });
});
