import { expect, test } from "@playwright/test";

// Prepared for later phases (not part of npm run test). Run: npm run test:e2e
test("landing page and application shell", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Votre copilote intelligent pour développer votre activité.",
  );
  await page.getByRole("link", { name: /Découvrir ShopPilot/ }).first().click();
  await expect(page.getByRole("heading", { level: 1, name: "Dashboard" })).toBeVisible();
  for (const [path, title] of [
    ["/app/business", "Ma boutique"],
    ["/app/strategy", "Strategy Lab"],
    ["/app/copilot", "Marketing Copilot"],
    ["/app/settings", "Paramètres"],
  ] as const) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
  }
  expect(errors).toEqual([]);
});
