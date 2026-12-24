import { useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

import { cn } from "@/lib/utils";
import type { Catalogue, EngagementRow } from "./dashboard-model";
import { engagement, priceComparison, stockDistribution } from "./dashboard-model";

const number = new Intl.NumberFormat("fr-FR");
const percent = new Intl.NumberFormat("fr-FR", { style: "percent", maximumFractionDigits: 0 });

/** Brand-led palette (emerald, forest, teal, amber, sage): readable in light and dark themes. */
const SERIES = ["#26966a", "#1f5c46", "#2a9d9b", "#d29b2b", "#7f9c8c", "#4f7cac"];

const tooltipStyle = {
  background: "var(--card)",
  border: "1px solid var(--border)",
  borderRadius: 12,
  color: "var(--foreground)",
  boxShadow: "0 12px 32px -12px rgb(var(--shadow-color) / 0.35)",
  fontSize: 12,
} as const;
const axisTick = { fill: "var(--muted-foreground)", fontSize: 12 };

/** Chart frame: title, source line, the chart (hidden from screen readers) and its data table. */
function ChartCard({ title, source, children, table, className, controls }: {
  title: string;
  source: string;
  children: React.ReactNode;
  table: React.ReactNode;
  className?: string;
  controls?: React.ReactNode; // Interactive controls stay outside the aria-hidden chart
}) {
  return (
    <figure className={cn("group rounded-[var(--radius-card)] border border-border bg-card p-5 shadow-[var(--shadow-card)] transition-shadow duration-300 hover:shadow-[var(--shadow-raised)]", className)}>
      <figcaption className="mb-4">
        <h3 className="text-sm font-semibold tracking-tight">{title}</h3>
        <p className="mt-0.5 text-xs text-muted-foreground">{source}</p>
      </figcaption>
      {controls}
      <div aria-hidden="true">{children}</div>
      <div className="sr-only">{table}</div>
    </figure>
  );
}

function EmptyChart({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex h-56 items-center justify-center rounded-xl border border-dashed border-border bg-surface/40 px-6 text-center text-sm text-muted-foreground">
      {children}
    </div>
  );
}

export function StockChart({ catalogue }: { catalogue: Catalogue }) {
  const data = stockDistribution(catalogue);
  const total = data.reduce((sum, row) => sum + row.stock, 0);
  return (
    <ChartCard
      title="Répartition du stock"
      source="Stocks saisis dans Ma boutique"
      table={
        <table>
          <caption>Répartition du stock par produit</caption>
          <tbody>{data.map((row) => <tr key={row.name}><th scope="row">{row.name}</th><td>{number.format(row.stock)} unités ({percent.format(row.share)})</td></tr>)}</tbody>
        </table>
      }
    >
      {data.length === 0 || total === 0 ? (
        <EmptyChart>Aucun stock renseigné pour vos produits.</EmptyChart>
      ) : (
        <div className="grid items-center gap-4 sm:grid-cols-[minmax(0,1fr)_auto]">
          <div className="relative h-56">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={data} dataKey="stock" nameKey="name" innerRadius="62%" outerRadius="92%" paddingAngle={2} stroke="var(--card)" strokeWidth={2}
                  animationDuration={700}>
                  {data.map((row, index) => <Cell key={row.name} fill={SERIES[index % SERIES.length]} />)}
                </Pie>
                <Tooltip contentStyle={tooltipStyle} formatter={(value, name) => [`${number.format(Number(value))} unités`, String(name)]} />
              </PieChart>
            </ResponsiveContainer>
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
              <span className="text-2xl font-semibold tabular-nums tracking-tight">{number.format(total)}</span>
              <span className="text-xs text-muted-foreground">unités</span>
            </div>
          </div>
          <ul className="space-y-2 text-sm">
            {data.map((row, index) => (
              <li key={row.name} className="flex items-center gap-2">
                <span className="size-2.5 shrink-0 rounded-full" style={{ background: SERIES[index % SERIES.length] }} />
                <span className="min-w-0 flex-1 truncate">{row.name}</span>
                <span className="tabular-nums text-muted-foreground">{percent.format(row.share)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </ChartCard>
  );
}

export function PriceChart({ catalogue }: { catalogue: Catalogue }) {
  const data = priceComparison(catalogue);
  return (
    <ChartCard
      title="Comparaison des prix"
      source="Prix saisis dans Ma boutique, en MAD"
      table={
        <table>
          <caption>Prix par produit</caption>
          <tbody>{data.map((row) => <tr key={row.name}><th scope="row">{row.name}</th><td>{number.format(row.price)} MAD</td></tr>)}</tbody>
        </table>
      }
    >
      {data.length === 0 ? (
        <EmptyChart>Aucun prix renseigné pour vos produits.</EmptyChart>
      ) : (
        <div style={{ height: Math.max(180, data.length * 48 + 24) }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} layout="vertical" margin={{ top: 0, right: 72, bottom: 0, left: 4 }}>
              <defs>
                <linearGradient id="price-bar" x1="0" y1="0" x2="1" y2="0">
                  <stop offset="0%" stopColor="#1f5c46" />
                  <stop offset="100%" stopColor="#26966a" />
                </linearGradient>
              </defs>
              <CartesianGrid horizontal={false} stroke="var(--border)" strokeDasharray="3 3" />
              <XAxis type="number" tick={axisTick} axisLine={false} tickLine={false} />
              <YAxis type="category" dataKey="name" width={130} tick={{ ...axisTick, fill: "var(--foreground)" }} axisLine={false} tickLine={false} />
              <Tooltip cursor={{ fill: "var(--surface)" }} contentStyle={tooltipStyle} formatter={(value) => [`${number.format(Number(value))} MAD`, "Prix"]} />
              <Bar dataKey="price" fill="url(#price-bar)" radius={[0, 8, 8, 0]} barSize={20} animationDuration={700}
                label={{ position: "right", fill: "var(--foreground)", fontSize: 12, formatter: (value: unknown) => `${number.format(Number(value))} MAD` }} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </ChartCard>
  );
}

const INTERACTIONS = [
  { key: "likes", label: "J'aime", color: SERIES[0] },
  { key: "comments", label: "Commentaires", color: SERIES[2] },
  { key: "shares", label: "Partages", color: SERIES[3] },
] as const;

type Metric = "interactions" | "views";

export function EngagementChart({ catalogue }: { catalogue: Catalogue }) {
  const [metric, setMetric] = useState<Metric>("interactions");
  const data: EngagementRow[] = engagement(catalogue);
  const formatRate = (rate: number | null) => (rate === null ? "—" : `${new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 }).format(rate)} %`);
  const controls = data.length > 0 && (
    <div role="group" aria-label="Statistique affichée" className="mb-3 inline-flex rounded-[var(--radius-control)] border border-border bg-surface/60 p-0.5 text-xs font-medium">
      {(["interactions", "views"] as const).map((value) => (
        <button key={value} type="button" onClick={() => setMetric(value)} aria-pressed={metric === value}
          className={cn("rounded-lg px-3 py-1.5 transition-colors", metric === value ? "bg-card text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground")}>
          {value === "interactions" ? "Interactions" : "Vues"}
        </button>
      ))}
    </div>
  );
  return (
    <ChartCard
      controls={controls}
      className="lg:col-span-2"
      title="Engagement Instagram par produit"
      source="Statistiques saisies dans Ma boutique · les vues et les j'aime ne sont pas des ventes"
      table={
        <table>
          <caption>Statistiques Instagram par produit</caption>
          <thead><tr><th>Produit</th><th>Vues</th><th>J'aime</th><th>Commentaires</th><th>Partages</th><th>Taux d'engagement</th></tr></thead>
          <tbody>
            {data.map((row) => (
              <tr key={row.name}><th scope="row">{row.name}</th><td>{row.views ?? "—"}</td><td>{row.likes ?? "—"}</td><td>{row.comments ?? "—"}</td><td>{row.shares ?? "—"}</td><td>{formatRate(row.rate)}</td></tr>
            ))}
          </tbody>
        </table>
      }
    >
      {data.length === 0 ? (
        <EmptyChart>Aucune statistique Instagram enregistrée. Ajoutez les vues, j'aime, commentaires et partages dans Ma boutique.</EmptyChart>
      ) : (
        <>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -12 }} barGap={4}>
                <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="3 3" />
                <XAxis dataKey="name" tick={{ ...axisTick, fill: "var(--foreground)" }} axisLine={false} tickLine={false} interval={0}
                  tickFormatter={(name: string) => (data.length > 3 && name.length > 12 ? `${name.slice(0, 11)}…` : name)} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} allowDecimals={false} />
                <Tooltip cursor={{ fill: "var(--surface)" }} contentStyle={tooltipStyle}
                  formatter={(value, name) => [number.format(Number(value)), String(name)]} />
                <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 12, paddingTop: 8 }} />
                {metric === "views" ? (
                  <Bar dataKey="views" name="Vues" fill={SERIES[1]} radius={[6, 6, 0, 0]} maxBarSize={44} animationDuration={600} />
                ) : (
                  INTERACTIONS.map((series) => (
                    <Bar key={series.key} dataKey={series.key} name={series.label} fill={series.color} radius={[6, 6, 0, 0]} maxBarSize={28} animationDuration={600} />
                  ))
                )}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </>
      )}
    </ChartCard>
  );
}
