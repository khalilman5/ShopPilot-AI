"""Deterministic business diagnosis, built on the evidence registry (J2).

The diagnosis explains the existing decisions; it never makes new ones and
never recomputes a score. Every observation says what it rests on:

- fact: restates declared evidence;
- calculated: derived by ShopPilot (scores, comparisons, counts);
- assumption: rests on a merchant hypothesis or on ShopPilot's channel assumptions;
- missing: describes information that is not available.

It produces no customer insight, sales performance, product characteristic or
market trend: only what the inputs support.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .channels import ChannelSelectionResult
from .context import StrategyContext
from .models import ProductScore, StrategyResult
from .profile import OBJECTIVE_LABELS

Basis = Literal["fact", "calculated", "assumption", "missing"]
Category = Literal["situation", "strength", "weakness", "opportunity", "risk", "data_quality"]

# Relative positions among the compared products (scores are 0-100 indices).
STRENGTH_SCORE = 70.0
WEAKNESS_SCORE = 30.0
NEAR_TIE_POINTS = 0.5
# Fewer simulated units than this over 30 days make the trend score unreliable.
LOW_VOLUME_UNITS = 5.0
LOW_COVERAGE = 0.67

# Score field and evidence used for each objective's criterion.
CRITERIA = {
    "increase_sales": ("demand_score", "potentiel de demande (simulation Olist)", "projection"),
    "clear_stock": ("stock_score", "stock relatif", "stock"),
    "increase_engagement": ("engagement_score", "engagement Instagram relatif", "engagement"),
}


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Observation(_Model):
    id: str = Field(min_length=1)
    category: Category
    subject: str = Field(min_length=1)  # "business" or a product_id
    statement: str = Field(min_length=1)
    basis: Basis
    evidence_ids: tuple[str, ...] = ()
    missing_ids: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _grounded(self) -> "Observation":
        if self.basis == "missing" and not self.missing_ids:
            raise ValueError("a missing-information observation must cite missing items")
        if self.basis in ("fact", "assumption") and not self.evidence_ids:
            raise ValueError(f"a {self.basis} observation must cite evidence")
        return self


Confidence = Literal["high", "medium", "low", "none"]


def confidence_level(data_coverage: float) -> Confidence:
    """How much measured data supports a score (separate from the score itself).

    high: every weighted criterion is measured; medium: at least LOW_COVERAGE of the
    weight is measured; low: less; none: nothing measured (the score is the neutral 50).
    Uses the diagnosis' existing LOW_COVERAGE heuristic; it never changes a score.
    """
    if data_coverage >= 0.9999:
        return "high"
    if data_coverage >= LOW_COVERAGE:
        return "medium"
    return "low" if data_coverage > 0 else "none"


CRITERION_FIELD = {"demand": "projection", "trend": "projection", "stock": "stock",
                   "engagement": "engagement"}


class Contribution(_Model):
    """One row of the score breakdown, copied from the scoring engine."""

    criterion: Literal["demand", "trend", "stock", "engagement"]
    objective: Literal["increase_sales", "clear_stock", "increase_engagement"]
    status: Literal["known", "missing"]
    normalized_score: float | None
    value_used: float
    weight: float
    contribution: float
    # Why a missing criterion is missing; None when known.
    missing_reason: Literal["not_provided", "unavailable", "invalid"] | None = None


class ProductAssessment(_Model):
    product_id: str
    commercial_name: str | None
    rank: int = Field(ge=1)
    selected: bool
    eligible_for_promotion: bool
    strategic_score: float
    data_coverage: float = Field(ge=0, le=1)
    gap_to_selected: float | None  # Points below the selected product; None if none selected
    explanation: str
    strengths: tuple[Observation, ...]
    weaknesses: tuple[Observation, ...]
    data_status: Literal["complete", "partial", "none"] = "complete"
    confidence: Confidence = "high"  # Reliability of the score, not its value
    contributions: tuple[Contribution, ...] = ()  # sum(contribution) = strategic_score


class DataQuality(_Model):
    products_analysed: int = Field(ge=0)
    eligible_products: int = Field(ge=0)
    stock_known: int = Field(ge=0)
    price_confirmed: int = Field(ge=0)
    engagement_known: int = Field(ge=0)
    commercial_name_known: int = Field(ge=0)
    selected_data_coverage: float | None
    evidence_by_kind: dict[str, int]
    missing_items: int = Field(ge=0)
    demand_source: Literal["olist_simulation"]
    notes: tuple[Observation, ...]


class Readiness(_Model):
    level: Literal["insufficient", "limited", "sufficient"]
    blocking: tuple[str, ...]
    limiting: tuple[str, ...]

    @model_validator(mode="after")
    def _level(self) -> "Readiness":
        expected = ("insufficient" if self.blocking else "limited" if self.limiting
                    else "sufficient")
        if self.level != expected:
            raise ValueError(f"level must be {expected!r}")
        return self


class Diagnosis(_Model):
    selected_product_id: str | None
    situation: tuple[Observation, ...]
    products: tuple[ProductAssessment, ...]
    opportunities: tuple[Observation, ...]
    risks: tuple[Observation, ...]
    data_quality: DataQuality
    readiness: Readiness


# ---------- helpers ----------

def _value(ctx: StrategyContext, evidence_id: str):
    return ctx.get(evidence_id).value if ctx.has(evidence_id) else None


def _ids(ctx: StrategyContext, *ids: str) -> tuple[str, ...]:
    return tuple(i for i in ids if ctx.has(i))


def _missing(ctx: StrategyContext, *ids: str) -> tuple[str, ...]:
    known = {m.id for m in ctx.missing}
    return tuple(i for i in ids if i in known)


def _active(strategy: StrategyResult) -> list[str]:
    return [o for o, w in strategy.objective_weights_used.items() if w > 0 and o in CRITERIA]


def _reason(ctx: StrategyContext, pid: str, field: str) -> str:
    """Why a product's criterion is missing, as recorded in the context."""
    return next((m.reason for m in ctx.missing if m.subject == pid and m.field == field),
                "not_provided")


