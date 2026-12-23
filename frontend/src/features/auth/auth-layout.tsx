import * as React from "react";
import { Link, Navigate, useSearchParams } from "react-router";

import { useCurrentUser } from "@/api/queries/auth";
import { safeNext } from "@/app/auth-paths";
import { Logo } from "@/components/brand/logo";
import { ThemeToggle } from "@/components/brand/theme-toggle";
import { PageLoader } from "@/components/feedback/page-loader";
import { Card } from "@/components/ui/card";

/** Frame of /connexion and /inscription. A connected user goes straight to the requested page. */
export function AuthLayout({ title, description, children, footer }: {
  title: string;
  description: string;
  children: React.ReactNode;
  footer: React.ReactNode;
}) {
  const [params] = useSearchParams();
  const current = useCurrentUser();
  if (current.isPending) return <PageLoader />;
  if (current.data) return <Navigate to={safeNext(params.get("next"))} replace />;
  return (
    <div className="flex min-h-dvh flex-col bg-background">
      <header className="mx-auto flex w-full max-w-6xl items-center justify-between px-4 py-4 sm:px-6">
        <Link to="/" aria-label="ShopPilot AI, accueil">
          <Logo />
        </Link>
        <ThemeToggle />
      </header>
      <main className="flex flex-1 items-start justify-center px-4 pb-16 pt-6 sm:items-center sm:pt-0">
        <Card className="w-full max-w-md p-6 sm:p-8">
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          <p className="mt-1.5 text-sm text-muted-foreground">{description}</p>
          <div className="mt-6">{children}</div>
          <div className="mt-6 border-t border-border pt-5 text-center text-sm text-muted-foreground">{footer}</div>
        </Card>
      </main>
    </div>
  );
}
