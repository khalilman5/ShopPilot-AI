import { AlertTriangle, Boxes, CircleDashed, Database, RotateCcw, Save } from "lucide-react";
import * as React from "react";

import type { SimulationWeek } from "@/api/business";
import type { ApiError } from "@/api/errors";
import { useBusinessCatalogue, useSaveBusinessCatalogue } from "@/api/queries/business";
import type { CatalogueProduct, OptionsResponse } from "@/api/types";
import { EmptyState } from "@/components/feedback/empty-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { SkeletonBlock, Spinner } from "@/components/ui/spinner";
import { cn } from "@/lib/utils";
import {
  type CatalogueRowValues,
  cellError,
  formatRate,
  formatWeek,
  sameRow,
  toRowInput,
  toRowValues,
} from "./catalogue-model";
import { SectionCard } from "./section-card";

const COLUMNS: { field: Exclude<keyof CatalogueRowValues, "product_id" | "name">; label: string; mode: "numeric" | "decimal" }[] = [
  { field: "stock_quantity", label: "Stock", mode: "numeric" },
  { field: "price", label: "Prix (MAD)", mode: "decimal" },
  { field: "instagram_views", label: "Vues", mode: "numeric" },
  { field: "instagram_likes", label: "J'aime", mode: "numeric" },
  { field: "instagram_comments", label: "Commentaires", mode: "numeric" },
  { field: "instagram_shares", label: "Partages", mode: "numeric" },
];

function shortId(id: string) {
  return id.length > 10 ? `${id.slice(0, 8)}…` : id;
}

function ProductStatus({ product }: { product: CatalogueProduct }) {
  if (product.issue)
    return (
      <Badge className="border-[var(--warning-border)] bg-[var(--warning-bg)] text-foreground">
        <AlertTriangle className="size-3" aria-hidden="true" /> À corriger
      </Badge>
    );
  return product.saved ? (
    <Badge variant="available">Renseigné</Badge>
  ) : (
    <Badge variant="soon">
      <CircleDashed className="size-3" aria-hidden="true" /> À compléter
    </Badge>
  );
}

