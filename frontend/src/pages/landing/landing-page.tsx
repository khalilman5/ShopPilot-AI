import { Hero } from "./hero";
import { LandingFooter } from "./landing-footer";
import { LandingHeader } from "./landing-header";
import { About, Features, FinalCta, HowItWorks, ValueProposition } from "./sections";

export function LandingPage() {
  return (
    <div className="min-h-dvh bg-background">
      <a
        href="#contenu"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-card focus:px-3 focus:py-2"
      >
        Aller au contenu
      </a>
      <LandingHeader />
      <main id="contenu">
        <Hero />
        <Features />
        <HowItWorks />
        <ValueProposition />
        <About />
        <FinalCta />
      </main>
      <LandingFooter />
    </div>
  );
}
