import * as React from "react";
import { RouterProvider } from "react-router";

import { AppProviders } from "./app/providers/app-providers";
import { createAppRouter } from "./app/router";

export function App() {
  const [router] = React.useState(createAppRouter);
  return (
    <AppProviders>
      <RouterProvider router={router} />
    </AppProviders>
  );
}
