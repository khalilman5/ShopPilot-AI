import { useQueryClient } from "@tanstack/react-query";
import * as React from "react";
import { Navigate, Outlet, useLocation } from "react-router";

import { setUnauthorizedHandler } from "@/api/client";
import { endLogout, isLoggingOut, resetSession, useCurrentUser } from "@/api/queries/auth";
import { Alert } from "@/components/ui/alert";
import { PageLoader } from "@/components/feedback/page-loader";
import { loginPath } from "./auth-paths";

/** Private part of the application: rendered only for a connected user. */
export function RequireAuth({ children }: { children?: React.ReactNode }) {
  const client = useQueryClient();
  const location = useLocation();
  const current = useCurrentUser();

  // A protected route answering 401 (expired or revoked session) logs the browser out:
  // the cache of that user is dropped and the guard below redirects to /connexion.
  React.useEffect(() => {
    setUnauthorizedHandler(() => resetSession(client, null));
    return () => {
      setUnauthorizedHandler(null);
      endLogout(); // The private pages are left: a later visit without session goes to /connexion
    };
  }, [client]);

  if (current.isPending) return <PageLoader />;
  if (current.isError) {
    return (
      <div className="mx-auto max-w-lg p-6">
        <Alert tone="error" title="Impossible de vérifier votre session">
          <p>{current.error.message}</p>
          <button type="button" onClick={() => void current.refetch()} className="mt-2 font-semibold underline underline-offset-4">
            Réessayer
          </button>
        </Alert>
      </div>
    );
  }
  if (!current.data && isLoggingOut()) return <PageLoader />;
  if (!current.data) return <Navigate to={loginPath(location.pathname + location.search)} replace />;
  return children ?? <Outlet />;
}
