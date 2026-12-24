// Marketing Copilot (Partie 2) : tests de l'intégration ShopPilot (profil Ma boutique, session,
// historique). Le code repris est celui de roumaissaeeljzr-pixel (feature/chatbot, b8861c0).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as businessApi from "@/api/business";
import { ApiError } from "@/api/errors";
import { clone, fixtures } from "@/test/fixtures";
import { renderRoute } from "@/test/render";
import * as copilotApi from "./api";

vi.mock("@/api/business", () => ({
  fetchBusinessOptions: vi.fn(),
  fetchBusinessProfile: vi.fn(),
  saveBusinessProfile: vi.fn(),
  fetchBusinessChannels: vi.fn(),
  fetchBusinessCatalogue: vi.fn(),
  saveBusinessCatalogue: vi.fn(),
}));
vi.mock("./api", () => ({
  api: { conversations: vi.fn(), createConversation: vi.fn(), messages: vi.fn(), sendMessage: vi.fn() },
}));

const business = vi.mocked(businessApi);
const api = vi.mocked(copilotApi.api);
const chat = { id: "c1", profile_id: "p", title: null, created_at: "2026-12-23T10:00:00Z", updated_at: "2026-12-23T10:00:00Z" };
const message = (id: number, role: "user" | "assistant", content: string) =>
  ({ id, role, content, created_at: "2026-12-23T10:01:00Z", sources: [] });

beforeEach(() => {
  business.fetchBusinessOptions.mockResolvedValue(clone(fixtures.options));
  business.fetchBusinessProfile.mockResolvedValue(clone(fixtures.profileSaved));
  api.conversations.mockResolvedValue([]);
  api.messages.mockResolvedValue([]);
  api.createConversation.mockResolvedValue(clone(chat));
});

describe("Marketing Copilot", () => {
  it("uses the Ma boutique profile and never shows the budget", async () => {
    renderRoute("/app/copilot");
    expect(await screen.findByRole("heading", { level: 1, name: "Marketing Copilot" })).toBeInTheDocument();
    const rail = await screen.findByRole("complementary", { name: "Détails de la conversation" });
    expect(within(rail).getByText("Boutique Amal")).toBeInTheDocument();
    expect(within(rail).getByText("Berkane")).toBeInTheDocument();
    expect(within(rail).getByText("Augmenter les ventes, Déstocker")).toBeInTheDocument();
    expect(within(rail).getByRole("link", { name: "Modifier dans Ma boutique" })).toHaveAttribute("href", "/app/business");
    expect(document.body.textContent).not.toMatch(/500|budget/i);
  });

  it("creates a conversation, sends in French and shows the answer", async () => {
    const user = userEvent.setup();
    api.sendMessage.mockResolvedValue({
      conversation: { ...chat, title: "Comment attirer des clients ?" },
      user: message(1, "user", "Comment attirer des clients ?"),
      assistant: message(2, "assistant", "Publiez vos **nouveautés** sur Instagram."),
    });
    renderRoute("/app/copilot");
    const box = await screen.findByRole("textbox", { name: "Écrire au copilote marketing" });
    await waitFor(() => expect(box).toBeEnabled());
    await user.type(box, "Comment attirer des clients ?{Enter}");
    expect(await screen.findByText("nouveautés")).toBeInTheDocument();
    expect(api.createConversation).toHaveBeenCalledTimes(1);
    expect(api.sendMessage).toHaveBeenCalledWith("c1", "Comment attirer des clients ?", "French");
    expect(screen.getAllByText("Comment attirer des clients ?").length).toBeGreaterThan(0);
  });

  it("reopens the saved history", async () => {
    api.conversations.mockResolvedValue([{ ...chat, title: "Soldes d'été" }]);
    api.messages.mockResolvedValue([message(1, "user", "Idées pour les soldes ?"), message(2, "assistant", "Une vitrine thématique.")]);
    renderRoute("/app/copilot");
    expect(await screen.findByText("Une vitrine thématique.")).toBeInTheDocument();
    expect(screen.getAllByText("Soldes d'été").length).toBeGreaterThan(0);
    expect(api.messages).toHaveBeenCalledWith("c1", expect.anything());
  });

  it("translates an Ollama failure and keeps the question", async () => {
    const user = userEvent.setup();
    api.sendMessage.mockRejectedValue(new ApiError("ollama_error" as never, "Cannot reach Ollama. Start Ollama and check its URL.", { status: 503 }));
    renderRoute("/app/copilot");
    const box = await screen.findByRole("textbox", { name: "Écrire au copilote marketing" });
    await waitFor(() => expect(box).toBeEnabled());
    await user.type(box, "Bonjour{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("Impossible de joindre Ollama. Démarrez-le et vérifiez son adresse.");
    expect(box).toHaveValue("Bonjour");
  });

  it("asks to save the profile in Ma boutique first", async () => {
    business.fetchBusinessProfile.mockResolvedValue(clone(fixtures.profileNotSaved));
    renderRoute("/app/copilot");
    expect(await screen.findByRole("link", { name: /Ouvrir Ma boutique/ })).toHaveAttribute("href", "/app/business");
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(api.conversations).not.toHaveBeenCalled();
  });
});
