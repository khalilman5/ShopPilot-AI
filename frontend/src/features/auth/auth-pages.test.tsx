import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import * as authApi from "@/api/auth";
import { ApiError } from "@/api/errors";
import { fixtures } from "@/test/fixtures";
import { renderRoute } from "@/test/render";

const auth = vi.mocked(authApi);
const user = fixtures.auth.me.user!;
const PASSWORD = "Correct-Horse-42";

/** Rebuild the ApiError the client makes from a real backend error envelope. */
function backendError(body: unknown, status: number) {
  const { code, message, field } = (body as { error: { code: never; message: string; field: string | null } }).error;
  return new ApiError(code, message, { field, status });
}

function visitor() {
  auth.fetchCurrentUser.mockResolvedValue(null);
  return userEvent.setup();
}

async function fillLogin(ui: ReturnType<typeof userEvent.setup>, email: string, password: string) {
  await ui.type(await screen.findByLabelText("Adresse email"), email);
  await ui.type(screen.getByLabelText("Mot de passe"), password);
  await ui.click(screen.getByRole("button", { name: "Se connecter" }));
}

async function fillRegister(ui: ReturnType<typeof userEvent.setup>, values: { name?: string; email?: string; password?: string; confirm?: string }) {
  if (values.name) await ui.type(await screen.findByLabelText("Nom"), values.name);
  if (values.email) await ui.type(screen.getByLabelText("Adresse email"), values.email);
  if (values.password) await ui.type(screen.getByLabelText("Mot de passe"), values.password);
  if (values.confirm) await ui.type(screen.getByLabelText("Confirmer le mot de passe"), values.confirm);
  await ui.click(screen.getByRole("button", { name: "Créer mon compte" }));
}

