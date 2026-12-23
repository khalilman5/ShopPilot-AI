import axios, { type AxiosRequestConfig } from "axios";

import { toApiError } from "./errors";

/**
 * HTTP client of the FastAPI backend.
 * In development, Vite proxies /api and /health to http://127.0.0.1:8000 (vite.config.ts):
 * the browser stays on one origin, so the HttpOnly session cookie is sent with every request.
 * No API key, password or session token is ever kept in the frontend (no localStorage).
 */
export const TIMEOUTS = {
  /** Reads and saves. */
  standard: 30_000,
  /** AI explanations and campaign generation can take more than a minute (Gemini, retries). */
  generation: 180_000,
} as const;

export const http = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? "",
  timeout: TIMEOUTS.standard,
  headers: { "Content-Type": "application/json", Accept: "application/json" },
});

/**
 * Called when a protected route answers 401 (session expired or revoked). The account routes are
 * excluded: their 401 is an expected answer (not connected, wrong password), handled by their callers.
 */
let onUnauthorized: (() => void) | null = null;
export function setUnauthorizedHandler(handler: (() => void) | null) {
  onUnauthorized = handler;
}

http.interceptors.response.use(
  (response) => response,
  (error: unknown) => {
    const apiError = toApiError(error);
    const url = (error as { config?: { url?: string } } | null)?.config?.url ?? "";
    if (apiError.status === 401 && !url.startsWith("/api/auth/")) onUnauthorized?.();
    return Promise.reject(apiError);
  },
);

export async function get<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
  return (await http.get<T>(url, config)).data;
}

export async function put<T, B = unknown>(url: string, body: B, config?: AxiosRequestConfig): Promise<T> {
  return (await http.put<T>(url, body, config)).data;
}

export async function post<T, B = unknown>(url: string, body: B, config?: AxiosRequestConfig): Promise<T> {
  return (await http.post<T>(url, body, config)).data;
}
