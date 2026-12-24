import { useQueryClient } from "@tanstack/react-query";
import {
  ArrowUpRight, Bot, Boxes, Coins, Eye, MapPin, MessageSquareText, Package, RefreshCw, Sparkles, Store,
  Target, TriangleAlert, Wand2,
} from "lucide-react";
import { motion } from "motion/react";
import type * as React from "react";
import { Link } from "react-router";

import { useDashboard } from "@/api/queries/dashboard";
import { useHealth } from "@/api/queries/health";
import { queryKeys } from "@/api/queries/keys";
import type { AnalyzeResponse, DashboardResponse } from "@/api/types";
import { staggerContainer, staggerItem } from "@/components/motion/variants";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { SkeletonBlock } from "@/components/ui/spinner";
import { formatRate } from "@/features/business/catalogue-model";
import { cn } from "@/lib/utils";
import { AnimatedNumber } from "./animated-number";
import { EngagementChart, PriceChart, StockChart } from "./dashboard-charts";
import { bestEngagement, greeting, kpis, leaders, productName, type Catalogue } from "./dashboard-model";

const number = new Intl.NumberFormat("fr-FR");
const formatInt = (value: number) => number.format(Math.round(value));
const formatMad = (value: number) => `${new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 }).format(value)} MAD`;
const money = (value: number | null) => (value === null ? "non renseigné" : `${number.format(value)} MAD`);
const count = (value: number | null) => (value === null ? "—" : number.format(value));
const date = (value: string | null | undefined) => {
  if (!value) return null;
  const parsed = new Date(value.includes("T") ? value : `${value.replace(" ", "T")}Z`);
  return Number.isNaN(parsed.getTime())
    ? value
    : new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium", timeStyle: "short" }).format(parsed);
};
const today = () => new Intl.DateTimeFormat("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" }).format(new Date());

const surface = "rounded-[var(--radius-card)] border border-border bg-card shadow-[var(--shadow-card)]";

function SectionTitle({ title, description, action }: { title: string; description?: string; action?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">{title}</h2>
        {description && <p className="mt-0.5 text-sm text-muted-foreground">{description}</p>}
      </div>
      {action}
    </div>
  );
}

/* ---------- Welcome ---------- */

