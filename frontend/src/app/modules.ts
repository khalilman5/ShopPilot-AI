import {
  Bot,
  BrainCircuit,
  LayoutDashboard,
  type LucideIcon,
  Palette,
  RefreshCcw,
  Settings,
  Store,
  Target,
} from "lucide-react";

/**
 * Availability of each module, as it stands in the backend (Phase 5b.0 audit).
 * "available": the backend exists (FastAPI); its React screens arrive in phases 5b.2 to 5b.4.
 * "soon": no integrated backend yet. Its page says so and offers no interaction.
 */
export type ModuleStatus = "available" | "soon";

export interface NavItem {
  id: string;
  label: string;
  path: string;
  icon: LucideIcon;
  status: ModuleStatus;
  end?: boolean;
}

export const NAV_ITEMS: readonly NavItem[] = [
  { id: "dashboard", label: "Dashboard", path: "/app", icon: LayoutDashboard, status: "available", end: true },
  { id: "business", label: "Ma boutique", path: "/app/business", icon: Store, status: "available" },
  { id: "copilot", label: "Marketing Copilot", path: "/app/copilot", icon: Bot, status: "available" },
  { id: "strategy", label: "Strategy Lab", path: "/app/strategy", icon: Target, status: "available" },
  { id: "creative", label: "Creative Studio", path: "/app/creative", icon: Palette, status: "available" },
  { id: "ml-xai", label: "ML + XAI", path: "/app/ml-xai", icon: BrainCircuit, status: "available" },
  { id: "learning", label: "Learning Loop", path: "/app/learning", icon: RefreshCcw, status: "soon" },
  { id: "settings", label: "Paramètres", path: "/app/settings", icon: Settings, status: "available" },
];

export interface ProductModule {
  id: string;
  title: string;
  description: string;
  icon: LucideIcon;
  status: ModuleStatus;
}

/** The six ShopPilot AI modules presented on the Landing Page. */
export const PRODUCT_MODULES: readonly ProductModule[] = [
  {
    id: "business",
    title: "Business Management",
    description: "Gérer les informations de sa boutique et son catalogue.",
    icon: Store,
    status: "available",
  },
  {
    id: "copilot",
    title: "Marketing Copilot",
    description: "Comprendre les besoins marketing grâce à une conversation intelligente.",
    icon: Bot,
    status: "available",
  },
  {
    id: "strategy",
    title: "Strategy Lab",
    description: "Analyser la situation et construire une stratégie marketing.",
    icon: Target,
    status: "available",
  },
  {
    id: "creative",
    title: "Creative Studio",
    description: "Préparer les contenus créatifs des campagnes.",
    icon: Palette,
    status: "available",
  },
  {
    id: "ml-xai",
    title: "ML + XAI",
    description: "Exploiter les prédictions et comprendre les résultats des modèles.",
    icon: BrainCircuit,
    status: "available",
  },
  {
    id: "learning",
    title: "Learning Loop",
    description: "Mesurer les performances et améliorer les stratégies.",
    icon: RefreshCcw,
    status: "soon",
  },
];

export const STATUS_LABELS: Record<ModuleStatus, string> = {
  available: "Disponible",
  soon: "En développement",
};
