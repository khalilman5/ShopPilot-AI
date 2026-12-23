import { AxiosError, AxiosHeaders } from "axios";
import { describe, expect, it, vi } from "vitest";

import { http } from "./client";
import { ApiError, toApiError } from "./errors";

const { fetchHealth } = await vi.importActual<typeof import("./health")>("./health");

function axiosError(status: number | null, data?: unknown, code?: string) {
  const config = { headers: new AxiosHeaders() };
  const response = status === null ? undefined : { status, data, statusText: "", headers: {}, config };
  return new AxiosError("failed", code, config, null, response);
}

describe("toApiError", () => {
  it("keeps the backend's French message and field", () => {
    const error = toApiError(
      axiosError(422, {
        status: "error",
        error: { code: "invalid_input", message: "Le budget doit être un nombre positif ou nul.", field: "budget_mad" },
      }),
    );
    expect(error).toBeInstanceOf(ApiError);
    expect([error.code, error.message, error.field, error.status]).toEqual([
      "invalid_input",
      "Le budget doit être un nombre positif ou nul.",
      "budget_mad",
      422,
    ]);
  });

  it("explains a backend that cannot be reached, a timeout and an unexpected answer", () => {
    expect(toApiError(axiosError(null)).code).toBe("network_error");
    expect(toApiError(axiosError(null, undefined, "ECONNABORTED")).code).toBe("timeout");
    const unexpected = toApiError(axiosError(502, "<html>Bad gateway</html>"));
    expect(unexpected.code).toBe("unexpected_response");
    expect(unexpected.message).not.toContain("<html>");
    expect(toApiError(new Error("boom")).message).toBe("Réponse inattendue du service.");
  });
});

describe("fetchHealth", () => {
  const health = {
    status: "ok", service: "shoppilot-strategy", version: "0.1.0", database: "available",
    mode: "demo", llm: "not_configured", authentication: "not_implemented",
  };

  it("parses the fields returned by the backend", async () => {
    const spy = vi.spyOn(http, "get").mockResolvedValueOnce({ data: health });
    await expect(fetchHealth()).resolves.toEqual(health);
    expect(spy).toHaveBeenCalledWith("/health", expect.objectContaining({ timeout: 5_000 }));
  });

  it("refuses an answer that does not match the contract", async () => {
    vi.spyOn(http, "get").mockResolvedValueOnce({ data: { ...health, mode: "prod" } });
    await expect(fetchHealth()).rejects.toMatchObject({ code: "unexpected_response" });
  });

  it("uses same-origin requests and sends no secret", () => {
    expect(http.defaults.baseURL).toBe("");
    expect(JSON.stringify(http.defaults.headers)).not.toMatch(/key|token|authorization/i);
  });
});
