import * as React from "react";
import { useLocation } from "react-router";

/** New page: start at the top (in-page anchors such as #fonctionnalites are left alone). */
export function ScrollToTop() {
  const { pathname } = useLocation();
  React.useEffect(() => {
    window.scrollTo({ top: 0, left: 0, behavior: "instant" });
  }, [pathname]);
  return null;
}
