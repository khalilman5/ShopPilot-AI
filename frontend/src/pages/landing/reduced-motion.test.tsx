import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { setReducedMotion } from "@/test/setup";
import { renderRoute } from "@/test/render";

describe("reduced motion", () => {
  it("removes the movement of the hero preview when reduced motion is requested", async () => {
    setReducedMotion(true);
    renderRoute("/");
    const preview = await screen.findByRole("img", { name: /Aperçu schématique/ });
    const moving = preview.closest(".will-change-transform") as HTMLElement;
    expect(moving).not.toBeNull();
    expect(moving.style.transform === "" || moving.style.transform === "none").toBe(true);
    expect(window.matchMedia("(prefers-reduced-motion: reduce)").matches).toBe(true);
  });
});
