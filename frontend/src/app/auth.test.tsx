import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from "axios";
import * as React from "react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import * as authApi from "@/api/auth";
import { http } from "@/api/client";
import { ApiError } from "@/api/errors";
import { queryKeys } from "@/api/queries/keys";
import { resetSession, useLogin, useRegister } from "@/api/queries/auth";
import { safeNext } from "@/app/auth-paths";
import { clone, fixtures } from "@/test/fixtures";
import { renderRoute } from "@/test/render";

const auth = vi.mocked(authApi);
const user = fixtures.auth.me.user!;
const defaultAdapter = http.defaults.adapter;

/** Answer HTTP calls with the real backend bodies (status + JSON envelope). */
function answer(routes: Record<string, { status: number; data: unknown }>) {
  http.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
    const route = routes[config.url ?? ""];
    if (!route) throw new AxiosError("Network Error", "ERR_NETWORK", config);
    const response = { data: route.data, status: route.status, statusText: "", headers: {}, config } as AxiosResponse;
    if (route.status >= 400) throw new AxiosError("HTTP error", "ERR_BAD_REQUEST", config, null, response);
    return response;
  };
}

afterEach(() => {
  http.defaults.adapter = defaultAdapter;
});

describe("current user (GET /api/auth/me)", () => {
  it("returns the user of a valid session and null for the 401 'not connected'", async () => {
    const { fetchCurrentUser } = await vi.importActual<typeof authApi>("@/api/auth");
    answer({ "/api/auth/me": { status: 200, data: clone(fixtures.auth.me) } });
    await expect(fetchCurrentUser()).resolves.toEqual(user);
    answer({ "/api/auth/me": { status: 401, data: clone(fixtures.auth.meUnauthorized) } });
    await expect(fetchCurrentUser()).resolves.toBeNull();
  });

  it("does not turn a server or network failure into 'not connected'", async () => {
    const { fetchCurrentUser } = await vi.importActual<typeof authApi>("@/api/auth");
    answer({});
    await expect(fetchCurrentUser()).rejects.toMatchObject({ code: "network_error" });
  });

  it("keeps the backend's French validation messages for the forms", async () => {
    const { login, register } = await vi.importActual<typeof authApi>("@/api/auth");
    answer({
      "/api/auth/login": { status: 401, data: clone(fixtures.auth.loginInvalid) },
      "/api/auth/register": { status: 409, data: clone(fixtures.auth.registerEmailTaken) },
    });
    await expect(login({ email: "amal@example.ma", password: "x" })).rejects.toMatchObject({
      code: "invalid_credentials", message: "Email ou mot de passe incorrect.",
    });
    await expect(register({ name: "A", email: "amal@example.ma", password: "x" })).rejects.toMatchObject({
      code: "email_taken", field: "email",
    });
  });
});

