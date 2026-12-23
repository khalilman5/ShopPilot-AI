import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { renderRoute } from "@/test/render";
import { THEME_STORAGE_KEY } from "./theme";

describe("theme", () => {
  it("switches between light and dark and remembers the choice", async () => {
    const user = userEvent.setup();
    renderRoute("/");
    const toLight = () => screen.findAllByRole("button", { name: "Activer le thème clair" });
    expect(document.documentElement).not.toHaveClass("dark");
    await user.click((await screen.findAllByRole("button", { name: "Activer le thème sombre" }))[0]!);
    expect(document.documentElement).toHaveClass("dark");
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
    await user.click((await toLight())[0]!);
    expect(document.documentElement).not.toHaveClass("dark");
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
  });

  it("starts from the saved theme", async () => {
    window.localStorage.setItem(THEME_STORAGE_KEY, "dark");
    renderRoute("/app");
    await screen.findByRole("heading", { level: 1, name: "Dashboard" });
    expect(document.documentElement).toHaveClass("dark");
  });

  it("can follow the system again from the settings", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem(THEME_STORAGE_KEY, "dark");
    renderRoute("/app/settings");
    await user.click(await screen.findByRole("radio", { name: "Système" }));
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBeNull();
    expect(screen.getByRole("radio", { name: "Système" })).toHaveAttribute("aria-checked", "true");
    expect(document.documentElement).not.toHaveClass("dark"); // the test system prefers light
  });
});
