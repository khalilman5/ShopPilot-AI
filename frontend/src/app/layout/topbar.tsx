import { ChevronRight, LogOut, Menu, UserRound } from "lucide-react";
import * as React from "react";
import { Link } from "react-router";

import { useCurrentUser, useLogout } from "@/api/queries/auth";
import { useHealth } from "@/api/queries/health";
import { Logo } from "@/components/brand/logo";
import { ThemeToggle } from "@/components/brand/theme-toggle";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { SidebarNav } from "./sidebar-nav";

function ApiStatus() {
  const health = useHealth();
  const state = health.isPending ? "pending" : health.isSuccess ? "online" : "offline";
  const label = { pending: "Vérification de l'API…", online: "API locale connectée", offline: "API locale injoignable" }[state];
  return (
    <Link
      to="/app/settings"
      className="hidden items-center gap-2 rounded-full border border-border px-3 py-1 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground md:inline-flex"
    >
      <span
        aria-hidden="true"
        className={cn(
          "size-2 rounded-full",
          state === "online" && "bg-brand",
          state === "offline" && "bg-danger",
          state === "pending" && "bg-subtle",
        )}
      />
      {label}
    </Link>
  );
}

/** The connected account (from GET /api/auth/me) and its logout button. */
function UserMenu() {
  const { data: user } = useCurrentUser();
  const logout = useLogout();
  if (!user) return null;
  return (
    <div className="flex items-center gap-2">
      <span className="inline-flex items-center gap-2 rounded-full border border-border py-1 pl-1 pr-3 text-xs font-medium" title={user.email}>
        <span className="inline-flex size-7 items-center justify-center rounded-full bg-surface">
          <UserRound className="size-4" aria-hidden="true" />
        </span>
        <span className="hidden max-w-40 truncate sm:inline">{user.name}</span>
        <span className="sr-only sm:hidden">{user.name}</span>
      </span>
      <Tooltip>
        <TooltipTrigger asChild>
          <Button variant="ghost" size="icon" aria-label="Se déconnecter" onClick={() => logout.mutate()} disabled={logout.isPending}>
            <LogOut className="size-4" />
          </Button>
        </TooltipTrigger>
        <TooltipContent side="bottom">Se déconnecter</TooltipContent>
      </Tooltip>
    </div>
  );
}

export function Topbar({ title }: { title: string }) {
  const [open, setOpen] = React.useState(false);
  return (
    <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-border bg-background/85 px-4 backdrop-blur-md sm:px-6">
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetTrigger asChild>
          <Button variant="ghost" size="icon" className="-ml-2 lg:hidden" aria-label="Ouvrir le menu">
            <Menu className="size-5" />
          </Button>
        </SheetTrigger>
        <SheetContent side="left" className="p-3">
          <SheetTitle className="sr-only">Navigation</SheetTitle>
          <SheetDescription className="sr-only">Modules de ShopPilot AI</SheetDescription>
          <div className="flex h-12 items-center px-2">
            <Logo />
          </div>
          <div className="mt-3 flex flex-1 flex-col">
            <SidebarNav onNavigate={() => setOpen(false)} />
          </div>
        </SheetContent>
      </Sheet>

      <nav aria-label="Fil d'Ariane" className="flex min-w-0 items-center gap-1.5 text-sm">
        <span className="hidden text-muted-foreground sm:inline">ShopPilot AI</span>
        <ChevronRight className="hidden size-4 text-subtle sm:inline" aria-hidden="true" />
        <span className="truncate font-semibold text-foreground" aria-current="page">
          {title}
        </span>
      </nav>

      <div className="ml-auto flex items-center gap-2">
        <ApiStatus />
        <ThemeToggle />
        <UserMenu />
      </div>
    </header>
  );
}