def _name(ctx: StrategyContext, pid: str) -> str | None:
    return _value(ctx, f"product.{pid}.name")


def _label(ctx: StrategyContext, pid: str) -> str:
    return _name(ctx, pid) or f"Produit sans nom commercial (réf. {pid[:8]})"


def _criterion_evidence(ctx, pid, objective):
    field = CRITERIA[objective][2]
    return _ids(ctx, f"product.{pid}.{field}"), _missing(ctx, f"missing.product.{pid}.{field}")


# ---------- product comparison ----------

def _strengths(ctx, score: ProductScore, active, comparable: bool):
    strengths, weaknesses = [], []
    if not comparable:
        return (), ()
    for objective in active:
        attribute, label, _ = CRITERIA[objective]
        value = getattr(score, attribute)
        if value is None:
            continue
        evidence, _ = _criterion_evidence(ctx, score.product_id, objective)
        kind = "simulation Olist" if objective == "increase_sales" else "données saisies"
        if value >= STRENGTH_SCORE:
            target = strengths
            text = (f"Point fort relatif : {label} de {value:.1f}/100 parmi les produits comparés "
                    f"({kind}).")
        elif value <= WEAKNESS_SCORE:
            target = weaknesses
            text = (f"Point faible relatif : {label} de {value:.1f}/100 parmi les produits comparés "
                    f"({kind}).")
        else:
            continue
        target.append(Observation(
            id=f"{'strength' if target is strengths else 'weakness'}.{score.product_id}.{objective}",
            category="strength" if target is strengths else "weakness",
            subject=score.product_id, statement=text, basis="calculated", evidence_ids=evidence))
    return tuple(strengths), tuple(weaknesses)


