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

beforeEach(() => {
  mocked.fetchBusinessOptions.mockResolvedValue(clone(fixtures.options));
  mocked.fetchBusinessProfile.mockResolvedValue(clone(fixtures.profileSaved));
  mocked.fetchBusinessChannels.mockResolvedValue(clone(fixtures.channels));
  mocked.fetchBusinessCatalogue.mockResolvedValue(clone(fixtures.catalogueSaved));
});

const profileForm = () => screen.findByRole("form", { name: "Profil de la boutique" });

describe("Ma boutique · profile", () => {
  it("loads and displays the saved profile and its recommended channels", async () => {
    renderRoute("/app/business");
    expect(await screen.findByText("Chargement des informations de la boutique…")).toBeInTheDocument();
    await profileForm();
    expect(screen.getByLabelText("Nom de la boutique")).toHaveValue("Boutique Amal");
    expect(screen.getByLabelText(/^Ville/)).toHaveValue("Berkane");
    expect(screen.getByLabelText(/^Type d'activité/)).toHaveValue("fashion");
    expect(screen.getByLabelText("Budget marketing disponible (MAD)")).toHaveValue("500");
    expect(screen.getByLabelText("Temps disponible par semaine (minutes)")).toHaveValue("120");
    expect(screen.getByRole("checkbox", { name: "Augmenter les ventes" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Améliorer l'engagement Instagram" })).not.toBeChecked();
    expect(screen.getByRole("slider", { name: "Augmenter les ventes" })).toHaveValue("8");
    expect(screen.getByRole("slider", { name: "Déstocker" })).toHaveValue("5");
    expect(screen.getByRole("checkbox", { name: "Instagram" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "Oui" , checked: true })).toBeInTheDocument();
    expect(screen.getByText("Profil enregistré")).toBeInTheDocument();
    expect(screen.getByText(/secteur, description, clientèle visée/)).toBeInTheDocument();
    const first = fixtures.channels.channels[0]!;
    expect(await screen.findByRole("heading", { name: first.name })).toBeInTheDocument();
    expect(screen.getAllByText(first.level_label).length).toBeGreaterThan(0);
  });

  it("starts from an empty form when nothing is saved: no value is filled in for the merchant", async () => {
    mocked.fetchBusinessProfile.mockResolvedValue(clone(fixtures.profileNotSaved));
    renderRoute("/app/business");
    await profileForm();
    expect(screen.getByText("Aucun profil enregistré")).toBeInTheDocument();
    expect(screen.getByLabelText("Nom de la boutique")).toHaveValue("");
    expect(screen.getByLabelText("Budget marketing disponible (MAD)")).toHaveValue("");
    expect(screen.getByLabelText("Temps disponible par semaine (minutes)")).toHaveValue("");
    for (const objective of fixtures.options.objectives) {
      expect(screen.getByRole("checkbox", { name: objective.label })).not.toBeChecked();
    }
    expect(screen.getByText(/les canaux recommandés sont calculés/)).toBeInTheDocument();
    expect(mocked.fetchBusinessChannels).not.toHaveBeenCalled();
  });

  it("checks the form before sending and sends nothing while it is incomplete", async () => {
    const user = userEvent.setup();
    mocked.fetchBusinessProfile.mockResolvedValue(clone(fixtures.profileNotSaved));
    renderRoute("/app/business");
    await profileForm();
    await user.click(screen.getByRole("button", { name: "Enregistrer le profil" }));
    expect(await screen.findByText("Le nom de la boutique est obligatoire.")).toBeInTheDocument();
    expect(screen.getByText("Sélectionnez au moins un objectif.")).toBeInTheDocument();
    expect(screen.getByText("Indiquez votre budget (0 si vous n'avez pas de budget).")).toBeInTheDocument();
    expect(screen.getByLabelText("Nom de la boutique")).toHaveAttribute("aria-invalid", "true");
    await user.type(screen.getByLabelText("Temps disponible par semaine (minutes)"), "12,5");
    await user.click(screen.getByRole("button", { name: "Enregistrer le profil" }));
    expect(await screen.findByText(/nombre entier de minutes/)).toBeInTheDocument();
    expect(mocked.saveBusinessProfile).not.toHaveBeenCalled();
  });

  it("saves the edited profile with the exact API body, then refreshes it", async () => {
    const user = userEvent.setup();
    const updated = clone(fixtures.profileSaved);
    updated.profile = { ...updated.profile!, city: "Oujda", available_channels: null };
    mocked.saveBusinessProfile.mockResolvedValue(updated);
    renderRoute("/app/business");
    await profileForm();
    await screen.findByRole("heading", { name: fixtures.channels.channels[0]!.name });
    const city = screen.getByLabelText(/^Ville/);
    await user.clear(city);
    await user.type(city, "  Oujda ");
    await user.click(screen.getByRole("checkbox", { name: "Instagram" }));
    await user.click(screen.getByRole("checkbox", { name: "WhatsApp Business" }));
    expect(screen.getByText("Modifications non enregistrées.")).toBeInTheDocument();

    mocked.fetchBusinessProfile.mockResolvedValue(updated);
    await user.click(screen.getByRole("button", { name: "Enregistrer le profil" }));
    await waitFor(() => expect(mocked.saveBusinessProfile).toHaveBeenCalledTimes(1));
    expect(mocked.saveBusinessProfile.mock.calls[0]![0]).toEqual({
      business_name: "Boutique Amal",
      city: "Oujda",
      business_type: "fashion",
      sector: null,
      description: null,
      preferred_language: "fr",
      objectives: ["increase_sales", "clear_stock"],
      objective_weights: { increase_sales: 8, clear_stock: 5 },
      budget_mad: 500,
      available_minutes: 120,
      available_channels: null, // nothing selected and "no channel" unticked: not provided
      target_customers: null,
      target_customers_basis: "assumption",
      has_physical_store: true,
      has_customer_contacts: null,
    });
    expect(await screen.findByText("Profil enregistré.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Enregistrer le profil" })).toBeDisabled();
    await waitFor(() => expect(mocked.fetchBusinessChannels.mock.calls.length).toBeGreaterThanOrEqual(2));
    expect(mocked.fetchBusinessProfile.mock.calls.length).toBeGreaterThanOrEqual(2);
    expect(screen.getByLabelText(/^Ville/)).toHaveValue("Oujda");
  });

  it("sends an empty list when the merchant uses no channel", async () => {
    const user = userEvent.setup();
    mocked.saveBusinessProfile.mockResolvedValue(clone(fixtures.profileSaved));
    renderRoute("/app/business");
    await profileForm();
    await user.click(screen.getByRole("checkbox", { name: "Je n'utilise aucun canal marketing pour le moment" }));
    expect(screen.getByRole("checkbox", { name: "Instagram" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Enregistrer le profil" }));
    await waitFor(() => expect(mocked.saveBusinessProfile).toHaveBeenCalled());
    expect(mocked.saveBusinessProfile.mock.calls[0]![0].available_channels).toEqual([]);
  });

  it("shows the backend's validation message on the field it names", async () => {
    const user = userEvent.setup();
    mocked.saveBusinessProfile.mockRejectedValue(
      new ApiError("invalid_input", "L'importance des objectifs n'est pas valide.", { field: "objective_weights", status: 422 }),
    );
    renderRoute("/app/business");
    await profileForm();
    await user.type(screen.getByLabelText(/^Secteur/), "Sacs");
    await user.click(screen.getByRole("button", { name: "Enregistrer le profil" }));
    const messages = await screen.findAllByText("L'importance des objectifs n'est pas valide.");
    expect(messages.length).toBeGreaterThanOrEqual(2); // under the importance sliders and in the save bar
    expect(screen.queryByText("Profil enregistré.")).toBeNull();
    expect(screen.getByLabelText(/^Secteur/)).toHaveValue("Sacs"); // nothing lost
  });

  it("reports an unreachable API and loads again on retry", async () => {
    const user = userEvent.setup();
    mocked.fetchBusinessProfile.mockRejectedValueOnce(
      new ApiError("network_error", "Le service ShopPilot est injoignable. Vérifiez que l'API locale est démarrée."),
    );
    renderRoute("/app/business");
    expect(await screen.findByText("Les informations de la boutique n'ont pas pu être chargées.")).toBeInTheDocument();
    expect(screen.getByText(/Vérifiez que l'API locale est démarrée/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Réessayer" }));
    expect(await profileForm()).toBeInTheDocument();
  });

  it("reports a save that fails because the API is unreachable", async () => {
    const user = userEvent.setup();
    mocked.saveBusinessProfile.mockRejectedValue(new ApiError("network_error", "Le service ShopPilot est injoignable."));
    renderRoute("/app/business");
    await profileForm();
    await user.type(screen.getByLabelText(/^Secteur/), "Sacs");
    await user.click(screen.getByRole("button", { name: "Enregistrer le profil" }));
    expect(await screen.findByText("Le service ShopPilot est injoignable.")).toBeInTheDocument();
    expect(screen.getByText("Le service ShopPilot est injoignable.").closest("form")).not.toBeNull();
  });

  it("explains an unreadable saved profile", async () => {
    mocked.fetchBusinessProfile.mockResolvedValue({
      ...clone(fixtures.profileNotSaved),
      state: "unreadable",
      message: "Le profil enregistré est illisible et n'a pas été utilisé. Vérifiez les informations, puis enregistrez-les.",
    });
    renderRoute("/app/business");
    await profileForm();
    expect(screen.getByText("Profil enregistré illisible")).toBeInTheDocument();
    expect(screen.getByLabelText("Nom de la boutique")).toHaveValue("");
  });

  it("organises the page in the four agreed sections", async () => {
    renderRoute("/app/business");
    await profileForm();
    const nav = screen.getByRole("navigation", { name: "Sections de la page" });
    expect(within(nav).getAllByRole("link").map((link) => link.textContent)).toEqual([
      "1Informations générales",
      "2Activité et clientèle",
      "3Objectifs et canaux",
      "4Catalogue",
    ]);
    for (const title of ["Informations générales", "Activité et clientèle", "Objectifs et canaux marketing", "Catalogue de produits"]) {
      expect(screen.getByRole("heading", { level: 2, name: title })).toBeInTheDocument();
    }
  });
});
