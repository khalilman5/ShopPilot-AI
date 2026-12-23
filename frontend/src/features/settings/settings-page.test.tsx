import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { fetchHealth } from "@/api/health";
import { renderRoute } from "@/test/render";

describe("settings", () => {
  it("shows the real state returned by GET /health", async () => {
    vi.mocked(fetchHealth).mockResolvedValue({
      status: "ok", service: "shoppilot-strategy", version: "0.1.0", database: "available",
      mode: "demo", llm: "not_configured", authentication: "not_implemented",
    });
    renderRoute("/app/settings");
    expect(await screen.findByText("Connecté")).toBeInTheDocument();
    expect(screen.getByText("Démonstration")).toBeInTheDocument();
    expect(screen.getByText("Non configuré")).toBeInTheDocument();
    expect(screen.getByText("API locale connectée")).toBeInTheDocument();
  });

  it("explains when the local API cannot be reached", async () => {
    renderRoute("/app/settings");
    expect(await screen.findByText("L'API locale est injoignable.")).toBeInTheDocument();
    expect(screen.getByText("API locale injoignable")).toBeInTheDocument();
    // F2: the account card shows the connected account (GET /api/auth/me), nothing invented.
    expect(screen.getByText("amal@example.ma")).toBeInTheDocument();
    expect(screen.getByText(/La modification du nom, de l'email ou du mot de passe n'est pas encore disponible/)).toBeInTheDocument();
  });
});
