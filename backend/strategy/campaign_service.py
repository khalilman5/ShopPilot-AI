"""J7: campaign generation driven by the strategy run.

`generate_strategy_campaign(run, client)` prepares every argument of the existing
`test_gemini.generer_campagne` from the run (as the Streamlit page does), adds the
validated strategy orientations to its context, asks for the extra strategic fields
(concept, key message, content angle, Reel and Story ideas) in the same single call, and
returns a `StrategyCampaign` that combines:
- deterministic parts (objectives, product, channels, audience as declared, schedule
  totals, measurement, risks), taken from the run;
- generated parts (concept, message, angle, actions, captions), all validated by the
  J3a rules, then re-validated once more on the final texts.

Nothing is invented: the audience is the merchant's own description with its basis,
the price only when confirmed, the budget stays 0 MAD and is never sent to the LLM.
Unchanged: generer_campagne's default behaviour, CampaignBrief v1.0, the database.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field

from .content_validation import ContentRules, ContentText, validate_campaign, validate_texts
from .profile import OBJECTIVE_LABELS, profile_context

LOGGER = logging.getLogger("shoppilot.strategy.campaign")

CAMPAIGN_BUDGET_MAD = 0  # Same as app.BUDGET_CAMPAGNE: organic only
LANGUAGE_INSTRUCTIONS = {"fr": "français",
                         "ary": "darija marocaine naturelle, en alphabet arabe"}


# ---------- context (moved from app.py, identical output) ----------

def campaign_context(profile, strategy, product_score, candidate) -> str:
    """Contexte transmis à Gemini : uniquement des informations de la boutique.

    Les scores du Strategy Agent et les prévisions LightGBM (données Olist)
    restent dans l'analyse de l'application et ne sont jamais transmis.
    """
    from test_gemini import nom_commercial  # Same rule as the application

    libelle_produit = (
        "Produit recommandé"
        if product_score.eligible_for_promotion
        else "Produit en rupture, non recommandé (suivi des demandes uniquement)"
    )
    # Aucune référence technique (Olist) n'est transmise à Gemini.
    nom = nom_commercial(product_score.name, product_score.product_id) or "nom commercial non renseigné"
    total = sum(profile.objective_weights[o] for o in profile.objectives)
    objectifs = ", ".join(
        f"{OBJECTIVE_LABELS[o]} ({profile.objective_weights[o] / total:.0%})"
        for o in sorted(profile.objectives, key=lambda o: -profile.objective_weights[o])
    )
    engagement = (
        "non renseigné"
        if candidate.engagement_score is None
        else f"{candidate.engagement_score:.2f} % (statistiques saisies par le commerçant)"
    )
    stock = "non renseigné" if candidate.stock_quantity is None else candidate.stock_quantity
    return "\n".join([
        f"Entreprise : {strategy.business_name}",
        f"Ville de la boutique : {profile.city or 'Non renseignée'}",
        f"{libelle_produit} : {nom}",
        f"Stock réel : {stock}",
        f"Taux d'engagement Instagram du produit : {engagement}",
        f"Objectifs commerciaux, par ordre d'importance : {objectifs}",
    ])


# ---------- extended response schema (same single call) ----------

def _strategic_schema():
    from test_gemini import Campagne

    class CampagneStrategique(Campagne):
        concept: str = Field(min_length=1)
        message_cle: str = Field(min_length=1)
        angle_contenu: str = Field(min_length=1)
        idee_reel: str = Field(min_length=1)
        idee_story: str = Field(min_length=1)

        CONSIGNES_SUPPLEMENTAIRES: ClassVar[str] = """CHAMPS STRATÉGIQUES SUPPLÉMENTAIRES
Remplis aussi, dans la même langue et avec les mêmes règles que les brouillons :
- concept : l'idée directrice de la semaine, en une phrase.
- message_cle : le message principal adressé aux clientes, en une phrase (même règles que
  les brouillons : aucune caractéristique, aucun prix, aucune disponibilité non confirmés).
- angle_contenu : l'angle éditorial des publications, en une phrase.
- idee_reel : le concept du Reel prévu dans le plan, en une ou deux phrases.
- idee_story : le concept de la Story prévue dans le plan, en une ou deux phrases.
Les ORIENTATIONS DU STRATEGY AGENT du profil guident ces choix ; n'en recopie aucun chiffre."""
        TEXTES_SUPPLEMENTAIRES: ClassVar[tuple] = (
            ("concept", "concept", True),
            ("message_cle", "message clé", False),
            ("angle_contenu", "angle de contenu", True),
            ("idee_reel", "idée de Reel", True),
            ("idee_story", "idée de Story", True),
        )

    return CampagneStrategique