describe("protected routes", () => {
  it("renders a private page for a connected user", async () => {
    renderRoute("/app/business");
    expect(await screen.findByRole("heading", { level: 1, name: "Ma boutique" })).toBeInTheDocument();
    expect(auth.fetchCurrentUser).toHaveBeenCalledTimes(1);
  });

  it("redirects a visitor to /connexion and keeps the requested address", async () => {
    auth.fetchCurrentUser.mockResolvedValue(null);
    const { router } = renderRoute("/app/strategy?semaine=2");
    expect(await screen.findByRole("heading", { level: 1, name: "Connexion" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/connexion");
    expect(new URLSearchParams(router.state.location.search).get("next")).toBe("/app/strategy?semaine=2");
    expect(screen.queryByRole("navigation", { name: "Navigation de l'application" })).not.toBeInTheDocument();
  });

  it("shows a loading state while the session is checked", async () => {
    auth.fetchCurrentUser.mockReturnValue(new Promise(() => {}));
    const { router } = renderRoute("/app");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Chargement…"));
    expect(router.state.location.pathname).toBe("/app");
    expect(screen.queryByRole("navigation", { name: "Navigation de l'application" })).not.toBeInTheDocument();
  });

  it("does not pretend to be logged out when the check fails, and can retry", async () => {
    auth.fetchCurrentUser.mockRejectedValueOnce(new ApiError("network_error", "Le service ShopPilot est injoignable."));
    const { router } = renderRoute("/app");
    expect(await screen.findByText("Impossible de vérifier votre session")).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/app");
    await userEvent.setup().click(screen.getByRole("button", { name: "Réessayer" }));
    expect((await screen.findAllByText("Amal Bennani")).length).toBeGreaterThan(0);
  });

  it("keeps the landing page public", async () => {
    auth.fetchCurrentUser.mockResolvedValue(null);
    const { router } = renderRoute("/");
    expect(await screen.findByRole("heading", { level: 1, name: "Votre copilote intelligent pour développer votre activité." })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/");
  });

  it("keeps the internal navigation working once connected", async () => {
    const user = userEvent.setup();
    const { router } = renderRoute("/app");
    const nav = (await screen.findAllByRole("navigation", { name: "Navigation de l'application" }))[0]!;
    await user.click(within(nav).getByRole("link", { name: /Ma boutique/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Ma boutique" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/app/business");
    expect(auth.fetchCurrentUser).toHaveBeenCalledTimes(1); // No new session check per page
  });
});

describe("login, registration and logout", () => {
  function wrapper(client: QueryClient) {
    return ({ children }: { children: React.ReactNode }) => (
      <QueryClientProvider client={client}>
        <MemoryRouter>{children}</MemoryRouter>
      </QueryClientProvider>
    );
  }

  it("login stores the user and drops the cache of any previous session", async () => {
    const client = new QueryClient();
    client.setQueryData(queryKeys.auth.me, null);
    client.setQueryData(queryKeys.business.profile, { previous: "user" });
    auth.login.mockResolvedValue(user);
    const { result } = renderHook(() => useLogin(), { wrapper: wrapper(client) });
    await act(() => result.current.mutateAsync({ email: "amal@example.ma", password: "Correct-Horse-42" }));
    expect(client.getQueryData(queryKeys.auth.me)).toEqual(user);
    expect(client.getQueryData(queryKeys.business.profile)).toBeUndefined();
  });

  it("registration stores the new user", async () => {
    const client = new QueryClient();
    auth.register.mockResolvedValue(fixtures.auth.register.user!);
    const { result } = renderHook(() => useRegister(), { wrapper: wrapper(client) });
    await act(() => result.current.mutateAsync({ name: "Amal Bennani", email: "amal@example.ma", password: "Correct-Horse-42" }));
    expect(client.getQueryData(queryKeys.auth.me)).toEqual(fixtures.auth.register.user);
  });

  it("a failed login leaves the visitor logged out", async () => {
    const client = new QueryClient();
    client.setQueryData(queryKeys.auth.me, null);
    auth.login.mockRejectedValue(new ApiError("invalid_credentials", "Email ou mot de passe incorrect.", { status: 401 }));
    const { result } = renderHook(() => useLogin(), { wrapper: wrapper(client) });
    await act(async () => {
      await result.current.mutateAsync({ email: "amal@example.ma", password: "x" }).catch(() => {});
    });
    expect(client.getQueryData(queryKeys.auth.me)).toBeNull();
  });

  it("after login the login page sends the user to the requested address", async () => {
    auth.fetchCurrentUser.mockResolvedValue(null);
    const { router, client } = renderRoute("/connexion?next=%2Fapp%2Fbusiness");
    await screen.findByRole("heading", { level: 1, name: "Connexion" });
    act(() => resetSession(client, user));
    expect(await screen.findByRole("heading", { level: 1, name: "Ma boutique" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/app/business");
  });

  it("never sends the user to another site after login", () => {
    for (const next of [null, "", "https://evil.example", "//evil.example", "/", "/connexion"]) expect(safeNext(next)).toBe("/app");
    expect(safeNext("/app/strategy?x=1")).toBe("/app/strategy?x=1");
  });

  it("logout clears the whole cache (except the session state, now null) and returns to the landing page", async () => {
    auth.logout.mockResolvedValue(undefined);
    const { router, client } = renderRoute("/app");
    await screen.findAllByText("Amal Bennani");
    client.setQueryData(queryKeys.business.profile, { state: "saved" });
    client.setQueryData(queryKeys.strategy.analysis({ simulation_week: "2018-06-16", language: null, include_insights: false }), { report: {} });
    await userEvent.setup().click(screen.getByRole("button", { name: "Se déconnecter" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/"));
    expect(auth.logout).toHaveBeenCalledTimes(1);
    const keys = client.getQueryCache().getAll().map((query) => query.queryKey);
    expect(keys.some((key) => key[0] === "business" || key[0] === "strategy")).toBe(false);
    expect(client.getQueryData(queryKeys.auth.me)).toBeNull();
  });
});

describe("HTTP 401 from a protected route", () => {
  it("logs the browser out and redirects to /connexion with the current address", async () => {
    answer({
      "/api/business/options": { status: 200, data: clone(fixtures.options) },
      "/api/business/profile": { status: 401, data: clone(fixtures.auth.protectedUnauthorized) },
      "/api/business/catalogue": { status: 401, data: clone(fixtures.auth.protectedUnauthorized) },
    });
    const { router, client } = renderRoute("/app/business");
    expect(await screen.findByRole("heading", { level: 1, name: "Connexion" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/connexion");
    expect(new URLSearchParams(router.state.location.search).get("next")).toBe("/app/business");
    expect(client.getQueryData(queryKeys.auth.me)).toBeNull();
    expect(client.getQueryData(queryKeys.business.profile)).toBeUndefined();
  });

  it("does not react to the 401 of the account routes themselves (no loop)", async () => {
    const { login } = await vi.importActual<typeof authApi>("@/api/auth");
    answer({ "/api/auth/login": { status: 401, data: clone(fixtures.auth.loginInvalid) } });
    const { router } = renderRoute("/app");
    await screen.findAllByText("Amal Bennani");
    await expect(login({ email: "amal@example.ma", password: "x" })).rejects.toBeInstanceOf(ApiError);
    expect(router.state.location.pathname).toBe("/app");
    expect(screen.getAllByText("Amal Bennani").length).toBeGreaterThan(0);
  });
});
