import { QueryClient } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";

import { AppProviders } from "@/app/providers/app-providers";
import { routes } from "@/app/router";

/** Render the real routes at a given address, with a fresh query client (no retry). */
export function renderRoute(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  return { router, client, ...render(<AppProviders client={client}><RouterProvider router={router} /></AppProviders>) };
}