def _explain(ctx, score: ProductScore, selected: ProductScore | None, active, eligible_count):
    if selected is not None and score.product_id == selected.product_id:
        return (f"Produit retenu : meilleur indice stratégique parmi les {eligible_count} produit(s) "
                f"éligible(s) ({score.total_score:.1f}/100, indice relatif, pas une probabilité).")
    if not score.eligible_for_promotion:
        return "Non retenu : rupture confirmée, le produit n'est pas éligible à une promotion de vente."
    if selected is None:
        return "Aucun produit n'a été retenu."
    gap = selected.total_score - score.total_score
    if abs(gap) < NEAR_TIE_POINTS:
        return (f"Non retenu de justesse : quasi-égalité avec le produit retenu "
                f"({score.total_score:.1f} contre {selected.total_score:.1f}).")
    reasons = []
    deficits = []
    for objective in active:
        attribute, label, _ = CRITERIA[objective]
        mine, theirs = getattr(score, attribute), getattr(selected, attribute)
        if mine is not None and theirs is not None and theirs > mine:
            deficits.append((theirs - mine, label, mine, theirs))
    if deficits:
        _, label, mine, theirs = max(deficits)
        reasons.append(f"principal écart : {label} ({mine:.1f} contre {theirs:.1f})")
    if score.data_coverage < selected.data_coverage:
        reasons.append(f"données moins complètes (couverture {score.data_coverage:.0%} "
                       f"contre {selected.data_coverage:.0%})")
    detail = " ; ".join(reasons) if reasons else "écart réparti entre les critères"
    return f"Non retenu : {gap:.1f} point(s) de moins que le produit retenu ; {detail}."


def _products(ctx, strategy: StrategyResult, active):
    selected = strategy.recommended_product
    eligible = [p for p in strategy.ranked_products if p.eligible_for_promotion]
    comparable = len(eligible) > 1
    assessments = []
    for rank, score in enumerate(strategy.ranked_products, start=1):
        strengths, weaknesses = _strengths(ctx, score, active, comparable)
        assessments.append(ProductAssessment(
            product_id=score.product_id, commercial_name=_name(ctx, score.product_id), rank=rank,
            selected=selected is not None and score.product_id == selected.product_id,
            eligible_for_promotion=score.eligible_for_promotion,
            strategic_score=float(score.total_score), data_coverage=float(score.data_coverage),
            gap_to_selected=(None if selected is None
                             else round(float(selected.total_score - score.total_score), 2)),
            explanation=_explain(ctx, score, selected, active, len(eligible)),
            data_status=score.data_status,
            confidence=confidence_level(float(score.data_coverage)),
            contributions=tuple(Contribution(
                criterion=c.criterion, objective=c.objective, status=c.status,
                normalized_score=c.normalized_score, value_used=c.value_used,
                weight=c.weight, contribution=c.contribution,
                missing_reason=None if c.status == "known" else _reason(
                    ctx, score.product_id, CRITERION_FIELD[c.criterion]))
                for c in score.contributions),
            strengths=strengths, weaknesses=weaknesses,
        ))
    return tuple(assessments)


# ---------- situation, opportunities, risks ----------

