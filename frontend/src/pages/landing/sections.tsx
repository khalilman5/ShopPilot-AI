import { ArrowRight, Compass, Eye, MessageSquareText, Settings2, ShieldCheck, Sparkles, Target, TrendingUp } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { Link } from "react-router";

import { PRODUCT_MODULES, STATUS_LABELS } from "@/app/modules";
import { Reveal } from "@/components/motion/reveal";
import { staggerContainer, staggerItem } from "@/components/motion/variants";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

function SectionHeading({ eyebrow, title, text }: { eyebrow: string; title: string; text?: string }) {
  return (
    <Reveal className="mx-auto max-w-2xl text-center">
      <p className="text-sm font-semibold text-brand-strong">{eyebrow}</p>
      <h2 className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl">{title}</h2>
      {text && <p className="mt-4 text-base leading-relaxed text-muted-foreground">{text}</p>}
    </Reveal>
  );
}

export function Features() {
  const reduce = useReducedMotion();
  return (
    <section id="fonctionnalites" className="border-t border-border/70 bg-card/40 py-20 sm:py-24">
      <div className="mx-auto max-w-6xl px-4 sm:px-6">
        <SectionHeading
          eyebrow="Fonctionnalités"
          title="Six modules pour piloter votre marketing"
          text="ShopPilot AI se construit module par module. Les modules disponibles fonctionnent déjà ; les autres sont en cours de développement."
        />
        <motion.ul
          variants={staggerContainer}
          initial={reduce ? false : "hidden"}
          whileInView="visible"
          viewport={{ once: true, amount: 0.15 }}
          className="mt-14 grid gap-5 sm:grid-cols-2 lg:grid-cols-3"
        >
          {PRODUCT_MODULES.map((module) => {
            const available = module.status === "available";
            return (
              <motion.li
                key={module.id}
                variants={staggerItem}
                className="group relative flex flex-col rounded-[var(--radius-card)] border border-border bg-card p-6 shadow-[var(--shadow-card)] transition-[transform,box-shadow,border-color] duration-300 hover:-translate-y-0.5 hover:border-brand/30 hover:shadow-[var(--shadow-raised)]"
              >
                <div className="flex items-start justify-between gap-3">
                  <span
                    className={cn(
                      "inline-flex size-11 items-center justify-center rounded-xl",
                      available ? "bg-accent text-accent-foreground" : "bg-surface text-muted-foreground",
                    )}
                  >
                    <module.icon className="size-5" aria-hidden="true" />
                  </span>
                  <Badge variant={available ? "available" : "soon"}>{STATUS_LABELS[module.status]}</Badge>
                </div>
                <h3 className="mt-5 text-lg font-semibold tracking-tight">{module.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{module.description}</p>
              </motion.li>
            );
          })}
        </motion.ul>
      </div>
    </section>
  );
}

const JOURNEY = [
  { title: "Configurez votre boutique", text: "Activité, objectifs, temps et budget disponibles, catalogue.", icon: Settings2 },
  { title: "Expliquez vos besoins marketing", text: "Décrivez ce que vous voulez accomplir, avec vos mots.", icon: MessageSquareText },
  { title: "Construisez votre stratégie", text: "Diagnostic, produit à mettre en avant, canaux adaptés.", icon: Target },
  { title: "Créez le contenu des campagnes", text: "Messages et visuels préparés à partir de la stratégie.", icon: Sparkles },
  { title: "Comprenez prévisions et recommandations", text: "Voyez sur quoi s'appuie chaque résultat.", icon: Eye },
  { title: "Mesurez et améliorez", text: "Suivez ce qui fonctionne et ajustez la stratégie.", icon: TrendingUp },
] as const;

export function HowItWorks() {
  return (
    <section id="comment-ca-marche" className="py-20 sm:py-24">
      <div className="mx-auto max-w-6xl px-4 sm:px-6">
        <SectionHeading
          eyebrow="Comment ça marche"
          title="De votre boutique à une campagne mesurée"
          text="Un parcours en six étapes, que vous suivez à votre rythme."
        />
        <ol className="relative mt-14 grid gap-5 md:grid-cols-2 lg:grid-cols-3">
          {JOURNEY.map((step, index) => (
            <Reveal as="li" key={step.title} delay={index * 0.06} className="relative rounded-[var(--radius-card)] border border-border bg-card p-6 shadow-[var(--shadow-card)]">
              <div className="flex items-center gap-3">
                <span className="inline-flex size-8 items-center justify-center rounded-full bg-primary text-sm font-semibold text-primary-foreground">
                  {index + 1}
                </span>
                <step.icon className="size-5 text-brand" aria-hidden="true" />
              </div>
              <h3 className="mt-4 text-base font-semibold tracking-tight">{step.title}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">{step.text}</p>
            </Reveal>
          ))}
        </ol>
      </div>
    </section>
  );
}

const VALUES = [
  {
    icon: Compass,
    title: "Des recommandations expliquées",
    text: "Chaque proposition indique les informations utilisées et son niveau de confiance. Rien n'est présenté comme certain sans raison.",
  },
  {
    icon: Target,
    title: "Pensé pour les petites boutiques",
    text: "La stratégie tient compte du temps et des moyens dont vous disposez vraiment, en français ou en darija.",
  },
  {
    icon: ShieldCheck,
    title: "Des données honnêtes",
    text: "Une information manquante n'est jamais inventée, et les données de démonstration restent signalées comme telles.",
  },
] as const;

export function ValueProposition() {
  return (
    <section className="border-y border-border/70 bg-card/40 py-20 sm:py-24">
      <div className="mx-auto grid max-w-6xl gap-12 px-4 sm:px-6 lg:grid-cols-[0.9fr_1.1fr] lg:items-center">
        <Reveal>
          <p className="text-sm font-semibold text-brand-strong">Pourquoi ShopPilot AI</p>
          <h2 className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl">
            Un copilote qui vous aide à décider, pas une boîte noire
          </h2>
          <p className="mt-4 text-base leading-relaxed text-muted-foreground">
            L'intelligence artificielle vous fait gagner du temps ; c'est vous qui gardez la main sur vos choix.
          </p>
        </Reveal>
        <div className="grid gap-4">
          {VALUES.map((value, index) => (
            <Reveal key={value.title} delay={index * 0.08} className="flex gap-4 rounded-[var(--radius-card)] border border-border bg-card p-5 shadow-[var(--shadow-card)]">
              <span className="inline-flex size-10 shrink-0 items-center justify-center rounded-xl bg-accent text-accent-foreground">
                <value.icon className="size-5" aria-hidden="true" />
              </span>
              <div>
                <h3 className="font-semibold tracking-tight">{value.title}</h3>
                <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{value.text}</p>
              </div>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  );
}

export function About() {
  return (
    <section id="a-propos" className="py-20 sm:py-24">
      <div className="mx-auto max-w-3xl px-4 text-center sm:px-6">
        <SectionHeading
          eyebrow="À propos"
          title="Un projet en construction, en équipe"
          text="ShopPilot AI est développé par une équipe, chaque module étant porté par l'un de ses membres. La version actuelle fonctionne en local et s'appuie sur une simulation de ventes issue de données publiques Olist pour la démonstration : ce ne sont pas les ventes d'une vraie boutique."
        />
      </div>
    </section>
  );
}

export function FinalCta() {
  return (
    <section className="px-4 pb-20 sm:px-6 sm:pb-24">
      <Reveal className="relative mx-auto max-w-6xl overflow-hidden rounded-[22px] bg-forest px-6 py-14 text-center sm:px-12">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -right-24 -top-24 size-72 rounded-full bg-[var(--brand-emerald)] opacity-25 blur-3xl"
        />
        <h2 className="relative text-3xl font-semibold tracking-tight text-white sm:text-4xl">
          Prêt à découvrir ShopPilot AI ?
        </h2>
        <p className="relative mx-auto mt-4 max-w-xl text-base leading-relaxed text-[var(--brand-mint)]">
          Créez votre compte, décrivez votre boutique et obtenez une stratégie expliquée, étape par étape.
        </p>
        <div className="relative mt-8 flex flex-col justify-center gap-3 sm:flex-row">
          <Button asChild size="lg" className="bg-[var(--brand-mint)] text-[var(--brand-forest)] hover:bg-white">
            <Link to="/app">
              Découvrir ShopPilot
              <ArrowRight />
            </Link>
          </Button>
          <Button
            asChild
            size="lg"
            variant="secondary"
            className="border-white/25 bg-transparent text-white hover:border-white/40 hover:bg-white/10"
          >
            <Link to="/inscription">Commencer gratuitement</Link>
          </Button>
        </div>
      </Reveal>
    </section>
  );
}
