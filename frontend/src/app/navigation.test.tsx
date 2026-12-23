import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { NAV_ITEMS } from "@/app/modules";
import { renderRoute } from "@/test/render";

const ORDER = ["Dashboard", "Ma boutique", "Marketing Copilot", "Strategy Lab", "Creative Studio", "ML + XAI", "Learning Loop", "Paramètres"];

describe("application shell", () => {
  it("lists the eight modules in the agreed order", async () => {
    renderRoute("/app");
    const nav = (await screen.findAllByRole("navigation", { name: "Navigation de l'application" }))[0]!;
    const labels = within(nav).getAllByRole("link").map((link) => link.textContent?.replace("À venir", "").trim());
    expect(labels).toEqual(ORDER);
    expect(NAV_ITEMS.map((item) => item.label)).toEqual(ORDER);
  });

  it.each(NAV_ITEMS.map((item) => [item.path, item.label, item.status] as const))(
    "%s shows its page, title and active entry",
    async (path, label, status) => {
      renderRoute(path);
      expect(await screen.findByRole("heading", { level: 1, name: label })).toBeInTheDocument();
      expect(within(screen.getByRole("navigation", { name: "Fil d'Ariane" })).getByText(label)).toHaveAttribute("aria-current", "page");
      const nav = screen.getAllByRole("navigation", { name: "Navigation de l'application" })[0]!;
      const active = within(nav).getAllByRole("link").filter((link) => link.getAttribute("aria-current") === "page");
      expect(active.map((link) => link.textContent?.replace("À venir", "").trim())).toEqual([label]);
      if (status === "soon") {
        const main = screen.getByRole("main");
        expect(within(main).getAllByText("À venir").length).toBeGreaterThan(0);
        expect(within(main).queryAllByRole("button")).toHaveLength(0);
        expect(main.querySelector("input, textarea, select, form")).toBeNull();
      }
    },
  );

  it("navigates between pages from the sidebar", async () => {
    const user = userEvent.setup();
    const { router } = renderRoute("/app");
    const nav = (await screen.findAllByRole("navigation", { name: "Navigation de l'application" }))[0]!;
    await user.click(within(nav).getByRole("link", { name: /Strategy Lab/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Strategy Lab" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/app/strategy");
  });

  // F1: accounts exist now. The top bar shows the account given by GET /api/auth/me, nothing invented.
  it("shows the connected account from the backend, not a demo identity", async () => {
    renderRoute("/app");
    expect((await screen.findAllByText("Amal Bennani")).length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "Se déconnecter" })).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/Démo locale/);
  });

  it("has a not-found page", async () => {
    renderRoute("/app/inconnu");
    expect(await screen.findByRole("heading", { name: "Page introuvable" })).toBeInTheDocument();
  });
});