# ---------- strategy orientations given to the campaign ----------

_DIGIT = re.compile(r"\d")


def _clean(lines):
    """Orientations without figures: scores and simulated numbers stay out of the prompt."""
    seen = []
    for line in lines:
        line = (line or "").strip()
        if line and not _DIGIT.search(line) and "budget" not in line.lower() and line not in seen:
            seen.append(line)
    return seen


def strategy_orientations(run, insights=None) -> tuple[str, bool]:
    """Internal guidance for the campaign; returns (text, insights_used)."""
    pid = run.presented_product_id
    assessment = next(a for a in run.diagnosis.products if a.product_id == pid)
    mode = ("Promotion du produit retenu par le Strategy Agent."
            if assessment.eligible_for_promotion else
            "Suivi des demandes uniquement : le produit n'est pas éligible à une promotion.")
    limits = _clean(f"{m.statement} {m.impact}" for m in run.context.missing if m.subject == pid)
    risks = _clean(o.statement for o in run.diagnosis.risks
                   if o.subject in (pid, "business") and o.basis in ("assumption", "missing", "fact"))
    measures = _clean(f"{k.name} : {k.how_to_measure}" for k in run.plan.kpis
                      if k.product_id in (pid, None))
    used = bool(insights is not None and insights.report_id == run.report().report_id)
    advice = []
    if used:
        advice = _clean([insights.first_priority] + [a.action for a in insights.actions[:3]]
                        + [p.explanation for p in insights.products if p.product_id == pid])
    parts = ["ORIENTATIONS DU STRATEGY AGENT (contexte interne : ne pas recopier tel quel)",
             f"- Rôle de la campagne : {mode}"]
    for title, lines in (("Informations manquantes sur le produit", limits),
                         ("Points de vigilance", risks),
                         ("Mesure prévue", measures),
                         ("Priorités validées", advice)):
        if lines:
            parts.append(f"- {title} :")
            parts += [f"  • {line}" for line in lines]
    return "\n".join(parts), used and bool(advice)


# ---------- result ----------

