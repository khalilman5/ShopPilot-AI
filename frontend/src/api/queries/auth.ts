import { type QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";

import { fetchCurrentUser, login, logout, register } from "../auth";
import type { ApiError } from "../errors";
import type { AuthUser, LoginInput, RegisterInput } from "../types";
import { queryKeys } from "./keys";

/** Current user: AuthUser when connected, null when not, pending while checking. Asked once,
 *  then kept: login, registration, logout and any 401 update it explicitly. */
export function useCurrentUser() {
  return useQuery<AuthUser | null, ApiError>({
    queryKey: queryKeys.auth.me,
    queryFn: fetchCurrentUser,
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
  });
}

/** Forget every cached answer (business, strategy…, pending mutations): they belong to the
 *  previous user. Only the session state itself is kept, updated in place so that the pages
 *  watching it (RequireAuth, login page) react at once. */
export function resetSession(client: QueryClient, user: AuthUser | null) {
  const others = { predicate: (query: { queryKey: readonly unknown[] }) => query.queryKey[0] !== "auth" };
  void client.cancelQueries(others);
  client.removeQueries(others);
  client.getMutationCache().clear();
  client.setQueryData(queryKeys.auth.me, user);
}

export function useLogin() {
  const client = useQueryClient();
  return useMutation<AuthUser, ApiError, LoginInput>({
    mutationFn: (input) => login(input),
    onSuccess: (user) => resetSession(client, user),
  });
}

export function useRegister() {
  const client = useQueryClient();
  return useMutation<AuthUser, ApiError, RegisterInput>({
    mutationFn: (input) => register(input),
    onSuccess: (user) => resetSession(client, user),
  });
}

/** True between a logout and leaving the private pages: the guard then waits instead of
 *  sending the user to /connexion (a logout goes to the landing page). */
let loggingOut = false;
export const isLoggingOut = () => loggingOut;
export const endLogout = () => {
  loggingOut = false;
};

/** Logout: the cache is cleared and the landing page shown even if the server call fails
 *  (the server always clears the cookie; a dead session is already logged out). */
export function useLogout() {
  const client = useQueryClient();
  const navigate = useNavigate();
  return useMutation<void, ApiError, void>({
    mutationFn: () => logout(),
    onSettled: () => {
      loggingOut = true;
      resetSession(client, null);
      void navigate("/", { replace: true });
    },
  });
}