def _situation(ctx, strategy: StrategyResult):
    obs = []
    objective_ids = tuple(e.id for e in ctx.evidence if e.field.startswith("objective."))
    labels = ", ".join(f"{OBJECTIVE_LABELS[e.field.split('.', 1)[1]]} ({e.value:.0%})"
                       for e in ctx.evidence if e.field.startswith("objective."))
    obs.append(Observation(id="situation.objectives", category="situation", subject="business",
                           statement=f"Objectifs déclarés, par importance : {labels}.",
                           basis="fact", evidence_ids=objective_ids))
    eligible = sum(p.eligible_for_promotion for p in strategy.ranked_products)
    total = len(strategy.ranked_products)
    obs.append(Observation(
        id="situation.products", category="situation", subject="business",
        statement=f"{total} produit(s) analysé(s), dont {eligible} éligible(s) à une promotion.",
        basis="calculated",
        evidence_ids=tuple(i for p in strategy.ranked_products
                           for i in _ids(ctx, f"product.{p.product_id}.stock"))))
    projections = tuple(e.id for e in ctx.of_kind("simulated") if e.field == "projection")
    if projections:
        obs.append(Observation(
            id="situation.demand_source", category="situation", subject="business",
            statement=("La demande vient d'une simulation historique Olist (Brésil, 2018) "
                       f"pour la semaine du {ctx.simulation_week} : ce ne sont pas les ventes "
                       "de la boutique."),
            basis="fact", evidence_ids=projections))
    resources = _ids(ctx, "business.weekly_minutes", "business.budget_mad")
    obs.append(Observation(
        id="situation.resources", category="situation", subject="business",
        statement=(f"Ressources déclarées : {_value(ctx, 'business.weekly_minutes')} minutes par "
                   f"semaine et {_value(ctx, 'business.budget_mad'):g} MAD de budget, non réparti "
                   "par ShopPilot ; la campagne actuelle reste organique (0 MAD)."),
        basis="fact", evidence_ids=resources))
    for field, label in (("has_physical_store", "Magasin physique"),
                         ("has_customer_contacts", "Liste de contacts clients")):
        evidence = _ids(ctx, f"business.{field}")
        if evidence:
            obs.append(Observation(
                id=f"situation.{field}", category="situation", subject="business",
                statement=ctx.get(evidence[0]).statement, basis="fact", evidence_ids=evidence))
        else:
            obs.append(Observation(
                id=f"situation.{field}", category="situation", subject="business",
                statement=f"{label} : non renseigné.", basis="missing",
                missing_ids=_missing(ctx, f"missing.business.{field}")))
    return tuple(obs)


def _opportunities(ctx, strategy: StrategyResult, channels: ChannelSelectionResult | None, active):
    obs = []
    selected = strategy.recommended_product
    if selected is not None:
        pid = selected.product_id
        stock = _value(ctx, f"product.{pid}.stock")
        ready = _ids(ctx, f"product.{pid}.stock", f"product.{pid}.price", f"product.{pid}.name")
        if isinstance(stock, int) and stock > 0 and len(ready) == 3:
            obs.append(Observation(
                id=f"opportunity.{pid}.ready", category="opportunity", subject=pid,
                statement=(f"{_label(ctx, pid)} peut être présenté avec un stock déclaré, un prix "
                           "confirmé en MAD et un nom commercial."),
                basis="calculated", evidence_ids=ready))
        if (selected.engagement_score is not None and selected.engagement_score >= STRENGTH_SCORE
                and len([p for p in strategy.ranked_products if p.engagement_score is not None]) > 1):
            obs.append(Observation(
                id=f"opportunity.{pid}.engagement", category="opportunity", subject=pid,
                statement=("Engagement Instagram du produit au-dessus de la médiane de la boutique "
                           f"({selected.engagement_score:.1f}/100 en relatif)."),
                basis="calculated", evidence_ids=_ids(ctx, f"product.{pid}.engagement")))
    if "clear_stock" in active:
        scored = [p for p in strategy.ranked_products
                  if p.eligible_for_promotion and p.stock_score is not None]
        if len(scored) > 1:
            top = max(scored, key=lambda p: p.stock_score)
            obs.append(Observation(
                id=f"opportunity.{top.product_id}.stock", category="opportunity",
                subject=top.product_id,
                statement=(f"Pour l'objectif de déstockage, {_label(ctx, top.product_id)} a le stock "
                           "déclaré le plus élevé parmi les produits éligibles."),
                basis="calculated", evidence_ids=_ids(ctx, f"product.{top.product_id}.stock")))
    if channels is not None:
        for rec in channels.recommendations:
            if (rec.level == "prioritaire" and rec.usage == "not_used"
                    and rec.feasibility == "feasible"):
                obs.append(Observation(
                    id=f"opportunity.channel.{rec.channel_id}", category="opportunity",
                    subject="business",
                    statement=(f"{rec.name} est jugé prioritaire pour ce profil et n'est pas encore "
                               "utilisé (adéquation fondée sur les hypothèses initiales de ShopPilot)."),
                    basis="assumption", evidence_ids=_ids(ctx, "business.channels_used")))
    return tuple(obs)


