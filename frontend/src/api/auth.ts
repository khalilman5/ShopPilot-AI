/** Account API (backend/api/routes/auth.py). The session travels only in the HttpOnly cookie. */
import { get, post } from "./client";
import { ApiError } from "./errors";
import type { AuthResponse, AuthUser, LoginInput, RegisterInput } from "./types";

function userOf(response: AuthResponse): AuthUser {
  if (!response.user) throw new ApiError("unexpected_response", "Réponse inattendue du service.");
  return response.user;
}

/** The connected user, or null when there is no valid session (401 is the normal "not connected"). */
export async function fetchCurrentUser(): Promise<AuthUser | null> {
  try {
    return userOf(await get<AuthResponse>("/api/auth/me"));
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}

export async function login(input: LoginInput): Promise<AuthUser> {
  return userOf(await post<AuthResponse, LoginInput>("/api/auth/login", input));
}

export async function register(input: RegisterInput): Promise<AuthUser> {
  return userOf(await post<AuthResponse, RegisterInput>("/api/auth/register", input));
}

export async function logout(): Promise<void> {
  await post<AuthResponse, Record<string, never>>("/api/auth/logout", {});
}