function CatalogueTable({
  products,
  week,
  justSaved,
  onSavedChange,
}: {
  products: readonly CatalogueProduct[];
  week: SimulationWeek;
  /** Kept by the parent: the table is rebuilt from the backend's answer after a save. */
  justSaved: boolean;
  onSavedChange: (saved: boolean) => void;
}) {
  const initial = React.useMemo(() => products.map(toRowValues), [products]);
  const [rows, setRows] = React.useState(initial);
  const [rowErrors, setRowErrors] = React.useState<Record<string, string>>({});
  const save = useSaveBusinessCatalogue();

  const changed = rows.filter((row, index) => !sameRow(row, initial[index]!));
  const cellErrors = rows.map((row) =>
    Object.fromEntries(
      (Object.keys(row) as (keyof CatalogueRowValues)[])
        .map((field) => [field, cellError(field, row[field])] as const)
        .filter(([, error]) => error),
    ),
  );
  const hasCellErrors = rows.some((row, index) => !sameRow(row, initial[index]!) && Object.keys(cellErrors[index]!).length > 0);

  const update = (index: number, field: keyof CatalogueRowValues, value: string) => {
    onSavedChange(false);
    setRows((current) => current.map((row, i) => (i === index ? { ...row, [field]: value } : row)));
    const id = rows[index]?.product_id;
    if (id && rowErrors[id])
      setRowErrors((current) => {
        const next = { ...current };
        delete next[id];
        return next;
      });
  };

  const submit = async () => {
    onSavedChange(false);
    setRowErrors({});
    // Only the rows the merchant changed are sent: untouched products stay as they are.
    const sent = changed.map(toRowInput);
    try {
      await save.mutateAsync({ simulation_week: week, rows: sent });
      onSavedChange(true);
    } catch (error) {
      const apiError = error as ApiError;
      const index = /^rows\.(\d+)/.exec(apiError.field ?? "")?.[1];
      const product = index === undefined ? undefined : sent[Number(index)];
      if (product) setRowErrors({ [product.product_id]: apiError.message });
    }
  };

  return (
    <div className="space-y-4">
      <div className="relative -mx-5 overflow-x-auto sm:-mx-6">
        <table className="w-full min-w-[60rem] border-separate border-spacing-0 text-sm">
          <caption className="sr-only">Produits de la semaine simulée et informations saisies par la boutique</caption>
          <thead>
            <tr className="text-left text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              <th scope="col" className="sticky left-0 z-[1] border-b border-border bg-card py-2.5 pl-5 pr-3 sm:pl-6">
                Produit
              </th>
              {COLUMNS.map((column) => (
                <th key={column.field} scope="col" className="border-b border-border px-2 py-2.5">
                  {column.label}
                </th>
              ))}
              <th scope="col" className="border-b border-border px-2 py-2.5 pr-5 sm:pr-6">
                Engagement
              </th>
            </tr>
          </thead>
          <tbody>
            {products.map((product, index) => {
              const row = rows[index]!;
              const rowChanged = !sameRow(row, initial[index]!);
              const serverError = rowErrors[product.product_id];
              return (
                <React.Fragment key={product.product_id}>
                  <tr className={cn("align-top", rowChanged && "bg-accent/35")}>
                    <th scope="row" className="sticky left-0 z-[1] w-72 border-b border-border bg-card py-3 pl-5 pr-3 text-left font-normal sm:pl-6">
                      <label className="sr-only" htmlFor={`name-${product.product_id}`}>
                        Nom du produit {shortId(product.product_id)}
                      </label>
                      <Input
                        id={`name-${product.product_id}`}
                        value={row.name}
                        onChange={(event) => update(index, "name", event.target.value)}
                        aria-invalid={cellErrors[index]!.name ? true : undefined}
                        className={cn("h-9", product.name_is_default && row.name === product.name && "text-muted-foreground")}
                      />
                      <div className="mt-1.5 flex flex-wrap items-center gap-2">
                        <ProductStatus product={product} />
                        <span className="font-mono text-[11px] text-muted-foreground" title={product.product_id}>
                          Réf. {shortId(product.product_id)}
                        </span>
                      </div>
                      {rowChanged && cellErrors[index]!.name && <p className="mt-1 text-xs text-danger">{cellErrors[index]!.name}</p>}
                    </th>
                    {COLUMNS.map((column) => {
                      const error = rowChanged ? cellErrors[index]![column.field] : undefined;
                      return (
                        <td key={column.field} className="border-b border-border px-2 py-3">
                          <label className="sr-only" htmlFor={`${column.field}-${product.product_id}`}>
                            {column.label} de {row.name || shortId(product.product_id)}
                          </label>
                          <Input
                            id={`${column.field}-${product.product_id}`}
                            inputMode={column.mode}
                            placeholder="—"
                            value={row[column.field]}
                            onChange={(event) => update(index, column.field, event.target.value)}
                            aria-invalid={error ? true : undefined}
                            className="h-9 w-24 tabular-nums"
                          />
                          {error && <p className="mt-1 text-[11px] text-danger">{error}</p>}
                        </td>
                      );
                    })}
                    <td className="border-b border-border px-2 py-3 pr-5 tabular-nums text-muted-foreground sm:pr-6">
                      <span className="inline-flex h-9 items-center">{formatRate(product.engagement_rate)}</span>
                    </td>
                  </tr>
                  {(serverError || product.issue) && (
                    <tr>
                      <td colSpan={COLUMNS.length + 2} className="border-b border-border px-5 pb-3 sm:px-6">
                        {serverError && <Alert tone="error">{serverError}</Alert>}
                        {!serverError && product.issue && (
                          <Alert tone="warning" title="Les valeurs enregistrées pour ce produit ne sont pas utilisées.">
                            {product.issue}
                          </Alert>
                        )}
                      </td>
                    </tr>
                  )}
                </React.Fragment>
              );
            })}
          </tbody>
        </table>
      </div>

      <p className="text-xs leading-relaxed text-muted-foreground">
        Une case vide signifie « non renseigné » : elle n'est jamais comptée comme 0. Un stock à 0 indique une rupture
        confirmée. Le taux d'engagement est calculé par ShopPilot à partir des statistiques enregistrées.
      </p>

      <div className="flex flex-col gap-3 rounded-[var(--radius-control)] border border-border bg-surface/60 p-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-h-5 text-sm" aria-live="polite">
          {save.isPending && <Spinner label="Enregistrement du catalogue…" />}
          {!save.isPending && save.isError && <span className="font-medium text-danger">{save.error.message}</span>}
          {!save.isPending && !save.isError && justSaved && changed.length === 0 && (
            <span className="font-medium text-brand-strong">Catalogue enregistré.</span>
          )}
          {!save.isPending && !save.isError && changed.length > 0 && (
            <span className="text-muted-foreground">
              {changed.length === 1 ? "1 produit modifié" : `${changed.length} produits modifiés`}, non enregistré
              {changed.length === 1 ? "" : "s"}.
            </span>
          )}
          {!save.isPending && !save.isError && !justSaved && changed.length === 0 && (
            <span className="text-muted-foreground">Aucune modification.</span>
          )}
        </div>
        <div className="flex gap-2">
          <Button
            variant="ghost"
            disabled={changed.length === 0 || save.isPending}
            onClick={() => {
              setRows(initial);
              setRowErrors({});
              save.reset();
            }}
          >
            <RotateCcw /> Annuler
          </Button>
          <Button onClick={() => void submit()} disabled={changed.length === 0 || hasCellErrors || save.isPending}>
            <Save /> Enregistrer le catalogue
          </Button>
        </div>
      </div>
    </div>
  );
}

