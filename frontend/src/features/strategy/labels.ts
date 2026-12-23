/**
 * French labels of the backend values, as the Streamlit Strategy Lab shows them
 * (backend/strategy_lab_ui.py). Presentation only: no rule is decided here.
 */
import type { ApiError } from "@/api/errors";
import type { ChannelRole, Contribution, Diagnosis, Observation, ProductAssessment, StrategyCampaign, StrategyReport } from "@/api/types";

export const READINESS: Record<Diagnosis["readiness"]["level"], { title: string; text: string }> = {
  insufficient: {
    title: "Informations insuffisantes",
    text: "Le diagnostic ne permet pas encore de recommander une stratégie.",
  },
  limited: {
    title: "Recommandations possibles, avec des limites",
    text: "Les recommandations reposent en partie sur des informations incomplètes ou simulées.",
  },
  sufficient: { title: "Informations suffisantes", text: "Les informations déclarées permettent un diagnostic complet." },
};

export const BASIS: Record<Observation["basis"], string> = {
  fact: "Donnée déclarée",
  calculated: "Calcul ShopPilot",
  assumption: "Hypothèse",
  missing: "Information manquante",
};

export const ROLES: Record<ChannelRole["role"], string> = {
  executed: "Utilisé par la campagne",
  recommended_not_generated: "Recommandé pour plus tard",
  not_suitable: "Non adapté actuellement",
};

export const CONFIDENCE: Record<ProductAssessment["confidence"], { label: string; help: string }> = {
  high: { label: "élevée", help: "tous les critères pondérés sont mesurés" },
  medium: { label: "moyenne", help: "une partie des critères n'est pas mesurée" },
  low: { label: "faible", help: "la plupart des critères ne sont pas mesurés" },
  none: { label: "aucune", help: "aucun critère n'est mesuré" },
};

export const DATA_STATUS: Record<ProductAssessment["data_status"], string> = {
  complete: "Tous les critères pondérés sont mesurés.",
  partial:
    "Certains critères ne sont pas mesurés : la valeur neutre 50 est utilisée pour eux, le score est donc moins fiable.",
  none: "Aucun critère pondéré n'est mesuré : le score vaut la valeur neutre 50 et ne permet pas de comparer ce produit.",
};

export const CRITERIA: Record<Contribution["criterion"], string> = {
  demand: "Demande (simulation Olist)",
  trend: "Tendance (simulation Olist)",
  stock: "Stock déclaré",
  engagement: "Engagement Instagram",
};

export const MISSING_REASONS: Record<string, string> = {
  not_provided: "non renseigné",
  unavailable: "indisponible",
  invalid: "valeur invalide ignorée",
};

export const BASELINES: Record<string, string> = {
  available: "Référence disponible",
  to_establish: "Référence à établir",
  unavailable: "Référence indisponible",
};

export const PROMOTION: Record<StrategyReport["promotion_status"], string> = {
  eligible_product: "Produit à mettre en avant",
  no_eligible_product: "Aucun produit ne peut être promu cette semaine",
  no_products: "Aucun produit à analyser",
};

export const CAMPAIGN_MODE: Record<NonNullable<StrategyCampaign["mode"]>, string> = {
  promotion: "Campagne de promotion",
  follow_up: "Campagne de suivi (pas de promotion de vente)",
};

export const FORMATS: Record<string, string> = { reel: "Reel", story: "Story", autre: "Publication" };

export const LANGUAGES = [
  { value: "profile", label: "Langue du profil" },
  { value: "fr", label: "Français" },
  { value: "ary", label: "الدارجة المغربية" },
] as const;

export function formatScore(value: number): string {
  return new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 }).format(value);
}

export function formatPercent(share: number): string {
  return new Intl.NumberFormat("fr-FR", { style: "percent", maximumFractionDigits: 0 }).format(share);
}

export function formatMinutes([minimum, typical]: readonly [number, number] | number[]): string {
  return minimum === typical ? `${minimum} min/semaine` : `${minimum} à ${typical} min/semaine`;
}

export const productName = (product: Pick<ProductAssessment, "commercial_name" | "product_id">) =>
  product.commercial_name ?? `Produit ${product.product_id.slice(0, 8)}…`;

/** Message for a failed call; a stale analysis gets its own wording (the backend's is technical). */
export function campaignErrorMessage(error: ApiError): string {
  if (error.code === "report_outdated") {
    return "Vos données ont changé depuis cette analyse. Relancez l'analyse, puis générez la campagne à nouveau.";
  }
  return error.message;
}
