/**
 * Dashboard API: GET /api/dashboard/summary (read-only overview of the connected shop).
 * Only merchant-saved data and application state; never the Olist simulation.
 */
import { get } from "./client";
import type { DashboardResponse } from "./types";

export const fetchDashboard = () => get<DashboardResponse>("/api/dashboard/summary");
