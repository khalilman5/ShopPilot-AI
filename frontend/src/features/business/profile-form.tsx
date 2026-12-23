import { zodResolver } from "@hookform/resolvers/zod";
import { RotateCcw, Save } from "lucide-react";
import * as React from "react";
import { useForm, useWatch } from "react-hook-form";

import { useSaveBusinessProfile } from "@/api/queries/business";
import type { OptionsResponse, ProfileResponse } from "@/api/types";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ChoiceChip, Field, FieldSet } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { ChannelsPanel } from "./channels-panel";
import {
  formFieldFor,
  profileFormSchema,
  type ProfileFormValues,
  toFormValues,
  toProfileInput,
  WEIGHT_DEFAULT,
  WEIGHT_MAX,
  WEIGHT_MIN,
  type YesNo,
} from "./profile-model";
import { SectionCard } from "./section-card";

const YES_NO: { value: YesNo; label: string }[] = [
  { value: "unknown", label: "Non renseigné" },
  { value: "yes", label: "Oui" },
  { value: "no", label: "Non" },
];

function Counter({ value, limit }: { value: string; limit: number | undefined }) {
  if (!limit) return null;
  return (
    <span className="tabular-nums">
      {value.length}/{limit}
    </span>
  );
}

export function ProfileForm({ options, profile }: { options: OptionsResponse; profile: ProfileResponse }) {
  const limits = options.text_limits;
  const saved = profile.state === "saved" ? profile.profile ?? null : null;
  const schema = React.useMemo(() => profileFormSchema(limits), [limits]);
  const allObjectives = React.useMemo(() => options.objectives.map((objective) => objective.value), [options.objectives]);
  const form = useForm<ProfileFormValues>({
    resolver: zodResolver(schema) as never,
    defaultValues: toFormValues(saved, allObjectives),
    mode: "onBlur",
  });
  const { register, handleSubmit, formState, reset, setError, setValue, control } = form;
  const save = useSaveBusinessProfile();
  const [justSaved, setJustSaved] = React.useState(false);

  // A new saved profile (after a save or a refresh) becomes the form's reference.
  React.useEffect(() => {
    reset(toFormValues(saved, allObjectives));
  }, [saved, allObjectives, reset]);

  const values = useWatch({ control });
  const watchedObjectives = values.objectives;
  const objectives = React.useMemo(() => watchedObjectives ?? [], [watchedObjectives]);
  const noChannel = values.no_channel ?? false;

  const onSubmit = handleSubmit(async (formValues) => {
    form.clearErrors("root");
    setJustSaved(false);
    try {
      await save.mutateAsync(toProfileInput(formValues));
      setJustSaved(true);
    } catch (error) {
      const apiError = error as { field?: string | null; message?: string };
      const field = formFieldFor(apiError.field ?? null);
      if (field) setError(field, { type: "server", message: apiError.message });
      setError("root.server", { type: "server", message: apiError.message ?? "Le profil n'a pas pu être enregistré." });
    }
  });

  const errors = formState.errors;
  const dirty = formState.isDirty;
  const message = (field: keyof ProfileFormValues) => errors[field]?.message as string | undefined;

  return (
    <form onSubmit={onSubmit} noValidate aria-label="Profil de la boutique" className="space-y-6">
      <SectionCard
        id="informations"
        number={1}
        title="Informations générales"
        description="Ce qui identifie votre boutique."
      >
        <div className="grid gap-5 md:grid-cols-2">
          <Field id="business_name" label="Nom de la boutique" error={message("business_name")} hint={<Counter value={values.business_name ?? ""} limit={limits.business_name} />}>
            <Input autoComplete="organization" maxLength={limits.business_name} {...register("business_name")} />
          </Field>
          <Field id="city" label="Ville" optional error={message("city")} hint="Sert à personnaliser les actions locales.">
            <Input autoComplete="address-level2" placeholder="Ex. : Fès, Rabat, Casablanca" maxLength={limits.city} {...register("city")} />
          </Field>
          <Field id="business_type" label="Type d'activité" optional error={message("business_type")}>
            <Select {...register("business_type")}>
              <option value="">Non renseigné</option>
              {options.business_types.map((type) => (
                <option key={type.value} value={type.value}>
                  {type.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field id="sector" label="Secteur ou spécialité" optional error={message("sector")}>
            <Input placeholder="Ex. : sacs à main, cosmétiques naturels" maxLength={limits.sector} {...register("sector")} />
          </Field>
          <Field
            id="description"
            label="Description de la boutique"
            optional
            className="md:col-span-2"
            error={message("description")}
            hint={
              <span className="flex justify-between gap-4">
                <span>Ce texte peut être transmis au modèle d'IA lors d'une génération : n'y inscrivez aucune donnée personnelle de clients.</span>
                <Counter value={values.description ?? ""} limit={limits.description} />
              </span>
            }
          >
            <Textarea rows={3} maxLength={limits.description} {...register("description")} />
          </Field>
          <FieldSet legend="Langue préférée" error={message("preferred_language")}>
            <div className="flex flex-wrap gap-2">
              {options.languages.map((language) => (
                <ChoiceChip key={language.value} type="radio" value={language.value} label={language.label} {...register("preferred_language")} />
              ))}
            </div>
          </FieldSet>
        </div>
      </SectionCard>

      <SectionCard id="activite" number={2} title="Activité et clientèle" description="Ce qui conditionne certains canaux et le ton des campagnes.">
        <div className="grid gap-5 md:grid-cols-2">
          <FieldSet legend="La boutique a-t-elle un magasin physique ?" error={message("has_physical_store")}>
            <div className="flex flex-wrap gap-2">
              {YES_NO.map((choice) => (
                <ChoiceChip key={choice.value} type="radio" value={choice.value} label={choice.label} {...register("has_physical_store")} />
              ))}
            </div>
          </FieldSet>
          <FieldSet
            legend="Disposez-vous d'une liste de contacts clients ?"
            hint="Numéros WhatsApp ou adresses e-mail de clients ayant accepté d'être contactés."
            error={message("has_customer_contacts")}
          >
            <div className="flex flex-wrap gap-2">
              {YES_NO.map((choice) => (
                <ChoiceChip key={choice.value} type="radio" value={choice.value} label={choice.label} {...register("has_customer_contacts")} />
              ))}
            </div>
          </FieldSet>
          <Field
            id="target_customers"
            label="Clientèle visée"
            optional
            className="md:col-span-2"
            error={message("target_customers")}
            hint={<Counter value={values.target_customers ?? ""} limit={limits.target_customers} />}
          >
            <Textarea rows={2} placeholder="Ex. : femmes actives de 25 à 40 ans, à Fès" maxLength={limits.target_customers} {...register("target_customers")} />
          </Field>
          <label className="flex items-start gap-3 text-sm md:col-span-2">
            <input type="checkbox" className="mt-0.5 size-4 accent-[var(--brand-emerald)]" {...register("target_customers_real")} />
            <span>
              Cette description vient de données réelles sur mes clients
              <span className="block text-xs text-muted-foreground">
                Sinon, elle est traitée comme une hypothèse, non vérifiée.
              </span>
            </span>
          </label>
        </div>
      </SectionCard>

      <SectionCard id="objectifs" number={3} title="Objectifs et canaux marketing" description="Ce que vous cherchez à obtenir, et avec quels moyens.">
        <div className="space-y-7">
          <FieldSet legend="Vos objectifs commerciaux" error={message("objectives")}>
            <div className="flex flex-wrap gap-2">
              {options.objectives.map((objective) => (
                <ChoiceChip key={objective.value} value={objective.value} label={objective.label} {...register("objectives")} />
              ))}
            </div>
          </FieldSet>

          {objectives.length > 0 && (
            <FieldSet legend="Importance de chaque objectif" hint="De 1 (secondaire) à 10 (essentiel)." error={errors.weights?.message as string | undefined}>
              <div className="grid gap-4 md:grid-cols-2">
                {options.objectives
                  .filter((objective) => objectives.includes(objective.value as never))
                  .map((objective) => {
                    const id = `weight-${objective.value}`;
                    const current = values.weights?.[objective.value as keyof ProfileFormValues["weights"]] ?? WEIGHT_DEFAULT;
                    return (
                      <div key={objective.value} className="rounded-[var(--radius-control)] border border-border p-3">
                        <div className="flex items-center justify-between text-sm">
                          <label htmlFor={id} className="font-medium">
                            {objective.label}
                          </label>
                          <output htmlFor={id} className="tabular-nums font-semibold text-brand-strong">
                            {current}
                          </output>
                        </div>
                        <input
                          id={id}
                          type="range"
                          min={WEIGHT_MIN}
                          max={WEIGHT_MAX}
                          step={1}
                          className="mt-2 w-full accent-[var(--brand-emerald)]"
                          {...register(`weights.${objective.value as "increase_sales"}`, { valueAsNumber: true })}
                        />
                      </div>
                    );
                  })}
              </div>
            </FieldSet>
          )}

          <div className="grid gap-5 md:grid-cols-2">
            <Field
              id="budget_mad"
              label="Budget marketing disponible (MAD)"
              error={message("budget_mad")}
              hint="0 si vous n'avez pas de budget. Il est enregistré mais n'est pas utilisé par les campagnes générées pour le moment."
            >
              <Input inputMode="decimal" placeholder="Ex. : 500" {...register("budget_mad")} />
            </Field>
            <Field id="available_minutes" label="Temps disponible par semaine (minutes)" error={message("available_minutes")} hint="Le temps que vous pouvez consacrer au marketing.">
              <Input inputMode="numeric" placeholder="Ex. : 120" {...register("available_minutes")} />
            </Field>
          </div>

          <FieldSet
            legend="Canaux marketing déjà utilisés"
            hint={noChannel ? "Aucun canal utilisé pour le moment." : "Sans choix ni case cochée, l'information reste « non renseignée »."}
            error={message("channels")}
          >
            <div className="flex flex-wrap gap-2">
              {options.channels.map((channel) => (
                <ChoiceChip key={channel.value} value={channel.value} label={channel.label} disabled={noChannel} {...register("channels")} />
              ))}
            </div>
            <label className="mt-1 flex items-center gap-3 text-sm">
              <input
                type="checkbox"
                className="size-4 accent-[var(--brand-emerald)]"
                {...register("no_channel", {
                  onChange: (event: React.ChangeEvent<HTMLInputElement>) => {
                    if (event.target.checked) setValue("channels", [], { shouldDirty: true });
                  },
                })}
              />
              Je n'utilise aucun canal marketing pour le moment
            </label>
          </FieldSet>

          <div className="border-t border-border pt-6">
            <ChannelsPanel profileSaved={saved !== null} />
          </div>
        </div>
      </SectionCard>

      {formState.submitCount > 0 && Object.keys(errors).some((key) => key !== "root") && !save.isPending && (
        <Alert tone="error" title="Certaines informations sont à corriger.">
          Les champs concernés sont signalés en rouge.
        </Alert>
      )}
      {/* The save bar follows the scroll only while there is something to save. */}
      <div className={dirty || save.isPending ? "sticky bottom-3 z-10" : undefined}>
        <div className="flex flex-col gap-3 rounded-[var(--radius-card)] border border-border bg-card/95 p-3 shadow-[var(--shadow-raised)] backdrop-blur sm:flex-row sm:items-center sm:justify-between sm:px-4">
          <div className="min-h-5 text-sm" aria-live="polite">
            {save.isPending && <Spinner label="Enregistrement du profil…" />}
            {!save.isPending && errors.root?.server && (
              <span className="font-medium text-danger">{errors.root.server.message}</span>
            )}
            {!save.isPending && !errors.root?.server && justSaved && !dirty && (
              <span className="font-medium text-brand-strong">Profil enregistré.</span>
            )}
            {!save.isPending && !errors.root?.server && dirty && (
              <span className="text-muted-foreground">Modifications non enregistrées.</span>
            )}
            {!save.isPending && !errors.root?.server && !dirty && !justSaved && (
              <span className="text-muted-foreground">{saved ? "Aucune modification." : "Profil pas encore enregistré."}</span>
            )}
          </div>
          <div className="flex gap-2">
            <Button
              variant="ghost"
              disabled={!dirty || save.isPending}
              onClick={() => {
                reset(toFormValues(saved, allObjectives));
                setJustSaved(false);
              }}
            >
              <RotateCcw /> Annuler
            </Button>
            <Button type="submit" disabled={save.isPending || (!dirty && saved !== null)}>
              <Save /> Enregistrer le profil
            </Button>
          </div>
        </div>
      </div>
    </form>
  );
}