describe("login page", () => {
  it("logs in and goes to the requested private page", async () => {
    const ui = visitor();
    let resolve!: (value: typeof user) => void;
    auth.login.mockReturnValue(new Promise((done) => (resolve = done)));
    const { router } = renderRoute("/connexion?next=%2Fapp%2Fstrategy");
    await fillLogin(ui, "  Amal@Example.ma ", PASSWORD);
    expect(screen.getByRole("button", { name: "Connexion…" })).toBeDisabled();
    expect(auth.login).toHaveBeenCalledWith({ email: "Amal@Example.ma", password: PASSWORD });
    resolve(user);
    expect(await screen.findByRole("heading", { level: 1, name: "Strategy Lab" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/app/strategy");
    expect((await screen.findAllByText("Amal Bennani")).length).toBeGreaterThan(0);
  });

  it("goes to the application home when no page was requested", async () => {
    const ui = visitor();
    auth.login.mockResolvedValue(user);
    const { router } = renderRoute("/connexion");
    await fillLogin(ui, "amal@example.ma", PASSWORD);
    await waitFor(() => expect(router.state.location.pathname).toBe("/app"));
  });

  it("shows the backend's generic message for wrong credentials and stays on the page", async () => {
    const ui = visitor();
    auth.login.mockRejectedValue(backendError(fixtures.auth.loginInvalid, 401));
    const { router } = renderRoute("/connexion?next=%2Fapp%2Fbusiness");
    await fillLogin(ui, "amal@example.ma", "Wrong-Password-1");
    expect(await screen.findByText("Email ou mot de passe incorrect.")).toBeInTheDocument();
    expect(screen.getByLabelText("Mot de passe")).toHaveValue(""); // never kept after a failure
    expect(screen.getByLabelText("Adresse email")).toHaveValue("amal@example.ma");
    expect(router.state.location.pathname).toBe("/connexion");
  });

  it("checks the fields before calling the backend", async () => {
    const ui = visitor();
    renderRoute("/connexion");
    await ui.click(await screen.findByRole("button", { name: "Se connecter" }));
    expect(await screen.findByText("Indiquez votre adresse email.")).toBeInTheDocument();
    expect(screen.getByText("Indiquez votre mot de passe.")).toBeInTheDocument();
    await ui.type(screen.getByLabelText("Adresse email"), "pas-un-email");
    await ui.click(screen.getByRole("button", { name: "Se connecter" }));
    expect(await screen.findByText("Adresse email invalide.")).toBeInTheDocument();
    expect(auth.login).not.toHaveBeenCalled();
  });

  it("shows a clear message when the service is unreachable", async () => {
    const ui = visitor();
    auth.login.mockRejectedValue(new ApiError("network_error", "Le service ShopPilot est injoignable. Vérifiez que l'API locale est démarrée."));
    renderRoute("/connexion");
    await fillLogin(ui, "amal@example.ma", PASSWORD);
    expect(await screen.findByText(/Le service ShopPilot est injoignable/)).toBeInTheDocument();
  });

  it("links to the registration page and keeps the requested page", async () => {
    const ui = visitor();
    const { router } = renderRoute("/connexion?next=%2Fapp%2Fbusiness");
    await ui.click(await screen.findByRole("link", { name: "Créer un compte" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Créer un compte" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/inscription");
    expect(new URLSearchParams(router.state.location.search).get("next")).toBe("/app/business");
  });

  it("sends a connected user straight to the application", async () => {
    const { router } = renderRoute("/connexion");
    await waitFor(() => expect(router.state.location.pathname).toBe("/app"));
  });
});

describe("registration page", () => {
  const valid = { name: "Amal Bennani", email: "amal@example.ma", password: PASSWORD, confirm: PASSWORD };

  it("creates the account, opens the session and enters the application", async () => {
    const ui = visitor();
    auth.register.mockResolvedValue(fixtures.auth.register.user!);
    const { router } = renderRoute("/inscription?next=%2Fapp%2Fbusiness");
    await fillRegister(ui, { ...valid, name: "  Amal Bennani " });
    expect(auth.register).toHaveBeenCalledWith({ name: "Amal Bennani", email: "amal@example.ma", password: PASSWORD });
    expect(await screen.findByRole("heading", { level: 1, name: "Ma boutique" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/app/business");
  });

  it("validates every field on the client", async () => {
    const ui = visitor();
    renderRoute("/inscription");
    await ui.click(await screen.findByRole("button", { name: "Créer mon compte" }));
    expect(await screen.findByText("Indiquez votre nom.")).toBeInTheDocument();
    expect(screen.getByText("Indiquez votre adresse email.")).toBeInTheDocument();
    expect(screen.getByText("Le mot de passe doit contenir au moins 8 caractères.")).toBeInTheDocument();
    expect(screen.getByText("Confirmez votre mot de passe.")).toBeInTheDocument();
    await fillRegister(ui, { name: "Amal", email: "amal@", password: "Correct-Horse-42", confirm: "Correct-Horse-43" });
    expect(await screen.findByText("Adresse email invalide.")).toBeInTheDocument();
    expect(screen.getByText("Les deux mots de passe ne correspondent pas.")).toBeInTheDocument();
    expect(auth.register).not.toHaveBeenCalled();
  });

  it("shows a duplicate email on the email field", async () => {
    const ui = visitor();
    auth.register.mockRejectedValue(backendError(fixtures.auth.registerEmailTaken, 409));
    const { router } = renderRoute("/inscription");
    await fillRegister(ui, valid);
    const message = await screen.findByText(fixtures.auth.registerEmailTaken.error!.message);
    expect(message).toHaveAttribute("id", "register-email-error");
    expect(screen.getByLabelText("Adresse email")).toHaveAttribute("aria-invalid", "true");
    expect(router.state.location.pathname).toBe("/inscription");
  });

  it("shows a backend refusal that names no field above the form", async () => {
    const ui = visitor();
    auth.register.mockRejectedValue(new ApiError("timeout", "Le service met trop de temps à répondre. Réessayez dans un instant."));
    renderRoute("/inscription");
    await fillRegister(ui, valid);
    expect(await screen.findByText("Inscription impossible")).toBeInTheDocument();
    expect(screen.getByText(/trop de temps à répondre/)).toBeInTheDocument();
  });

  it("links back to the login page", async () => {
    const ui = visitor();
    const { router } = renderRoute("/inscription");
    await ui.click(await screen.findByRole("link", { name: "Se connecter" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Connexion" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/connexion");
  });
});

describe("session in the browser", () => {
  it("stores nothing in localStorage or sessionStorage and keeps no password in the page", async () => {
    const ui = visitor();
    auth.login.mockResolvedValue(user);
    const { router } = renderRoute("/connexion");
    await fillLogin(ui, "amal@example.ma", PASSWORD);
    await waitFor(() => expect(router.state.location.pathname).toBe("/app"));
    for (const storage of [window.localStorage, window.sessionStorage]) {
      for (let index = 0; index < storage.length; index += 1) {
        const value = storage.getItem(storage.key(index)!) ?? "";
        expect(value).not.toContain(PASSWORD);
        expect(value).not.toContain(user.id);
      }
    }
    expect(document.body.innerHTML).not.toContain(PASSWORD);
  });

  it("stays connected after a refresh: the session comes back from the cookie through /me", async () => {
    // A refresh starts a fresh page: new router, new cache. Only the backend (cookie) knows the session.
    const { router } = renderRoute("/app/business");
    expect(await screen.findByRole("heading", { level: 1, name: "Ma boutique" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/app/business");
    expect(auth.fetchCurrentUser).toHaveBeenCalledTimes(1);
    expect(auth.login).not.toHaveBeenCalled();
  });

  it("logs out from the top bar and the private pages are closed again", async () => {
    const ui = userEvent.setup();
    auth.logout.mockResolvedValue(undefined);
    const { router } = renderRoute("/app/business");
    await screen.findByRole("heading", { level: 1, name: "Ma boutique" });
    await ui.click(screen.getByRole("button", { name: "Se déconnecter" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/"));
    await router.navigate("/app/strategy");
    expect(await screen.findByRole("heading", { level: 1, name: "Connexion" })).toBeInTheDocument();
    expect(new URLSearchParams(router.state.location.search).get("next")).toBe("/app/strategy");
  });
});
