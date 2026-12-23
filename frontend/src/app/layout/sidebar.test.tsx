import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { renderRoute } from "@/test/render";
import { SIDEBAR_STORAGE_KEY } from "./layout-config";

describe("sidebar", () => {
  it("collapses to icons and remembers it", async () => {
    const user = userEvent.setup();
    renderRoute("/app");
    const sidebar = await screen.findByRole("complementary", { name: "Barre latérale" });
    const toggle = within(sidebar).getByRole("button", { name: "Replier la barre latérale" });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(within(sidebar).getByText("Ma boutique")).not.toHaveClass("sr-only");

    await user.click(toggle);
    expect(sidebar).toHaveAttribute("data-collapsed", "true");
    expect(within(sidebar).getByRole("button", { name: "Déplier la barre latérale" })).toHaveAttribute("aria-expanded", "false");
    expect(within(sidebar).getByText("Ma boutique")).toHaveClass("sr-only"); // still announced
    expect(window.localStorage.getItem(SIDEBAR_STORAGE_KEY)).toBe("1");
  });

  it("starts collapsed when it was collapsed before", async () => {
    window.localStorage.setItem(SIDEBAR_STORAGE_KEY, "1");
    renderRoute("/app");
    const sidebar = await screen.findByRole("complementary", { name: "Barre latérale" });
    expect(sidebar).toHaveAttribute("data-collapsed", "true");
  });

  it("opens the mobile drawer and closes it after navigating", async () => {
    const user = userEvent.setup();
    const { router } = renderRoute("/app");
    const banner = await screen.findByRole("banner");
    await user.click(within(banner).getByRole("button", { name: "Ouvrir le menu" }));
    const drawer = await screen.findByRole("dialog");
    await user.click(within(drawer).getByRole("link", { name: /Strategy Lab/ }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/app/strategy"));
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
