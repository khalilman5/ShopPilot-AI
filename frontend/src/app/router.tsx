import { createBrowserRouter, type RouteObject } from "react-router";

import { PageLoader } from "@/components/feedback/page-loader";
import { NotFoundPage } from "@/features/not-found-page";
import { ScrollToTop } from "./layout/scroll-to-top";
import { RequireAuth } from "./require-auth";

/** Each part of the interface is loaded on demand (smaller first download). */
export const routes: RouteObject[] = [
  {
    path: "/",
    HydrateFallback: PageLoader,
    lazy: async () => {
      const { LandingPage } = await import("@/pages/landing/landing-page");
      return { element: <><ScrollToTop /><LandingPage /></> };
    },
  },
  {
    path: "/connexion",
    HydrateFallback: PageLoader,
    lazy: async () => ({ Component: (await import("@/features/auth/login-page")).LoginPage }),
  },
  {
    path: "/inscription",
    HydrateFallback: PageLoader,
    lazy: async () => ({ Component: (await import("@/features/auth/register-page")).RegisterPage }),
  },
  {
    path: "/app",
    HydrateFallback: PageLoader,
    lazy: async () => {
      const { AppLayout } = await import("./layout/app-layout");
      // Private: only a connected user reaches the application (redirect to /connexion otherwise).
      return { element: <RequireAuth><ScrollToTop /><AppLayout /></RequireAuth> };
    },
    children: [
      { index: true, lazy: async () => ({ Component: (await import("@/features/dashboard/dashboard-page")).DashboardPage }) },
      { path: "business", lazy: async () => ({ Component: (await import("@/features/business/business-page")).BusinessPage }) },
      { path: "copilot", lazy: async () => ({ Component: (await import("@/features/copilot/copilot-page")).CopilotPage }) },
      { path: "strategy", lazy: async () => ({ Component: (await import("@/features/strategy/strategy-page")).StrategyPage }) },
      { path: "creative", lazy: async () => ({ Component: (await import("@/features/creative/CreativeStudio")).CreativeStudio }) },
      { path: "ml-xai", lazy: async () => ({ Component: (await import("@/features/ml-xai/ml-xai-page")).MlXaiPage }) },
      { path: "learning", lazy: () => comingSoon("learning") },
      { path: "settings", lazy: async () => ({ Component: (await import("@/features/settings/settings-page")).SettingsPage }) },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
  { path: "*", element: <NotFoundPage /> },
];

async function comingSoon(moduleId: "copilot" | "learning") {
  const { ComingSoonPage } = await import("@/features/coming-soon/coming-soon-page");
  return { element: <ComingSoonPage moduleId={moduleId} /> };
}

export function createAppRouter() {
  return createBrowserRouter(routes);
}
