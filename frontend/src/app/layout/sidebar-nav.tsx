import { NavLink } from "react-router";

import { NAV_ITEMS, type NavItem } from "@/app/modules";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";

function NavEntry({ item, collapsed, onNavigate }: { item: NavItem; collapsed: boolean; onNavigate?: () => void }) {
  const link = (
    <NavLink
      to={item.path}
      end={item.end}
      onClick={onNavigate}
      className={({ isActive }) =>
        cn(
          "group relative flex h-10 items-center gap-3 rounded-[var(--radius-control)] px-3 text-sm font-medium transition-colors duration-200",
          collapsed && "justify-center px-0",
          isActive
            ? "bg-accent text-accent-foreground"
            : "text-muted-foreground hover:bg-surface hover:text-foreground",
        )
      }
    >
      {({ isActive }) => (
        <>
          {isActive && (
            <span aria-hidden="true" className="absolute inset-y-2 left-0 w-[3px] rounded-full bg-brand" />
          )}
          <item.icon className={cn("size-[18px] shrink-0", isActive && "text-brand-strong")} aria-hidden="true" />
          {collapsed ? (
            <span className="sr-only">{item.label}</span>
          ) : (
            <>
              <span className="truncate">{item.label}</span>
              {item.status === "soon" && (
                <span className="ml-auto rounded-full bg-surface px-1.5 py-px text-[10px] font-semibold text-muted-foreground">
                  À venir
                </span>
              )}
            </>
          )}
        </>
      )}
    </NavLink>
  );

  if (!collapsed) return link;
  return (
    <Tooltip>
      <TooltipTrigger asChild>{link}</TooltipTrigger>
      <TooltipContent side="right">
        {item.label}
        {item.status === "soon" ? " · À venir" : ""}
      </TooltipContent>
    </Tooltip>
  );
}

export function SidebarNav({ collapsed = false, onNavigate }: { collapsed?: boolean; onNavigate?: () => void }) {
  const main = NAV_ITEMS.filter((item) => item.id !== "settings");
  const settings = NAV_ITEMS.filter((item) => item.id === "settings");
  return (
    <nav aria-label="Navigation de l'application" className="flex flex-1 flex-col gap-1">
      {main.map((item) => (
        <NavEntry key={item.id} item={item} collapsed={collapsed} onNavigate={onNavigate} />
      ))}
      <div className="mt-auto border-t border-border pt-3">
        {settings.map((item) => (
          <NavEntry key={item.id} item={item} collapsed={collapsed} onNavigate={onNavigate} />
        ))}
      </div>
    </nav>
  );
}