class _Out(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ObjectiveItem(_Out):
    objective: str
    label: str
    share: float


class Audience(_Out):
    text: str
    basis: Literal["customer_data", "assumption"]


class ChannelItem(_Out):
    channel_id: str
    name: str
    role: str


class ScheduleItem(_Out):
    day: int
    format: str
    action: str
    minutes: int
    cost_mad: int


class Publication(_Out):
    day: int
    concept: str
    action: str
    caption: str


class MeasureItem(_Out):
    name: str
    how_to_measure: str
    baseline: str


class CampaignIssue(_Out):
    location: str
    code: str
    message: str


class StrategyCampaign(_Out):
    campaign_version: Literal["1.0"] = "1.0"
    status: Literal["generated", "rejected", "unavailable", "invalid_input"]
    report_id: str | None
    language: Literal["fr", "ary"] | None = None
    generated_at: datetime | None = None
    product_id: str | None = None
    product_name: str | None = None  # Commercial name, or None ("ce produit")
    mode: Literal["promotion", "follow_up"] | None = None
    # Reliability of the product's score (data coverage), decided by Python.
    product_confidence: Literal["high", "medium", "low", "none"] | None = None
    objectives: tuple[ObjectiveItem, ...] = ()
    target_audience: Audience | None = None  # Only as declared by the merchant
    channels_executed: tuple[ChannelItem, ...] = ()
    channels_later: tuple[ChannelItem, ...] = ()
    product_strengths: tuple[str, ...] = ()
    product_limitations: tuple[str, ...] = ()
    risks: tuple[str, ...] = ()
    concept: str | None = None
    key_message: str | None = None
    content_angle: str | None = None
    content_ideas: tuple[str, ...] = ()
    reel: Publication | None = None
    story: Publication | None = None
    call_to_action: str | None = None
    schedule: tuple[ScheduleItem, ...] = ()
    total_minutes: int | None = None
    total_cost_mad: int | None = None
    measurement: tuple[MeasureItem, ...] = ()
    review_conditions: tuple[str, ...] = ()
    insights_used: bool = False
    validation: dict[str, Any] | None = None
    issues: tuple[CampaignIssue, ...] = ()
    message: str | None = None  # Merchant-facing
    error_type: str | None = None  # Debugging
    attempts: int = 0


# ---------- inputs (as the application builds them) ----------

def campaign_arguments(run, *, strategic: bool = True, insights=None) -> dict[str, Any]:
    """Keyword arguments for generer_campagne, built from the run."""
    from test_gemini import nom_commercial

    pid = run.presented_product_id
    profile = run.request.profile
    candidate = next(c for c in run.request.candidates if c.product_id == pid)
    score = next(p for p in run.result.ranked_products if p.product_id == pid)
    contexte = campaign_context(profile, run.result, score, candidate)
    insights_used = False
    if strategic:
        orientations, insights_used = strategy_orientations(run, insights)
        contexte = f"{contexte}\n\n{orientations}"
    price = next((e.value for e in run.context.evidence
                  if e.id == f"product.{pid}.price" and e.kind == "declared"), None)
    return {
        "date": run.context.simulation_week,
        "ventes": int(candidate.units_sold_7d or 0),
        "prevision": candidate.predicted_units_7d,
        "budget": CAMPAIGN_BUDGET_MAD,
        "temps_max": profile.available_minutes,
        "langue": LANGUAGE_INSTRUCTIONS[run.language],
        "contexte_strategique": contexte,
        "ville_boutique": profile.city,
        "stock_reel": candidate.stock_quantity,
        "nom_produit": nom_commercial(candidate.name, candidate.product_id),
        "profil_boutique": profile_context(profile),
        "magasin_physique": profile.has_physical_store,
        "contacts_clients": profile.has_customer_contacts,
        "prix_mad": price,
        "_insights_used": insights_used,
    }


def _deterministic(run) -> dict[str, Any]:
    profile, pid = run.request.profile, run.presented_product_id
    assessment = next(a for a in run.diagnosis.products if a.product_id == pid)
    total = sum(profile.objective_weights[o] for o in profile.objectives)
    roles = run.plan.channel_roles
    audience = None
    if profile.target_customers:
        audience = Audience(text=profile.target_customers,
                            basis="customer_data" if profile.target_customers_basis
                            == "customer_data" else "assumption")
    return dict(
        report_id=run.report().report_id, language=run.language, product_id=pid,
        product_name=assessment.commercial_name,
        mode="promotion" if assessment.eligible_for_promotion else "follow_up",
        product_confidence=assessment.confidence,
        objectives=tuple(ObjectiveItem(objective=o, label=OBJECTIVE_LABELS[o],
                                       share=round(profile.objective_weights[o] / total, 4))
                         for o in sorted(profile.objectives,
                                         key=lambda o: -profile.objective_weights[o])),
        target_audience=audience,
        channels_executed=tuple(ChannelItem(channel_id=r.channel_id, name=r.name, role=r.role)
                                for r in roles if r.role == "executed"),
        channels_later=tuple(ChannelItem(channel_id=r.channel_id, name=r.name, role=r.role)
                             for r in roles if r.role == "recommended_not_generated"),
        product_strengths=tuple(o.statement for o in assessment.strengths),
        product_limitations=tuple(o.statement for o in assessment.weaknesses) + tuple(
            m.statement for m in run.context.missing if m.subject == pid),
        risks=tuple(o.statement for o in run.diagnosis.risks if "budget" not in o.statement.lower()),
        measurement=tuple(MeasureItem(name=k.name, how_to_measure=k.how_to_measure,
                                      baseline=k.baseline.note)
                          for k in run.plan.kpis if k.product_id in (pid, None)),
        review_conditions=tuple(f"{r.trigger} → {r.action}" for r in run.plan.review_conditions),
    )


# ---------- entry point ----------

def generate_strategy_campaign(run, client, *, insights=None, max_attempts: int = 1,
                               generator=None, generated_at: datetime | None = None,
                               ) -> StrategyCampaign:
    """Generate and validate the Instagram campaign of the presented product.

    max_attempts: 1 by default (one LLM call). 2 retries once, and only when the
    generated content was refused by the validation rules.
    """
    import test_gemini

    generator = generator or test_gemini.generer_campagne
    if run.presented_product_id is None:
        return StrategyCampaign(status="invalid_input", report_id=run.report().report_id,
                                message="Aucun produit à présenter : la campagne ne peut pas "
                                        "être préparée.")
    base = _deterministic(run)
    profile = run.request.profile
    if profile.available_minutes <= 0:
        return StrategyCampaign(status="invalid_input", **base,
                                message="Indiquez un temps disponible supérieur à 0 minute "
                                        "dans le profil pour générer une campagne.")
    arguments = campaign_arguments(run, insights=insights)
    insights_used = arguments.pop("_insights_used")
    schema = _strategic_schema()
    attempts, last_error = 0, None
    while attempts < max(1, min(max_attempts, 2)):
        attempts += 1
        try:
            campaign, minutes, cost = generator(client, schema=schema, **arguments)
            break
        except test_gemini.CampagneIncoherente as error:
            last_error = error
            LOGGER.warning("Campagne refusée par la validation (essai %d)", attempts)
            continue
        except Exception as error:
            LOGGER.warning("Génération de campagne échouée (%s)", type(error).__name__)
            rejected = isinstance(error, (ValueError,)) and not hasattr(error, "code")
            return StrategyCampaign(
                status="rejected" if rejected else "unavailable", **base,
                insights_used=insights_used, attempts=attempts,
                message=test_gemini.message_erreur_gemini(error), error_type=type(error).__name__)
    else:
        return StrategyCampaign(
            status="rejected", **base, insights_used=insights_used, attempts=attempts,
            issues=tuple(CampaignIssue(location=p.split(" : ", 1)[0], code="content",
                                       message=p.split(" : ", 1)[-1])
                         for p in last_error.problemes),
            message=test_gemini.message_erreur_gemini(last_error), error_type="CampagneIncoherente")

    missing = [champ for champ, _, _ in schema.TEXTES_SUPPLEMENTAIRES
               if not isinstance(getattr(campaign, champ, None), str)]
    if missing:  # Never fall back silently to a campaign without its strategic fields
        LOGGER.error("Campagne sans champs stratégiques : %s", ", ".join(missing))
        return StrategyCampaign(
            status="rejected", **base, insights_used=insights_used, attempts=attempts,
            issues=tuple(CampaignIssue(location=champ, code="missing_field",
                                       message="champ stratégique manquant") for champ in missing),
            message="La campagne générée est incomplète. Relancez la génération.",
            error_type="missing_field")

    # Final guard on the texts actually returned (call to action included).
    rules = ContentRules(arguments["magasin_physique"], arguments["contacts_clients"],
                         arguments["prix_mad"], arguments["stock_reel"],
                         arguments["nom_produit"] or "")
    validation = validate_campaign(campaign, rules, temps_max=arguments["temps_max"],
                                   budget=arguments["budget"])
    extra = validate_texts([ContentText(lieu, getattr(campaign, champ), interne)
                            for champ, lieu, interne in schema.TEXTES_SUPPLEMENTAIRES], rules)
    issues = validation.issues + extra.issues
    if issues:
        LOGGER.error("Campagne générée refusée au contrôle final")
        return StrategyCampaign(
            status="rejected", **base, insights_used=insights_used, attempts=attempts,
            issues=tuple(CampaignIssue(**i.to_dict()) for i in issues),
            validation={"valid": False, "issues": [i.to_dict() for i in issues]},
            message="La campagne générée ne respectait pas les règles de ShopPilot.",
            error_type="validation")

    plan = sorted(campaign.plan, key=lambda d: d.jour)
    reel = next(d for d in plan if d.format == "reel")
    story = next(d for d in plan if d.format == "story")
    stock = arguments["stock_reel"]
    cta = None
    if stock is None or int(stock) > 0:
        cta = test_gemini.APPEL_INFO["ary" if run.language == "ary" else "fr"]
    return StrategyCampaign(
        status="generated", **base, generated_at=generated_at or datetime.now(timezone.utc),
        concept=campaign.concept, key_message=campaign.message_cle,
        content_angle=campaign.angle_contenu,
        content_ideas=tuple(d.action for d in plan if d.jour != 7),
        reel=Publication(day=reel.jour, concept=campaign.idee_reel, action=reel.action,
                         caption=campaign.legende_reel),
        story=Publication(day=story.jour, concept=campaign.idee_story, action=story.action,
                          caption=campaign.texte_story),
        call_to_action=cta,
        schedule=tuple(ScheduleItem(day=d.jour, format=d.format, action=d.action,
                                    minutes=d.minutes, cost_mad=d.cout_mad) for d in plan),
        total_minutes=minutes, total_cost_mad=cost, insights_used=insights_used,
        validation={"valid": True, "issues": []}, attempts=attempts)


# ---------- helpers for the Streamlit page (no Streamlit import) ----------

def display_campaign(result: StrategyCampaign):
    """The (campagne, minutes, cout) triple the existing campaign display expects."""
    from types import SimpleNamespace

    if result.status != "generated":
        raise ValueError("only a generated campaign can be displayed")
    plan = [SimpleNamespace(jour=d.day, format=d.format, action=d.action, minutes=d.minutes,
                            cout_mad=d.cost_mad) for d in result.schedule]
    campagne = SimpleNamespace(plan=plan, legende_reel=result.reel.caption,
                               texte_story=result.story.caption, suivi_dm="")
    return campagne, result.total_minutes, result.total_cost_mad


def failure_message(result: StrategyCampaign) -> str:
    """Merchant-facing explanation of a campaign that was not generated."""
    message = result.message or "La campagne n'a pas pu être générée."
    details = [f"- {i.location} : {i.message}" for i in result.issues[:5]]
    if details and "\n- " not in message:
        message = message + "\n" + "\n".join(details)
    return message
