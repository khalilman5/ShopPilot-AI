"""Strategy Lab section of the Streamlit page.

Two parts:
- `prepare_strategy_lab()`: saved business data (BusinessSnapshot) → StrategyRequest →
  run_strategy(). No Streamlit; it returns either a run or a merchant-friendly message.
- `render_strategy_lab()`: displays a run in French, without class names or raw JSON.

All figures shown come from the pipeline; nothing is computed or invented here.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from typing import Iterable, Mapping

import business_data
from strategy.models import BusinessProfile, ProductCandidate
from strategy.pipeline import StrategyInputError, StrategyRun, run_strategy
from strategy.profile import OBJECTIVE_LABELS
from strategy.sources import request_from_snapshot

LOGGER = logging.getLogger("shoppilot.strategy_lab")

READINESS = {
    "insufficient": ("Informations insuffisantes",
                     "Le diagnostic ne permet pas encore de recommander une stratégie."),
    "limited": ("Recommandations possibles, avec des limites",
                "Les recommandations ci-dessous reposent en partie sur des informations "
                "incomplètes ou simulées."),
    "sufficient": ("Informations suffisantes",
                   "Les informations déclarées permettent un diagnostic complet."),
}
BASIS = {"fact": "donnée déclarée", "calculated": "calcul ShopPilot", "assumption": "hypothèse",
         "missing": "information manquante"}
ROLES = {
    "executed": "Utilisé par la campagne générée ci-dessous (Instagram)",
    "recommended_not_generated": "Recommandé pour plus tard : aucun contenu n'est encore généré",
    "not_suitable": "Non adapté actuellement",
}
BASELINES = {"available": "Référence disponible", "to_establish": "Référence à établir",
             "unavailable": "Référence indisponible"}
UNAVAILABLE_DATA = (
    "Les ventes réelles de la boutique : ShopPilot utilise pour l'instant une simulation "
    "historique (Olist, Brésil, 2018).",
    "Les caractéristiques des produits (matière, couleur, taille, usage) : seul le nom du "
    "produit peut être cité dans les contenus.",
    "La devise des prix : un prix est considéré en MAD seulement s'il a été saisi et diffère "
    "du prix historique de la simulation.",
)


@dataclass(frozen=True)
class LabResult:
    run: StrategyRun | None
    message: str | None = None  # Merchant-facing explanation when there is no run
    level: str = "info"  # info | warning | error
    notices: tuple[str, ...] = ()  # Shown above a run
    ignored_rows: tuple[str, ...] = ()


def _comparable(candidates: Iterable[ProductCandidate]):
    return sorted((c.product_id, c.name, c.stock_quantity, c.price, c.engagement_score)
                  for c in candidates)


def prepare_strategy_lab(
    db_path,
    simulated_candidates: Iterable[ProductCandidate],
    *,
    profile: BusinessProfile,
    simulation_week: str,
    historical_prices: Mapping[str, float | None],
    displayed_candidates: Iterable[ProductCandidate] = (),
) -> LabResult:
    """Run the pipeline on the saved data, with the profile currently displayed."""
    try:
        # Looked up at call time so that tests can substitute the reader.
        snapshot = business_data.read_business_snapshot(db_path)
    except FileNotFoundError:
        return LabResult(None, "Aucune donnée enregistrée : enregistrez le profil et le "
                               "catalogue pour obtenir le diagnostic.")
    except Exception:  # Unexpected storage problem: logged, not shown raw.
        LOGGER.exception("Lecture des données de la boutique impossible")
        return LabResult(None, "Les données enregistrées n'ont pas pu être lues. Réessayez ; "
                               "si le problème continue, contactez l'équipe technique.", "error")
    if snapshot.profile is None:
        return LabResult(None, "Enregistrez le profil de la boutique pour obtenir le "
                               "diagnostic stratégique.")
    if not snapshot.profile.valid:
        return LabResult(None, "Le profil enregistré est incomplet ou invalide : vérifiez-le et "
                               "enregistrez-le à nouveau.", "warning")
    try:
        request, ignored = request_from_snapshot(
            snapshot, list(simulated_candidates), simulation_week=simulation_week,
            historical_prices=historical_prices)
        notices = []
        if request.profile != profile:
            # Same profile as the ranking shown on the page, saved or not.
            request = replace(request, profile=profile)
            notices.append("Diagnostic établi avec le profil affiché, y compris les "
                           "modifications pas encore enregistrées.")
        displayed = list(displayed_candidates)
        if displayed and _comparable(displayed) != _comparable(request.candidates):
            notices.append("Le catalogue enregistré diffère des produits affichés : cliquez sur "
                           "« Analyser les produits » pour tout actualiser. Le diagnostic "
                           "ci-dessous suit le catalogue enregistré.")
        run = run_strategy(request)
    except StrategyInputError as error:
        LOGGER.warning("Strategy Lab : entrée refusée (%s)", error)
        return LabResult(None, "Le diagnostic ne peut pas être établi avec les données "
                               "actuelles. Vérifiez le profil et le catalogue.", "warning")
    except Exception:
        LOGGER.exception("Strategy Lab : erreur inattendue")
        return LabResult(None, "Le diagnostic n'a pas pu être établi. Réessayez ; si le "
                               "problème continue, contactez l'équipe technique.", "error")
    return LabResult(run, notices=tuple(notices), ignored_rows=tuple(ignored))


# ---------- display helpers (pure) ----------

def product_label(run: StrategyRun, product_id: str) -> str:
    for assessment in run.diagnosis.products:
        if assessment.product_id == product_id and assessment.commercial_name:
            return assessment.commercial_name
    return f"Produit sans nom commercial (réf. {product_id[:8]})"


def observation_line(observation) -> str:
    return f"{observation.statement} *({BASIS[observation.basis]})*"


def baseline_line(kpi) -> str:
    base = kpi.baseline
    if base.status == "available":
        value = f"{base.value:g}" if isinstance(base.value, (int, float)) else str(base.value)
        return f"{BASELINES['available']} : {value} {base.unit}. {base.note}"
    return f"{BASELINES[base.status]}. {base.note}"


def completeness_items(run: StrategyRun) -> list[tuple[str, list[str]]]:
    """Missing information grouped by subject, in merchant language."""
    groups: dict[str, list[str]] = {}
    for item in run.context.missing:
        subject = "Profil de la boutique" if item.subject == "business" \
            else product_label(run, item.subject)
        groups.setdefault(subject, []).append(f"{item.statement} {item.impact}")
    ordered = [("Profil de la boutique", groups.pop("Profil de la boutique", []))]
    ordered += sorted(groups.items())
    return [(subject, lines) for subject, lines in ordered if lines]


def channel_line(role, recommendation) -> str:
    """One channel: level, role and its main reason (its main limitation if unsuitable)."""
    if role.role == "not_suitable":
        notes = recommendation.limitations or recommendation.missing_information
        line = f"- **{role.name}** · {recommendation.level_label}."
    else:
        notes = recommendation.reasons
        line = f"- **{role.name}** · {recommendation.level_label} — {ROLES[role.role]}."
    return line + (f" {notes[0]}" if notes else "")


CONFIDENCE = {"high": "élevée", "medium": "moyenne", "low": "faible", "none": "aucune"}
CONFIDENCE_HELP = {
    "high": "tous les critères pondérés sont mesurés",
    "medium": "une partie des critères n'est pas mesurée",
    "low": "la plupart des critères ne sont pas mesurés",
    "none": "aucun critère n'est mesuré",
}
REASONS = {"not_provided": "non renseigné", "unavailable": "indisponible",
           "invalid": "valeur invalide ignorée"}


def confidence_line(confidence: str, coverage: float) -> str:
    return (f"Fiabilité du score : {CONFIDENCE[confidence]} — {CONFIDENCE_HELP[confidence]} "
            f"({coverage:.0%} du poids mesuré).")


CRITERIA = {"demand": "Demande (simulation Olist)", "trend": "Tendance (simulation Olist)",
            "stock": "Stock déclaré", "engagement": "Engagement Instagram"}
DATA_STATUS = {
    "complete": "Tous les critères pondérés sont mesurés.",
    "partial": "Certains critères ne sont pas mesurés : la valeur neutre 50 est utilisée "
               "pour eux, le score est donc moins fiable.",
    "none": "Aucun critère pondéré n'est mesuré : le score vaut la valeur neutre 50 et "
            "ne permet pas de comparer ce produit.",
}


def breakdown_table(assessment) -> str:
    """Markdown table of the deterministic score breakdown (sum = strategic score)."""
    lines = ["| Critère | Note /100 | Poids | Contribution |", "|---|---:|---:|---:|"]
    for c in assessment.contributions:
        note = (f"{c.normalized_score:.1f}" if c.status == "known"
                else f"{REASONS[c.missing_reason or 'not_provided']} (50 neutre)")
        lines.append(f"| {CRITERIA[c.criterion]} | {note} | {c.weight:.0%} | "
                     f"{c.contribution:.1f} |")
    lines.append(f"| **Score** | | | **{assessment.strategic_score:.1f}** |")
    return "\n".join(lines)


def objective_label(objective: str) -> str:
    return OBJECTIVE_LABELS.get(objective, "Suivi des demandes pendant la rupture")


# ---------- rendering ----------

def render_strategy_lab(st, result: LabResult) -> None:
    if result.run is None:
        getattr(st, result.level)(result.message)
        return
    run = result.run
    d, plan = run.diagnosis, run.plan
    for notice in result.notices:
        st.warning(notice)
    if result.ignored_rows:
        st.warning("Certaines données enregistrées sont ignorées car invalides : "
                   + " ; ".join(result.ignored_rows))

    if d.products and d.selected_product_id is None:
        st.error("Aucun produit éligible à une promotion : tous les produits analysés sont "
                 "en rupture de stock. Seul le suivi des demandes reçues reste possible.")
    retained = next((p for p in d.products if p.selected), None)
    if retained is not None and retained.confidence != "high":
        st.warning("Le produit retenu a le meilleur score, mais ce score repose sur des "
                   "données incomplètes : " + confidence_line(retained.confidence,
                                                             retained.data_coverage)
                   + " Complétez les informations manquantes avant de vous y fier.")
    title, explanation = READINESS[d.readiness.level]
    st.markdown(f"**Niveau d'information : {title}.** {explanation}")
    st.caption("Diagnostic calculé par ShopPilot à partir de vos données et de la simulation "
               "historique Olist, sans intelligence artificielle générative. Les scores sont des "
               "indices relatifs, pas des probabilités de vente.")

    tabs = st.tabs(["Diagnostic", "Produits", "Opportunités et risques", "Canaux",
                    "Plan de mesure", "Données à compléter"])

    with tabs[0]:
        st.markdown("**Situation de la boutique**")
        for observation in d.situation:
            st.markdown(f"- {observation_line(observation)}")
        selected = next((p for p in d.products if p.selected), None)
        if selected is not None:
            if selected.strengths or selected.weaknesses:
                st.markdown(f"**Points forts et points faibles de {product_label(run, selected.product_id)}**")
                for observation in selected.strengths + selected.weaknesses:
                    st.markdown(f"- {observation_line(observation)}")
        if d.readiness.blocking or d.readiness.limiting:
            st.markdown("**Ce qui limite les recommandations**")
            for reason in d.readiness.blocking + d.readiness.limiting:
                st.markdown(f"- {reason[0].upper() + reason[1:]}.")

    with tabs[1]:
        if not d.products:
            st.info("Aucun produit à analyser pour cette semaine.")
        for assessment in d.products:
            name = product_label(run, assessment.product_id)
            if assessment.selected:
                badge = "Produit retenu" + ("" if assessment.confidence == "high" else
                                            f" · à confirmer (fiabilité "
                                            f"{CONFIDENCE[assessment.confidence]})")
            else:
                badge = ("Non éligible" if not assessment.eligible_for_promotion
                         else "Non retenu")
            with st.container(border=True):
                st.markdown(f"**{assessment.rank}. {name}** · {badge}")
                st.write(assessment.explanation)
                st.caption(f"Indice stratégique : {assessment.strategic_score:.1f}/100 · "
                           f"critères renseignés : {assessment.data_coverage:.0%} · fiabilité "
                           f"{CONFIDENCE[assessment.confidence]}")
                for observation in assessment.strengths + assessment.weaknesses:
                    st.markdown(f"- {observation_line(observation)}")
                if assessment.contributions:
                    with st.expander("Détail du calcul"):
                        st.markdown(breakdown_table(assessment))
                        st.caption(DATA_STATUS[assessment.data_status])

    with tabs[2]:
        st.markdown("**Opportunités**")
        if d.opportunities:
            for observation in d.opportunities:
                st.markdown(f"- {observation_line(observation)}")
        else:
            st.markdown("- Aucune opportunité ne ressort des données disponibles.")
        st.markdown("**Risques**")
        for observation in d.risks:
            st.markdown(f"- {observation_line(observation)}")

    with tabs[3]:
        st.caption("Rôles issus de la sélection des canaux présentée plus haut. Seul Instagram "
                   "dispose aujourd'hui d'une campagne générée.")
        by_id = {r.channel_id: r for r in run.channels.recommendations}
        for role in plan.channel_roles:
            st.markdown(channel_line(role, by_id[role.channel_id]))
        if plan.time_allocation is not None:
            time = plan.time_allocation
            st.caption(f"Temps déclaré : {time.weekly_minutes_available} minutes par semaine. "
                       + time.note)

    with tabs[4]:
        if not plan.kpis:
            st.info("Aucun indicateur à suivre sans produit analysé.")
        for kpi in plan.kpis:
            with st.container(border=True):
                st.markdown(f"**{kpi.name}** · {objective_label(kpi.objective)}")
                st.write(f"Comment mesurer : {kpi.how_to_measure}")
                st.caption(f"Source : {kpi.measurement_source} · Fréquence : {kpi.frequency}")
                st.write(baseline_line(kpi))
                st.caption(kpi.target_rule)
        st.markdown("**Quand revoir la stratégie**")
        for review in plan.review_conditions:
            st.markdown(f"- {review.trigger} → {review.action}")
        st.caption(plan.budget.note)

    with tabs[5]:
        st.write("Ces informations amélioreraient les prochaines recommandations :")
        groups = completeness_items(run)
        if not groups:
            st.markdown("- Toutes les informations prises en charge sont renseignées.")
        for subject, lines in groups:
            st.markdown(f"**{subject}**")
            for line in lines:
                st.markdown(f"- {line}")
        st.markdown("**Pas encore prises en charge par ShopPilot**")
        for line in UNAVAILABLE_DATA:
            st.markdown(f"- {line}")


# ---------- LLM explanations (J5) and strategy-guided campaign (J7) ----------

INSIGHT_STATUS = {
    "disabled": "Explications par IA non activées.",
    "invalid_input": "Il n'y a rien à expliquer pour l'instant.",
}


def render_insights(st, outcome) -> None:
    """Validated LLM explanations, clearly separated from ShopPilot's decisions."""
    if outcome.status != "generated":
        st.warning(outcome.message or INSIGHT_STATUS.get(outcome.status, "Explications indisponibles."))
        if outcome.issues:
            # For the team: which rule refused the answer (never the raw model text).
            with st.expander("Détails pour l'équipe technique"):
                st.caption(f"Statut : {outcome.status} · {len(outcome.issues)} règle(s) non "
                           "respectée(s).")
                for issue in outcome.issues[:20]:
                    st.markdown(f"- `{issue.code}` · {issue.location} : {issue.message}")
        return
    i = outcome.insights
    with st.container(border=True):
        st.markdown("**Explications de l'IA**")
        st.caption(i.notice)
        st.write(i.executive_summary)
        st.markdown(f"**Priorité** : {i.first_priority}")
        st.markdown("**Actions proposées**")
        for action in i.actions:
            st.markdown(f"{action.priority}. {action.action} — {action.reason}")
        with st.expander("Détail des explications"):
            st.write(i.diagnosis_explanation)
            for p in i.products:
                st.markdown(f"- **{p.commercial_name or 'Produit sans nom commercial'}** : "
                            f"{p.explanation}")
            for title, items in (("Opportunités", i.opportunities), ("Risques", i.risks),
                                 ("Informations manquantes", i.missing_information),
                                 ("Quand revoir la stratégie", i.review_conditions)):
                if items:
                    st.markdown(f"**{title}**")
                    for item in items:
                        st.markdown(f"- {item.text}")
            for c in i.channels:
                st.markdown(f"- **{c.name}** : {c.explanation}")


def render_strategy_campaign(st, result) -> None:
    """Strategic part of a strategy-guided campaign (the plan is shown by the page)."""
    with st.container(border=True):
        st.markdown("**Orientation stratégique de la campagne**")
        if result.insights_used:
            st.caption("Guidée par le diagnostic ShopPilot et les explications validées de l'IA.")
        else:
            st.caption("Guidée par le diagnostic ShopPilot.")
        st.markdown(f"- **Concept** : {result.concept}")
        st.markdown(f"- **Message clé** : {result.key_message}")
        st.markdown(f"- **Angle de contenu** : {result.content_angle}")
        st.markdown(f"- **Reel (jour {result.reel.day})** : {result.reel.concept}")
        st.markdown(f"- **Story (jour {result.story.day})** : {result.story.concept}")
        if result.target_audience is not None:
            basis = ("issue de vos données clients" if result.target_audience.basis
                     == "customer_data" else "hypothèse, non vérifiée")
            st.markdown(f"- **Clientèle visée** ({basis}) : {result.target_audience.text}")
        if result.channels_later:
            st.caption("Canaux recommandés pour plus tard : "
                       + ", ".join(c.name for c in result.channels_later) + ".")