def _risks(ctx, strategy: StrategyResult, active):
    obs = []
    selected = strategy.recommended_product
    if not strategy.ranked_products:
        obs.append(Observation(id="risk.no_product", category="risk", subject="business",
                               statement="Aucun produit à analyser.", basis="calculated"))
    elif selected is None:
        obs.append(Observation(
            id="risk.no_eligible_product", category="risk", subject="business",
            statement="Aucun produit éligible : tous les produits analysés sont en rupture confirmée.",
            basis="fact",
            evidence_ids=tuple(i for p in strategy.ranked_products
                               for i in _ids(ctx, f"product.{p.product_id}.stock"))))
    if selected is not None:
        pid = selected.product_id
        for field, text in (
            ("stock", "Stock du produit retenu inconnu : aucune disponibilité ne peut être affirmée."),
            ("price", "Prix du produit retenu non confirmé en MAD : aucun prix dans les contenus."),
            ("name", "Produit retenu sans nom commercial : aucune caractéristique ne peut être citée."),
        ):
            missing = _missing(ctx, f"missing.product.{pid}.{field}")
            if missing:
                obs.append(Observation(id=f"risk.{pid}.{field}", category="risk", subject=pid,
                                       statement=text, basis="missing", missing_ids=missing))
        stock = _value(ctx, f"product.{pid}.stock")
        projection = _value(ctx, f"product.{pid}.projection")
        if isinstance(stock, int) and stock > 0 and projection is not None and stock < projection:
            obs.append(Observation(
                id=f"risk.{pid}.stock_below_projection", category="risk", subject=pid,
                statement=("Stock déclaré inférieur à la projection simulée : risque de rupture "
                           "pendant la campagne (projection issue de la simulation Olist)."),
                basis="calculated",
                evidence_ids=_ids(ctx, f"product.{pid}.stock", f"product.{pid}.projection")))
        units_30d = _value(ctx, f"product.{pid}.units_previous_30d")
        if "increase_sales" in active and units_30d is not None and units_30d < LOW_VOLUME_UNITS:
            obs.append(Observation(
                id=f"risk.{pid}.low_volume_trend", category="risk", subject=pid,
                statement=(f"Tendance calculée sur moins de {LOW_VOLUME_UNITS:g} unités simulées en "
                           "30 jours : elle est peu fiable."),
                basis="calculated", evidence_ids=_ids(ctx, f"product.{pid}.units_previous_30d")))
        if selected.data_coverage < LOW_COVERAGE:
            obs.append(Observation(
                id=f"risk.{pid}.coverage", category="risk", subject=pid,
                statement=(f"Seulement {selected.data_coverage:.0%} des critères pondérés sont "
                           "renseignés pour le produit retenu."),
                basis="calculated"))
    if "increase_sales" in active and ctx.of_kind("simulated"):
        obs.append(Observation(
            id="risk.simulated_demand", category="risk", subject="business",
            statement=("L'objectif de ventes est évalué sur une simulation historique, sans ventes "
                       "réelles de la boutique."),
            basis="fact",
            evidence_ids=tuple(e.id for e in ctx.of_kind("simulated") if e.field == "projection")))
    audience = _ids(ctx, "business.target_customers")
    if audience and ctx.get(audience[0]).kind == "assumption":
        obs.append(Observation(
            id="risk.audience_assumption", category="risk", subject="business",
            statement="La clientèle visée est une hypothèse du commerçant, non vérifiée.",
            basis="assumption", evidence_ids=audience))
    elif not audience:
        obs.append(Observation(
            id="risk.audience_missing", category="risk", subject="business",
            statement="Clientèle visée non renseignée : aucun segment ne peut être priorisé.",
            basis="missing", missing_ids=_missing(ctx, "missing.business.target_customers")))
    return tuple(obs)


