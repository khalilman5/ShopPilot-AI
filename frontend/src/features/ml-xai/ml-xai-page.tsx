import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { get, post } from "@/api/client";
import type { Schemas } from "@/api/types";
import { PageHeader } from "@/components/feedback/page-header";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";

const fields = [
  ["units_sold_last_7_days", "Ventes sur 7 jours", 3],
  ["units_sold_last_30_days", "Ventes sur 30 jours", 10],
  ["units_sold_last_90_days", "Ventes sur 90 jours", 25],
  ["price", "Prix médian (BRL)", 75],
  ["freight_value", "Frais de livraison médians (BRL)", 15],
] as const;
const labels: Record<string, string> = Object.fromEntries(fields.map(([key, label]) => [key, label]));
labels.product_category_name = "Catégorie du produit";
const number = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 4 });
const signed = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 4, signDisplay: "exceptZero" });

export function MlXaiPage() {
  const [error, setError] = useState("");
  const categories = useQuery({
    queryKey: ["ml-xai", "categories"],
    queryFn: () => get<string[]>("/api/ml-xai/categories"),
  });
  const forecast = useMutation({
    mutationFn: (scenario: Record<string, string | number>) => post<Schemas["Forecast"]>("/api/ml-xai/forecast", scenario),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const values = Object.fromEntries(fields.map(([key]) => [key, Number(form.get(key))]));
    if (values.units_sold_last_7_days! > values.units_sold_last_30_days! ||
        values.units_sold_last_30_days! > values.units_sold_last_90_days!) {
      setError("Vérifiez les ventes cumulées : 7 jours ≤ 30 jours ≤ 90 jours.");
      return;
    }
    setError("");
    forecast.mutate({ ...values, product_category_name: String(form.get("category")) });
  }

  const result = forecast.data;
  const effects = Object.entries(result?.contributions ?? {}).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
  const largest = effects[0];
  return (
    <div className="space-y-6">
      <PageHeader title="ML + XAI" description="Explorez les prévisions de ventes du modèle Olist et la contribution de chaque variable." />
      <Card className="space-y-4 p-6">
        <h2 className="text-lg font-semibold">Simuler les ventes d’un produit</h2>
        <p className="text-sm text-muted-foreground">Adaptez ce scénario d’exemple. Saisissez les unités vendues sur les trois périodes se terminant le même jour. Les montants sont en réaux brésiliens, la devise des données Olist.</p>
        <form onSubmit={submit} onChange={() => { forecast.reset(); setError(""); }}>
          <fieldset disabled={forecast.isPending} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {fields.map(([key, label, initial]) => (
              <label className="space-y-1 text-sm" key={key}>
                <span>{label}</span>
                <Input required type="number" name={key} min="0" step={key === "price" || key === "freight_value" ? "0.01" : "1"} defaultValue={initial} />
              </label>
            ))}
            <label className="space-y-1 text-sm">
              <span>Catégorie du produit</span>
              <Select name="category" required disabled={!categories.data} defaultValue="other">
                {categories.data?.map(value => <option key={value} value={value}>{value === "other" ? "Autre" : value.replaceAll("_", " ")}</option>)}
              </Select>
            </label>
          </fieldset>
          {categories.isError && <p role="alert">Chargement des catégories impossible. <button type="button" className="underline" onClick={() => categories.refetch()}>Réessayer</button></p>}
          {(error || forecast.isError) && <p role="alert" className="mt-4 text-danger">{error || "La prévision a échoué. Réessayez."}</p>}
          <Button type="submit" className="mt-5" disabled={!categories.data || forecast.isPending}>{forecast.isPending ? "Calcul en cours…" : "Calculer et expliquer"}</Button>
        </form>
      </Card>
      {result && <Card className="space-y-4 p-6" aria-live="polite">
        <h2 className="text-lg font-semibold">Prévision sur les 7 prochains jours</h2>
        <p><strong className="text-3xl">{number.format(result.predicted_units)}</strong> unités estimées</p>
        <h3 className="font-semibold">Comment le modèle obtient cette prévision</h3>
        <p className="text-sm text-muted-foreground">Le modèle part de {number.format(result.baseline)} unités. Chaque contribution SHAP indique combien une variable ajoute ou retranche pour ce scénario.</p>
        {largest && largest[1] !== 0 && <p className="text-sm">
          Le facteur qui pèse le plus est « {labels[largest[0]]} ». Il {largest[1] > 0 ? "augmente" : "réduit"} l’estimation de {number.format(Math.abs(largest[1]))} unités.
        </p>}
        <dl className="divide-y divide-border">
          {effects.map(([key, value]) =>
            <div key={key} className="flex justify-between gap-4 py-2 text-sm">
              <dt>{labels[key]}</dt><dd className="tabular-nums">{signed.format(value)} unités</dd>
            </div>
          )}
        </dl>
        {result.raw_prediction < 0 && <p>Le total brut est de {number.format(result.raw_prediction)} unités. Le modèle ramène la prévision à zéro.</p>}
      </Card>}
    </div>
  );
}
