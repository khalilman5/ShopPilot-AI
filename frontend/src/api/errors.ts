import { isAxiosError } from "axios";

import type { AuthErrorCode, ErrorCode } from "./types";

export type ClientErrorCode = ErrorCode | AuthErrorCode | "network_error" | "timeout" | "unexpected_response";

/** Error shown to the merchant: always a French message, never raw JSON or a stack trace. */
export class ApiError extends Error {
  readonly code: ClientErrorCode;
  readonly field: string | null;
  readonly status: number | null;

  constructor(code: ClientErrorCode, message: string, options: { field?: string | null; status?: number | null } = {}) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.field = options.field ?? null;
    this.status = options.status ?? null;
  }
}

const FALLBACK: Record<"network_error" | "timeout" | "unexpected_response", string> = {
  network_error: "Le service ShopPilot est injoignable. Vérifiez que l'API locale est démarrée.",
  timeout: "Le service met trop de temps à répondre. Réessayez dans un instant.",
  unexpected_response: "Réponse inattendue du service.",
};

interface ErrorEnvelope {
  status: "error";
  error: { code: ErrorCode | AuthErrorCode; message: string; field?: string | null };
}

function isEnvelope(value: unknown): value is ErrorEnvelope {
  if (typeof value !== "object" || value === null) return false;
  const error = (value as { error?: unknown }).error;
  return (
    (value as { status?: unknown }).status === "error" &&
    typeof error === "object" &&
    error !== null &&
    typeof (error as { code?: unknown }).code === "string" &&
    typeof (error as { message?: unknown }).message === "string"
  );
}

/** Turn anything thrown by Axios into an ApiError, keeping the backend's French message. */
export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  if (isAxiosError(error)) {
    const status = error.response?.status ?? null;
    const data: unknown = error.response?.data;
    if (isEnvelope(data)) {
      return new ApiError(data.error.code, data.error.message, { field: data.error.field ?? null, status });
    }
    if (error.code === "ECONNABORTED" || error.code === "ETIMEDOUT") {
      return new ApiError("timeout", FALLBACK.timeout, { status });
    }
    if (!error.response) return new ApiError("network_error", FALLBACK.network_error);
    return new ApiError("unexpected_response", FALLBACK.unexpected_response, { status });
  }
  return new ApiError("unexpected_response", FALLBACK.unexpected_response);
}