def _data_quality(ctx, strategy: StrategyResult):
    pids = [p.product_id for p in strategy.ranked_products]
    count = lambda field: sum(ctx.has(f"product.{pid}.{field}") for pid in pids)
    kinds = {}
    for e in ctx.evidence:
        kinds[e.kind] = kinds.get(e.kind, 0) + 1
    notes = tuple(
        Observation(id=f"data_quality.gap.{i}", category="data_quality", subject="business",
                    statement=gap, basis="calculated")
        for i, gap in enumerate(strategy.data_gaps, start=1))
    selected = strategy.recommended_product
    return DataQuality(
        products_analysed=len(pids),
        eligible_products=sum(p.eligible_for_promotion for p in strategy.ranked_products),
        stock_known=count("stock"), price_confirmed=count("price"),
        engagement_known=count("engagement"), commercial_name_known=count("name"),
        selected_data_coverage=None if selected is None else float(selected.data_coverage),
        evidence_by_kind=dict(sorted(kinds.items())), missing_items=len(ctx.missing),
        demand_source="olist_simulation", notes=notes,
    )


def _readiness(ctx, strategy: StrategyResult, active):
    blocking, limiting = [], []
    selected = strategy.recommended_product
    if not strategy.ranked_products:
        blocking.append("Aucun produit à analyser.")
    elif selected is None:
        blocking.append("Aucun produit éligible à une promotion (rupture confirmée partout).")
    else:
        pid = selected.product_id
        for field, text in (("stock", "stock du produit retenu inconnu"),
                            ("price", "prix du produit retenu non confirmé en MAD"),
                            ("name", "nom commercial du produit retenu absent")):
            if _missing(ctx, f"missing.product.{pid}.{field}"):
                limiting.append(text)
        if "increase_engagement" in active and _missing(ctx, f"missing.product.{pid}.engagement"):
            limiting.append("statistiques Instagram du produit retenu absentes")
        if selected.data_coverage < 1:
            limiting.append(f"critères pondérés renseignés à {selected.data_coverage:.0%}")
    if "increase_sales" in active and ctx.of_kind("simulated"):
        limiting.append("demande issue d'une simulation, sans ventes réelles de la boutique")
    audience = _ids(ctx, "business.target_customers")
    if not audience:
        limiting.append("clientèle visée non renseignée")
    elif ctx.get(audience[0]).kind == "assumption":
        limiting.append("clientèle visée fondée sur une hypothèse")
    level = "insufficient" if blocking else "limited" if limiting else "sufficient"
    return Readiness(level=level, blocking=tuple(blocking), limiting=tuple(limiting))


def build_diagnosis(
    context: StrategyContext,
    strategy: StrategyResult,
    channels: ChannelSelectionResult | None = None,
) -> Diagnosis:
    """Explain the situation and the existing ranking; no new decision is made."""
    missing_products = [p.product_id for p in strategy.ranked_products
                        if p.product_id not in context.product_ids]
    if missing_products:
        raise ValueError("the context does not describe every ranked product")
    active = _active(strategy)
    selected = strategy.recommended_product
    return Diagnosis(
        selected_product_id=None if selected is None else selected.product_id,
        situation=_situation(context, strategy),
        products=_products(context, strategy, active),
        opportunities=_opportunities(context, strategy, channels, active),
        risks=_risks(context, strategy, active),
        data_quality=_data_quality(context, strategy),
        readiness=_readiness(context, strategy, active),
    )
