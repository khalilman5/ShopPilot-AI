import * as React from "react";
import { Outlet, useLocation } from "react-router";

import { pageTitle, SIDEBAR_STORAGE_KEY, SIDEBAR_WIDTH } from "./layout-config";
import { Sidebar } from "./sidebar";
import { Topbar } from "./topbar";

function readCollapsed(): boolean {
  try {
    return window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === "1";
  } catch {
    return false;
  }
}

export function AppLayout() {
  const [collapsed, setCollapsed] = React.useState(readCollapsed);
  const { pathname } = useLocation();
  const title = pageTitle(pathname);

  React.useEffect(() => {
    document.title = `${title} · ShopPilot AI`;
  }, [title]);

  const toggle = () =>
    setCollapsed((value) => {
      try {
        window.localStorage.setItem(SIDEBAR_STORAGE_KEY, value ? "0" : "1");
      } catch {
        // Storage unavailable: the state lasts for this visit only.
      }
      return !value;
    });

  return (
    <div
      className="min-h-dvh bg-background"
      style={{ "--sidebar-width": collapsed ? SIDEBAR_WIDTH.collapsed : SIDEBAR_WIDTH.expanded } as React.CSSProperties}
    >
      <Sidebar collapsed={collapsed} onToggle={toggle} />
      <div className="transition-[padding] duration-300 ease-out lg:pl-[var(--sidebar-width)]">
        <Topbar title={title} />
        <main id="contenu" className="mx-auto w-full max-w-6xl px-4 py-8 sm:px-6 lg:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
