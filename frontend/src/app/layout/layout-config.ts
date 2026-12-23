import { NAV_ITEMS } from "@/app/modules";

export const SIDEBAR_STORAGE_KEY = "shoppilot-sidebar-collapsed";
export const SIDEBAR_WIDTH = { expanded: "16.5rem", collapsed: "4.75rem" } as const;

/** Title of an application page, from the navigation entries. */
export function pageTitle(pathname: string): string {
  const path = pathname.replace(/\/+$/, "") || "/";
  const match = NAV_ITEMS.find((item) => item.path === path);
  return match?.label ?? "Page introuvable";
}