function ExcludedProducts({ products }: { products: readonly CatalogueProduct[] }) {
  if (products.length === 0) return null;
  return (
    <details className="group rounded-[var(--radius-control)] border border-border p-4">
      <summary className="cursor-pointer text-sm font-medium">
        {products.length === 1
          ? "1 produit enregistré sans vente prévue cette semaine"
          : `${products.length} produits enregistrés sans vente prévue cette semaine`}
      </summary>
      <p className="mt-2 text-xs text-muted-foreground">
        Ils sont conservés, mais ne sont ni analysés ni modifiables pour la semaine choisie.
      </p>
      <ul className="mt-3 divide-y divide-border text-sm">
        {products.map((product) => (
          <li key={product.product_id} className="flex flex-wrap justify-between gap-2 py-2">
            <span>{product.name}</span>
            <span className="text-muted-foreground">
              Stock : {product.stock_quantity ?? "non renseigné"} · Prix : {product.price === null ? "non renseigné" : `${product.price} MAD`}
            </span>
          </li>
        ))}
      </ul>
    </details>
  );
}

export function CatalogueSection({ options }: { options: OptionsResponse }) {
  const weeks = options.simulation_weeks as SimulationWeek[];
  const [week, setWeek] = React.useState<SimulationWeek>(weeks[0] ?? "2018-06-16");
  const catalogue = useBusinessCatalogue(week);
  const [justSaved, setJustSaved] = React.useState(false);

  return (
    <SectionCard
      id="catalogue"
      number={4}
      title="Catalogue de produits"
      description="Complétez le nom, le stock, le prix et les statistiques Instagram de vos produits."
      aside={
        <label className="flex items-center gap-2 text-sm">
          <span className="text-muted-foreground">Semaine simulée</span>
          <Select value={week} onChange={(event) => {
              setWeek(event.target.value as SimulationWeek);
              setJustSaved(false);
            }} className="h-9 w-auto" aria-label="Semaine simulée">
            {weeks.map((value) => (
              <option key={value} value={value}>
                {formatWeek(value)}
              </option>
            ))}
          </Select>
        </label>
      }
    >
      <div className="space-y-5">
        <Alert tone="warning" title="Liste de produits issue d'une simulation">
          {catalogue.data?.notice?.demand_source ??
            "Les produits de la semaine viennent d'une simulation Olist (Brésil, 2018), pas des ventes de la boutique."}{" "}
          Seules les valeurs que vous saisissez sont les vôtres : aucun prix de la simulation n'est affiché ni repris.
        </Alert>

        {catalogue.isPending && (
          <div className="space-y-3" aria-label="Chargement du catalogue">
            <Spinner label="Chargement du catalogue…" />
            <SkeletonBlock className="h-14" />
            <SkeletonBlock className="h-14" />
            <SkeletonBlock className="h-14" />
          </div>
        )}

        {catalogue.isError && (
          <Alert tone="error" title="Le catalogue n'a pas pu être chargé.">
            <p>{catalogue.error.message}</p>
            <Button variant="secondary" size="sm" className="mt-3" onClick={() => void catalogue.refetch()}>
              Réessayer
            </Button>
          </Alert>
        )}

        {catalogue.isSuccess && catalogue.data.products.length === 0 && (
          <EmptyState icon={Boxes} title="Aucun produit pour cette semaine">
            La simulation ne prévoit aucune vente pour cette semaine dans la catégorie analysée.
          </EmptyState>
        )}

        {catalogue.isSuccess && catalogue.data.products.length > 0 && (
          <>
            <p className="flex items-center gap-2 text-sm text-muted-foreground">
              <Database className="size-4" aria-hidden="true" />
              {catalogue.data.products.length === 1
                ? "1 produit pour la semaine du "
                : `${catalogue.data.products.length} produits pour la semaine du `}
              {formatWeek(catalogue.data.simulation_week ?? week)}
            </p>
            {/* A new answer from the backend (load or save) resets the table to it. */}
            <CatalogueTable key={`${week}-${catalogue.dataUpdatedAt}`} products={catalogue.data.products}
              week={week}
              justSaved={justSaved}
              onSavedChange={setJustSaved}
            />
          </>
        )}

        {catalogue.isSuccess && <ExcludedProducts products={catalogue.data.excluded} />}
      </div>
    </SectionCard>
  );
}