function Welcome({ data }: { data: DashboardResponse }) {
  const profile = data.profile;
  const saved = profile?.state === "saved";
  const missing = profile?.missing_information ?? [];
  return (
    <section
      aria-labelledby="dashboard-welcome"
      className="relative overflow-hidden rounded-[calc(var(--radius-card)+4px)] bg-[linear-gradient(135deg,#123426_0%,#153b2c_45%,#1e6b4c_100%)] p-6 text-white shadow-[var(--shadow-raised)] sm:p-8"
    >
      <div aria-hidden="true" className="pointer-events-none absolute -right-24 -top-28 size-80 rounded-full bg-[radial-gradient(closest-side,rgb(76_192_143/0.45),transparent)]" />
      <div aria-hidden="true" className="pointer-events-none absolute -bottom-32 left-1/3 size-72 rounded-full bg-[radial-gradient(closest-side,rgb(221_243_231/0.14),transparent)]" />
      <div className="relative flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
        <div className="max-w-2xl">
          <p className="text-xs font-medium uppercase tracking-[0.14em] text-white/60 first-letter:uppercase">{today()}</p>
          <h2 id="dashboard-welcome" className="mt-2 text-2xl font-semibold tracking-tight sm:text-[2rem] sm:leading-tight">
            {saved ? `${greeting()}, ${profile.business_name}` : "Bienvenue sur ShopPilot"}
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-white/75 sm:text-base">
            {saved
              ? "Voici l'état de votre boutique, de votre catalogue et de vos outils marketing, à partir de vos données enregistrées."
              : "Renseignez votre boutique dans Ma boutique : le tableau de bord, le Copilot et le Strategy Lab s'appuieront sur vos informations."}
          </p>
          {saved && (
            <ul className="mt-4 flex flex-wrap gap-2 text-xs">
              {[profile.business_type, profile.sector].filter(Boolean).length > 0 && (
                <li className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 ring-1 ring-white/15">
                  <Store className="size-3.5" aria-hidden="true" />
                  {[profile.business_type, profile.sector].filter(Boolean).join(" — ")}
                </li>
              )}
              {profile.city && (
                <li className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 ring-1 ring-white/15">
                  <MapPin className="size-3.5" aria-hidden="true" />
                  {profile.city}
                </li>
              )}
              {profile.objectives && profile.objectives.length > 0 && (
                <li className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 ring-1 ring-white/15">
                  <Target className="size-3.5" aria-hidden="true" />
                  {profile.objectives.join(" · ")}
                </li>
              )}
            </ul>
          )}
        </div>
        <div className="shrink-0 rounded-2xl bg-white/10 p-4 ring-1 ring-white/15 backdrop-blur-sm lg:w-72">
          <p className="text-xs font-medium text-white/70">Profil de la boutique</p>
          {!saved ? (
            <p className="mt-1 text-sm">{profile?.state === "unreadable" ? "Profil illisible : ouvrez Ma boutique pour le corriger." : "Aucun profil enregistré."}</p>
          ) : missing.length === 0 ? (
            <p className="mt-1 text-sm font-semibold">Profil complet</p>
          ) : (
            <p className="mt-1 text-sm">À compléter : {missing.join(", ")}.</p>
          )}
          {profile?.updated_at && <p className="mt-1 text-xs text-white/60">Mis à jour le {date(profile.updated_at)}</p>}
          <Link to="/app/business" className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-[#bff0d6] hover:text-white">
            {saved ? "Modifier dans Ma boutique" : "Renseigner ma boutique"}
            <ArrowUpRight className="size-4" aria-hidden="true" />
          </Link>
        </div>
      </div>
    </section>
  );
}

/* ---------- Key metrics ---------- */

function Kpi({ icon: Icon, label, value, format, detail, empty }: {
  icon: typeof Store;
  label: string;
  value: number | null;
  format: (value: number) => string;
  detail: string;
  empty: string;
}) {
  return (
    <motion.div variants={staggerItem}
      className={cn(surface, "group relative overflow-hidden p-5 transition-all duration-300 hover:-translate-y-0.5 hover:shadow-[var(--shadow-raised)]")}>
      <div aria-hidden="true" className="absolute inset-x-0 top-0 h-0.5 bg-gradient-to-r from-brand/0 via-brand/60 to-brand/0 opacity-0 transition-opacity duration-300 group-hover:opacity-100" />
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium text-muted-foreground">{label}</p>
        <span className="inline-flex size-9 items-center justify-center rounded-xl bg-accent text-brand-strong">
          <Icon className="size-4.5" aria-hidden="true" />
        </span>
      </div>
      <p className="mt-3 text-[1.75rem] font-semibold leading-none tracking-tight">
        {value === null ? <span className="text-muted-foreground">—</span> : <AnimatedNumber value={value} format={format} />}
      </p>
      <p className="mt-2 text-xs leading-relaxed text-muted-foreground">{value === null ? empty : detail}</p>
    </motion.div>
  );
}

function KeyMetrics({ catalogue }: { catalogue: Catalogue }) {
  const k = kpis(catalogue);
  const out = catalogue.out_of_stock.length;
  return (
    <section aria-label="Indicateurs clés" className="space-y-4">
      <SectionTitle title="Indicateurs clés" description="Calculés uniquement à partir des produits enregistrés dans Ma boutique." />
      <motion.div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" variants={staggerContainer} initial="hidden" animate="visible">
        <Kpi icon={Package} label="Produits enregistrés" value={k.products} format={formatInt}
          detail={catalogue.incomplete_products ? `${number.format(catalogue.incomplete_products)} avec des informations manquantes` : "Toutes les informations sont renseignées"}
          empty="Aucun produit enregistré" />
        <Kpi icon={Boxes} label="Stock total" value={k.totalStock} format={(v) => `${formatInt(v)} u.`}
          detail={`${k.stockKnown} produit(s) au stock renseigné${out ? ` · ${out} en rupture` : " · aucune rupture"}`}
          empty="Aucun stock renseigné" />
        <Kpi icon={Coins} label="Prix moyen" value={k.averagePrice} format={formatMad}
          detail={`Moyenne des ${k.priceKnown} prix saisis (pas un chiffre d'affaires)`}
          empty={k.priceKnown === 1 ? "Un seul prix renseigné : pas de moyenne" : "Aucun prix renseigné"} />
        <Kpi icon={Eye} label="Vues Instagram" value={k.views} format={formatInt}
          detail={k.interactions === null ? "Interactions non renseignées" : `${formatInt(k.interactions)} interactions (j'aime, commentaires, partages) · ${k.statsKnown} produit(s)`}
          empty="Aucune statistique Instagram enregistrée" />
      </motion.div>
    </section>
  );
}

/* ---------- AI insights ---------- */

/** The latest analysis computed in this session, if any: the backend does not store analyses. */
function useLastAnalysis(): AnalyzeResponse | undefined {
  const client = useQueryClient();
  return client
    .getQueriesData<AnalyzeResponse>({ queryKey: queryKeys.strategy.all })
    .map(([, data]) => data)
    .filter((data): data is AnalyzeResponse => data?.status === "ok" && !!data.report)
    .sort((a, b) => (b.report!.generated_at > a.report!.generated_at ? 1 : -1))[0];
}

function StrategyInsights({ data }: { data: DashboardResponse }) {
  const last = useLastAnalysis();
  const report = last?.report;
  const shown = report ? (report.presented_product_id ?? report.selected_product_id) : null;
  const product = report?.diagnosis.products.find((p) => p.product_id === shown);
  const ai = last?.insights?.status === "generated" ? last.insights.insights : null;
  const opportunities = report?.diagnosis.opportunities.slice(0, 3) ?? [];
  const configured = data.strategy?.campaign_generation === "configured";

  return (
    <div className="relative min-w-0 overflow-hidden rounded-[var(--radius-card)] border border-brand/25 bg-[linear-gradient(160deg,var(--card)_0%,var(--card)_55%,var(--accent)_160%)] p-6 shadow-[var(--shadow-card)]">
      <div aria-hidden="true" className="pointer-events-none absolute -right-16 -top-16 size-56 rounded-full bg-[radial-gradient(closest-side,var(--hero-glow),transparent)]" />
      <div className="relative">
        <div className="flex items-center gap-2">
          <span className="inline-flex size-9 items-center justify-center rounded-xl bg-primary text-primary-foreground">
            <Sparkles className="size-4.5" aria-hidden="true" />
          </span>
          <div>
            <h3 className="text-base font-semibold tracking-tight">Recommandations stratégiques</h3>
            <p className="text-xs text-muted-foreground">Strategy Agent{ai ? " · explications par l'IA vérifiées" : ""}</p>
          </div>
        </div>

        {report ? (
          <div className="mt-5 space-y-4">
            <div className="rounded-xl bg-surface/70 p-4">
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Produit recommandé</p>
              <p className="mt-1 text-lg font-semibold tracking-tight">
                {product ? (product.commercial_name ?? "Produit sans nom commercial") : "Aucun produit éligible"}
              </p>
              <p className="mt-1 text-xs text-muted-foreground">Analyse du {date(report.generated_at)}</p>
            </div>
            {ai ? (
              <p className="text-sm leading-relaxed" dir="auto">{ai.executive_summary}</p>
            ) : opportunities.length > 0 ? (
              <ul className="space-y-2 text-sm">
                {opportunities.map((item) => (
                  <li key={item.id} className="flex gap-2"><span aria-hidden="true" className="mt-2 size-1.5 shrink-0 rounded-full bg-brand" />{item.statement}</li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : (
          <div className="mt-5 rounded-xl border border-dashed border-border bg-surface/40 p-5 text-sm text-muted-foreground">
            Aucune analyse dans cette session. Les recommandations apparaissent ici après une analyse du Strategy Lab
            (elles sont recalculées à chaque demande et ne sont pas enregistrées).
          </div>
        )}

        <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
          <span className={cn("inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium",
            configured ? "bg-accent text-accent-foreground" : "bg-surface text-muted-foreground")}>
            <Wand2 className="size-3.5" aria-hidden="true" />
            Génération de campagne (Gemini) : {configured ? "configurée" : "non configurée"}
          </span>
          <Button asChild size="sm">
            <Link to="/app/strategy">{report ? "Ouvrir le Strategy Lab" : "Lancer une analyse"}<ArrowUpRight /></Link>
          </Button>
        </div>
        {!configured && <p className="mt-2 text-xs text-muted-foreground">Ajoutez GEMINI_API_KEY dans backend/.env puis redémarrez l'API.</p>}
      </div>
    </div>
  );
}

function CatalogueFacts({ data }: { data: DashboardResponse }) {
  const catalogue = data.catalogue!;
  const facts = leaders(catalogue);
  const best = bestEngagement(catalogue);
  const copilot = data.copilot;
  return (
    <div className={cn(surface, "flex min-w-0 flex-col p-6")}>
      <h3 className="text-base font-semibold tracking-tight">Faits clés de votre catalogue</h3>
      <p className="text-xs text-muted-foreground">Lus dans vos statistiques enregistrées, sans estimation.</p>
      {facts.length === 0 ? (
        <p className="mt-4 text-sm text-muted-foreground">Enregistrez au moins deux produits avec leurs statistiques pour les comparer.</p>
      ) : (
        <ul className="mt-4 divide-y divide-border text-sm">
          {facts.map((fact) => (
            <li key={fact.label} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-0.5 py-2.5">
              <span className="text-muted-foreground">{fact.label}</span>
              <span className="text-right font-medium">{fact.names.join(", ")} <span className="tabular-nums text-muted-foreground">({number.format(fact.value)} {fact.unit})</span></span>
            </li>
          ))}
          {best && (
            <li className="flex flex-wrap items-center justify-between gap-x-3 gap-y-0.5 py-2.5">
              <span className="text-muted-foreground">Meilleur taux d'engagement</span>
              <span className="text-right font-medium">{best.name} <span className="tabular-nums text-muted-foreground">({formatRate(best.rate)})</span></span>
            </li>
          )}
        </ul>
      )}
      <p className="mt-3 text-xs text-muted-foreground">Calculé par ShopPilot à partir des statistiques saisies. Les vues et les j'aime ne sont pas des ventes.</p>
      {copilot && (
        <div className="mt-auto pt-5">
          <div className="flex items-center gap-3 rounded-xl bg-surface/70 p-3.5">
            <span className="inline-flex size-9 shrink-0 items-center justify-center rounded-xl bg-card text-brand-strong"><MessageSquareText className="size-4.5" aria-hidden="true" /></span>
            <div className="min-w-0 text-sm">
              <p className="font-medium">{copilot.conversations === 0 ? "Aucune conversation avec le Copilot" : `${number.format(copilot.conversations)} conversation(s) avec le Copilot`}</p>
              {copilot.last_conversation_title && (
                <p className="truncate text-xs text-muted-foreground">Dernière : {copilot.last_conversation_title}{copilot.last_activity_at ? ` · ${date(copilot.last_activity_at)}` : ""}</p>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

/* ---------- Products ---------- */

function ProductsTable({ catalogue }: { catalogue: Catalogue }) {
  return (
    <div className={cn(surface, "overflow-hidden")}>
      <div className="flex items-center justify-between gap-3 px-5 py-4">
        <div>
          <h3 className="text-base font-semibold tracking-tight">Produits enregistrés</h3>
          <p className="text-xs text-muted-foreground">Valeurs saisies dans Ma boutique</p>
        </div>
        <Link to="/app/business" className="inline-flex items-center gap-1 text-sm font-medium text-brand-strong hover:underline">
          Gérer le catalogue<ArrowUpRight className="size-4" aria-hidden="true" />
        </Link>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[40rem] text-left text-sm">
          <caption className="sr-only">Produits enregistrés dans Ma boutique</caption>
          <thead className="bg-surface/60 text-xs uppercase tracking-wide text-muted-foreground">
            <tr>
              <th scope="col" className="px-5 py-2.5 font-medium">Produit</th>
              <th scope="col" className="px-3 py-2.5 text-right font-medium">Prix</th>
              <th scope="col" className="px-3 py-2.5 text-right font-medium">Stock</th>
              <th scope="col" className="px-3 py-2.5 text-right font-medium">Vues</th>
              <th scope="col" className="px-3 py-2.5 text-right font-medium">J'aime</th>
              <th scope="col" className="px-3 py-2.5 text-right font-medium">Comm.</th>
              <th scope="col" className="px-3 py-2.5 text-right font-medium">Partages</th>
              <th scope="col" className="px-5 py-2.5 text-right font-medium">Engagement</th>
            </tr>
          </thead>
          <tbody>
            {catalogue.products.map((product, index) => (
              <tr key={`${product.name ?? "sans-nom"}-${index}`} className="border-t border-border transition-colors hover:bg-surface/40">
                <td className="px-5 py-3">
                  <span className="font-medium">{productName(product)}</span>
                  {product.missing.length > 0 && <span className="block text-xs text-muted-foreground">À compléter : {product.missing.join(", ")}</span>}
                </td>
                <td className="px-3 py-3 text-right tabular-nums">{money(product.price)}</td>
                <td className="px-3 py-3 text-right tabular-nums">
                  {product.stock_quantity === 0 ? <span className="rounded-full bg-danger/10 px-2 py-0.5 text-xs font-medium text-danger">Rupture</span> : product.stock_quantity === null ? "non renseigné" : number.format(product.stock_quantity)}
                </td>
                <td className="px-3 py-3 text-right tabular-nums">{count(product.instagram_views)}</td>
                <td className="px-3 py-3 text-right tabular-nums">{count(product.instagram_likes)}</td>
                <td className="px-3 py-3 text-right tabular-nums">{count(product.instagram_comments)}</td>
                <td className="px-3 py-3 text-right tabular-nums">{count(product.instagram_shares)}</td>
                <td className="px-5 py-3 text-right tabular-nums">{formatRate(product.engagement_rate)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/* ---------- Quick actions ---------- */

const ACTIONS = [
  { to: "/app/business", title: "Ma boutique", text: "Profil, produits, prix, stocks et statistiques Instagram.", icon: Store },
  { to: "/app/copilot", title: "Marketing Copilot", text: "Posez vos questions marketing sur vos produits.", icon: Bot },
  { to: "/app/strategy", title: "Strategy Lab", text: "Analyse, recommandations et campagne sur 7 jours.", icon: Target },
] as const;

function QuickActions() {
  return (
    <section aria-label="Accès rapides" className="space-y-4">
      <SectionTitle title="Accès rapides" />
      <div className="grid gap-4 md:grid-cols-3">
        {ACTIONS.map(({ to, title, text, icon: Icon }) => (
          <Link key={to} to={to}
            className={cn(surface, "group flex items-start gap-4 p-5 transition-all duration-300 hover:-translate-y-0.5 hover:border-brand/40 hover:shadow-[var(--shadow-raised)]")}>
            <span className="inline-flex size-10 shrink-0 items-center justify-center rounded-xl bg-accent text-brand-strong transition-colors group-hover:bg-primary group-hover:text-primary-foreground">
              <Icon className="size-5" aria-hidden="true" />
            </span>
            <span className="min-w-0 flex-1">
              <span className="flex items-center justify-between gap-2 font-semibold tracking-tight">
                {title}
                <ArrowUpRight className="size-4 text-muted-foreground transition-transform duration-300 group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-brand-strong" aria-hidden="true" />
              </span>
              <span className="mt-1 block text-sm text-muted-foreground">{text}</span>
            </span>
          </Link>
        ))}
      </div>
    </section>
  );
}

/* ---------- Page ---------- */

function Loading() {
  return (
    <div className="space-y-6" role="status" aria-label="Chargement du tableau de bord">
      <SkeletonBlock className="h-52 rounded-[calc(var(--radius-card)+4px)]" />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{[0, 1, 2, 3].map((i) => <SkeletonBlock key={i} className="h-36" />)}</div>
      <div className="grid gap-4 lg:grid-cols-2">{[0, 1].map((i) => <SkeletonBlock key={i} className="h-72" />)}</div>
    </div>
  );
}

export function DashboardPage() {
  const dashboard = useDashboard();
  const health = useHealth();
  const data = dashboard.data;
  const catalogue = data?.catalogue;

  return (
    <div className="space-y-8">
      <h1 className="sr-only">Dashboard</h1>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">Vue d'ensemble de votre boutique, de votre catalogue, du Copilot et du Strategy Lab.</p>
        <Button variant="secondary" size="sm" onClick={() => void dashboard.refetch()} disabled={dashboard.isFetching}>
          <RefreshCw className={dashboard.isFetching ? "animate-spin" : undefined} />
          Actualiser
        </Button>
      </div>

      {health.data?.authentication === "disabled" && (
        <Alert tone="warning" title="Comptes non isolés">
          L'API fonctionne sans SHOPPILOT_AUTH=1 : tous les comptes partagent la même boutique. Activez
          SHOPPILOT_AUTH=1 pour que chaque compte ait ses propres données.
        </Alert>
      )}

      {dashboard.isPending ? (
        <Loading />
      ) : dashboard.isError || !data || data.status !== "ok" || !catalogue ? (
        <Alert tone="error" title="Tableau de bord indisponible">
          {dashboard.error?.message ?? data?.error?.message ?? "Le tableau de bord n'a pas pu être chargé."}
        </Alert>
      ) : (
        <>
          <Welcome data={data} />
          <KeyMetrics catalogue={catalogue} />

          <section aria-label="Analyses" className="space-y-4">
            <SectionTitle title="Analyses du catalogue" description="Données saisies dans Ma boutique, sans historique ni ventes simulées." />
            {catalogue.saved_products === 0 ? (
              <div className={cn(surface, "flex flex-col items-center px-6 py-12 text-center")}>
                <span className="inline-flex size-12 items-center justify-center rounded-full bg-surface text-muted-foreground"><Package className="size-6" aria-hidden="true" /></span>
                <p className="mt-4 font-semibold">Aucun produit enregistré</p>
                <p className="mt-1 max-w-md text-sm text-muted-foreground">Complétez le nom, le prix, le stock et les statistiques Instagram de vos produits dans Ma boutique pour voir les graphiques.</p>
                <Button asChild variant="secondary" size="sm" className="mt-5"><Link to="/app/business">Ouvrir Ma boutique<ArrowUpRight /></Link></Button>
              </div>
            ) : (
              <div className="grid gap-4 lg:grid-cols-2 [&>*]:min-w-0">
                <StockChart catalogue={catalogue} />
                <PriceChart catalogue={catalogue} />
                <EngagementChart catalogue={catalogue} />
              </div>
            )}
          </section>

          <section aria-label="Recommandations" className="space-y-4">
            <SectionTitle title="Intelligence marketing" description="Recommandations du Strategy Agent et faits tirés de vos données." />
            <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
              <StrategyInsights data={data} />
              <CatalogueFacts data={data} />
            </div>
          </section>

          {catalogue.saved_products > 0 && <ProductsTable catalogue={catalogue} />}
          <QuickActions />
        </>
      )}

      <p className="flex items-center gap-2 text-xs text-muted-foreground">
        <TriangleAlert className="size-4 shrink-0" aria-hidden="true" />
        Seules vos données enregistrées sont affichées ici. Les ventes de la simulation Olist utilisées par le Strategy Lab
        ne sont pas vos ventes réelles et n'apparaissent pas sur ce tableau de bord.
      </p>
    </div>
  );
}
