import { ArrowRight, ShieldCheck } from "lucide-react";
import { motion, useReducedMotion, useScroll, useTransform } from "motion/react";
import * as React from "react";
import { Link } from "react-router";

import { EASE } from "@/components/motion/variants";
import { Button } from "@/components/ui/button";
import { HeroPreview } from "./hero-preview";

function fadeUp(delay: number, reduce: boolean | null) {
  // Reduced motion: the content is shown at once, without movement.
  return {
    initial: reduce ? false : { opacity: 0, y: 20 },
    animate: { opacity: 1, y: 0 },
    transition: { duration: 0.7, ease: EASE, delay },
  };
}

export function Hero() {
  const ref = React.useRef<HTMLElement>(null);
  const reduce = useReducedMotion();
  // Subtle parallax of the preview while scrolling; none when reduced motion is requested.
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start start", "end start"] });
  const y = useTransform(scrollYProgress, [0, 1], [0, reduce ? 0 : 48]);
  const rotate = useTransform(scrollYProgress, [0, 1], [0, reduce ? 0 : -1.2]);

  return (
    <section id="accueil" ref={ref} className="relative overflow-hidden">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 -top-40 -z-10 mx-auto h-[36rem] max-w-5xl rounded-full blur-3xl"
        style={{ background: "radial-gradient(closest-side, var(--hero-glow), transparent)" }}
      />
      <div className="mx-auto grid max-w-6xl items-center gap-12 px-4 pb-20 pt-12 sm:px-6 md:pt-20 lg:grid-cols-[1.05fr_1fr] lg:gap-16 lg:pb-28">
        <div className="max-w-xl">
          <motion.p
            {...fadeUp(0, reduce)}
            className="inline-flex items-center gap-2 rounded-full border border-border bg-card px-3 py-1 text-xs font-medium text-muted-foreground shadow-sm"
          >
            <span className="size-1.5 rounded-full bg-brand" aria-hidden="true" />
            Copilote marketing pour les petites boutiques
          </motion.p>
          <motion.h1
            {...fadeUp(0.08, reduce)}
            className="mt-5 text-4xl font-semibold leading-[1.1] tracking-tight text-foreground sm:text-5xl lg:text-[3.4rem]"
          >
            Votre copilote intelligent pour développer votre activité.
          </motion.h1>
          <motion.p {...fadeUp(0.16, reduce)} className="mt-5 text-lg leading-relaxed text-muted-foreground">
            ShopPilot AI vous accompagne dans la compréhension de votre boutique, la construction de stratégies
            marketing et l'amélioration de vos campagnes grâce à l'intelligence artificielle.
          </motion.p>
          <motion.div {...fadeUp(0.24, reduce)} className="mt-8 flex flex-col gap-3 sm:flex-row">
            <Button asChild size="lg" className="group">
              <Link to="/app">
                Découvrir ShopPilot
                <ArrowRight className="transition-transform duration-200 group-hover:translate-x-0.5" />
              </Link>
            </Button>
            <Button asChild size="lg" variant="secondary">
              <a href="#fonctionnalites">Explorer les fonctionnalités</a>
            </Button>
          </motion.div>
          <motion.p {...fadeUp(0.32, reduce)} className="mt-6 flex items-start gap-2 text-sm text-muted-foreground">
            <ShieldCheck className="mt-0.5 size-4 shrink-0 text-brand" aria-hidden="true" />
            Chaque recommandation indique les informations sur lesquelles elle s'appuie.
          </motion.p>
        </div>

        <motion.div
          initial={reduce ? false : { opacity: 0, y: 28, scale: 0.98 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          transition={{ duration: 0.9, ease: EASE, delay: 0.2 }}
        >
          <motion.div style={{ y, rotate }} className="will-change-transform">
            <HeroPreview />
          </motion.div>
        </motion.div>
      </div>
    </section>
  );
}
