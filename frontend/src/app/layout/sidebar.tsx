import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { Link } from "react-router";

import { Logo } from "@/components/brand/logo";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { SIDEBAR_WIDTH } from "./layout-config";
import { SidebarNav } from "./sidebar-nav";

/** Desktop sidebar (lg and up): always visible, expanded or icon-only. */
export function Sidebar({ collapsed, onToggle }: { collapsed: boolean; onToggle: () => void }) {
  return (
    <aside
      aria-label="Barre latérale"
      data-collapsed={collapsed}
      className="fixed inset-y-0 left-0 z-30 hidden flex-col border-r border-border bg-card transition-[width] duration-300 ease-out lg:flex"
      style={{ width: collapsed ? SIDEBAR_WIDTH.collapsed : SIDEBAR_WIDTH.expanded }}
    >
      <div className={cn("flex h-16 items-center border-b border-border px-4", collapsed && "justify-center px-0")}>
        <Link to="/" aria-label="ShopPilot AI, page d'accueil" className="rounded-md">
          <Logo compact={collapsed} />
        </Link>
      </div>
      <div className="flex flex-1 flex-col overflow-y-auto p-3">
        <SidebarNav collapsed={collapsed} />
      </div>
      <div className={cn("border-t border-border p-3", collapsed && "flex justify-center")}>
        <Button
          variant="ghost"
          size={collapsed ? "icon" : "sm"}
          onClick={onToggle}
          aria-expanded={!collapsed}
          aria-label={collapsed ? "Déplier la barre latérale" : "Replier la barre latérale"}
          className={cn("text-muted-foreground", !collapsed && "w-full justify-start")}
        >
          {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
          {!collapsed && "Replier"}
        </Button>
      </div>
    </aside>
  );
}
