import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import * as auth from "@/api/auth";
import { PRODUCT_MODULES } from "@/app/modules";
import { renderRoute } from "@/test/render";

const authApi = vi.mocked(auth);

describe("Landing Page", () => {
  it("shows the hero with the approved wording and calls to action", async () => {
    renderRoute("/");
    expect(
      await screen.findByRole("heading", { level: 1, name: "Votre copilote intelligent pour développer votre activité." }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "ShopPilot AI vous accompagne dans la compréhension de votre boutique, la construction de stratégies marketing et l'amélioration de vos campagnes grâce à l'intelligence artificielle.",
      ),
    ).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Découvrir ShopPilot/ })[0]).toHaveAttribute("href", "/app");
    expect(screen.getByRole("link", { name: "Explorer les fonctionnalités" })).toHaveAttribute("href", "#fonctionnalites");
    for (const label of ["Accueil", "Fonctionnalités", "Comment ça marche", "À propos"]) {
      expect(within(screen.getByRole("navigation", { name: "Navigation principale" })).getByRole("link", { name: label })).toBeInTheDocument();
    }
  });

  it("presents the six modules and tells available ones from those in development", async () => {
    renderRoute("/");
    const list = (await screen.findByRole("heading", { name: "Six modules pour piloter votre marketing" }))
      .closest("section")!
      .querySelector("ul")!;
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(6);
    PRODUCT_MODULES.forEach((module, index) => {
      const item = items[index]!;
      expect(within(item).getByRole("heading", { name: module.title })).toBeInTheDocument();
      expect(within(item).getByText(module.status === "available" ? "Disponible" : "En développement")).toBeInTheDocument();
    });
    expect(PRODUCT_MODULES.filter((m) => m.status === "available").map((m) => m.title)).toEqual([
      "Business Management",
      "Marketing Copilot",
      "Strategy Lab",
      "Creative Studio",
      "ML + XAI",
    ]);
  });

  it("presents the six steps of the journey", async () => {
    renderRoute("/");
    const section = (await screen.findByRole("heading", { name: "De votre boutique à une campagne mesurée" })).closest("section")!;
    expect(within(section).getAllByRole("listitem")).toHaveLength(6);
  });

  // F2: accounts exist. The buttons lead to the real login and registration pages.
  it("leads to the real login and registration pages", async () => {
    const user = userEvent.setup();
    authApi.fetchCurrentUser.mockResolvedValue(null);
    const { router } = renderRoute("/");
    await user.click((await screen.findAllByRole("link", { name: "Se connecter" }))[0]!);
    expect(await screen.findByRole("heading", { level: 1, name: "Connexion" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/connexion");
    await router.navigate("/");
    await user.click((await screen.findAllByRole("link", { name: "Commencer gratuitement" }))[0]!);
    expect(await screen.findByRole("heading", { level: 1, name: "Créer un compte" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/inscription");
    expect(screen.queryByText("Bientôt disponible")).toBeNull();
  });

  it("shows no invented metric, testimonial or customer claim", async () => {
    renderRoute("/");
    await screen.findByRole("heading", { level: 1 });
    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(/\d\s?%/);
    expect(text).not.toMatch(/\d+\s?(k|K|M)\b/);
    expect(text).not.toMatch(/\d[\d\s.,]*\s?(MAD|DH|€|\$|clients|utilisateurs|boutiques)/i);
    expect(text).not.toMatch(/témoignage|ils nous font confiance|note moyenne/i);
    // The only figures are the step numbers 1 to 6, the J1-J7 labels and the copyright year.
    const numbers = (text.match(/\d+/g) ?? []).map(Number);
    expect(numbers.every((n) => n <= 7 || n === new Date().getFullYear())).toBe(true);
  });
});
