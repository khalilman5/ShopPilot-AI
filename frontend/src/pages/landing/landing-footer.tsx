import { Link } from "react-router";

import { Logo } from "@/components/brand/logo";
import { LANDING_LINKS } from "./links";

export function LandingFooter() {
  return (
    <footer className="border-t border-border bg-card/60">
      <div className="mx-auto grid max-w-6xl gap-10 px-4 py-12 sm:px-6 md:grid-cols-[1.4fr_1fr_1fr]">
        <div>
          <Logo />
          <p className="mt-4 max-w-sm text-sm leading-relaxed text-muted-foreground">
            Copilote marketing pour les petites boutiques : comprendre son activité, construire une stratégie,
            préparer ses campagnes.
          </p>
        </div>
        <div>
          <h2 className="text-sm font-semibold">Navigation</h2>
          <ul className="mt-3 space-y-2 text-sm text-muted-foreground">
            {LANDING_LINKS.map((link) => (
              <li key={link.href}>
                <a href={link.href} className="transition-colors hover:text-foreground">
                  {link.label}
                </a>
              </li>
            ))}
          </ul>
        </div>
        <div>
          <h2 className="text-sm font-semibold">Application</h2>
          <ul className="mt-3 space-y-2 text-sm text-muted-foreground">
            <li>
              <Link to="/connexion" className="transition-colors hover:text-foreground">
                Se connecter
              </Link>
            </li>
            <li>
              <Link to="/inscription" className="transition-colors hover:text-foreground">
                Créer un compte
              </Link>
            </li>
            <li>
              <Link to="/app/settings" className="transition-colors hover:text-foreground">
                Paramètres
              </Link>
            </li>
          </ul>
        </div>
      </div>
      <div className="border-t border-border">
        <div className="mx-auto flex max-w-6xl flex-col gap-2 px-4 py-5 text-xs text-muted-foreground sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <p>© {new Date().getFullYear()} ShopPilot AI · Projet en cours de développement</p>
          <p>Données de démonstration : simulation Olist, pas des ventes réelles.</p>
        </div>
      </div>
    </footer>
  );
}
