"""Strategic planning and measurement (J3), deterministic and resource-bound.

The plan says what to measure, how, from which source, and when to review the
strategy. It never sets a numerical target, a budget split, an expected revenue
or a conversion rate: targets stay "not_set" until a baseline has been measured.
A baseline is "available" only when it comes from declared or calculated
evidence; simulated Olist figures are never a baseline for the shop.
Channel roles and time figures only restate the channel engine and the
merchant's declared time.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .channels import ChannelSelectionResult
from .context import StrategyContext
from .models import StrategyResult

EXECUTED_CHANNEL = "instagram"  # Same as strategy.brief: the only channel with generated content.
CAMPAIGN_DAYS = 7  # The existing campaign plan covers one week.

Role = Literal["executed", "recommended_not_generated", "not_suitable"]


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Baseline(_Model):
    status: Literal["available", "to_establish", "unavailable"]
    value: float | int | None = None
    unit: str
    evidence_ids: tuple[str, ...] = ()
    missing_ids: tuple[str, ...] = ()
    note: str

    @model_validator(mode="after")
    def _grounded(self) -> "Baseline":
        if self.status == "available" and (self.value is None or not self.evidence_ids):
            raise ValueError("an available baseline needs a value and its evidence")
        if self.status != "available" and self.value is not None:
            raise ValueError("only an available baseline has a value")
        return self


class KPI(_Model):
    id: str = Field(min_length=1)
    objective: Literal["increase_sales", "clear_stock", "increase_engagement", "follow_up"]
    product_id: str | None
    name: str
    how_to_measure: str
    measurement_source: str
    tracked_in_shoppilot: bool
    frequency: str
    baseline: Baseline
    target_status: Literal["not_set"]  # No target is ever invented
    target_rule: str
    data_to_collect: tuple[str, ...]


class ReviewCondition(_Model):
    id: str = Field(min_length=1)
    trigger: str
    action: str
    evidence_ids: tuple[str, ...] = ()
    missing_ids: tuple[str, ...] = ()


class ChannelRole(_Model):
    channel_id: str
    name: str
    level: str
    role: Role
    weekly_minutes_estimate: tuple[int, int]  # (minimum, typical), ShopPilot assumption
    note: str


class TimeAllocation(_Model):
    weekly_minutes_available: int = Field(ge=0)
    executed_channel: Literal["instagram"]
    executed_channel_estimate: tuple[int, int]
    executed_channel_fits: bool  # Minimum estimate within the declared time
    other_priority_channels: tuple[str, ...]
    priority_channels_minimum_total: int = Field(ge=0)
    priority_channels_fit: bool
    evidence_ids: tuple[str, ...]
    note: str


class BudgetPosition(_Model):
    declared_mad: float = Field(ge=0)
    campaign_mad: float = Field(ge=0)
    allocation_status: Literal["not_available"]
    evidence_ids: tuple[str, ...]
    note: str


class MeasurementPlan(_Model):
    product_id: str | None
    kpis: tuple[KPI, ...]
    review_conditions: tuple[ReviewCondition, ...]
    channel_roles: tuple[ChannelRole, ...]
    time_allocation: TimeAllocation | None
    budget: BudgetPosition
    data_to_collect: tuple[str, ...]

    @model_validator(mode="after")
    def _consistency(self) -> "MeasurementPlan":
        ids = [k.id for k in self.kpis] + [r.id for r in self.review_conditions]
        if len(ids) != len(set(ids)):
            raise ValueError("KPI and review identifiers must be unique")
        if sum(r.role == "executed" for r in self.channel_roles) > 1:
            raise ValueError("only one channel is executed")
        return self


def channel_role(channel_id: str, level: str) -> Role:
    """Same mapping as strategy.brief (checked by a test)."""
    if channel_id == EXECUTED_CHANNEL:
        return "executed"
    return "not_suitable" if level == "non_adapte" else "recommended_not_generated"


def _ids(ctx: StrategyContext, *ids: str) -> tuple[str, ...]:
    return tuple(i for i in ids if ctx.has(i))


def _missing(ctx: StrategyContext, *ids: str) -> tuple[str, ...]:
    known = {m.id for m in ctx.missing}
    return tuple(i for i in ids if i in known)


def _value(ctx, evidence_id):
    return ctx.get(evidence_id).value if ctx.has(evidence_id) else None


NO_TARGET = ("Aucun objectif chiffré : à fixer par le commerçant après au moins une semaine "
             "mesurée, en comparant avec la référence.")


def _sales_kpis(ctx, pid):
    return (
        KPI(id="sales.info_requests", objective="increase_sales", product_id=pid,
            name="Comptes uniques ayant envoyé INFO en message privé",
            how_to_measure=("Compter une seule fois chaque compte qui envoie INFO en DM pendant les "
                            f"{CAMPAIGN_DAYS} jours de la campagne."),
            measurement_source="Comptage manuel du commerçant dans les messages Instagram",
            tracked_in_shoppilot=False, frequency=f"À la fin de la campagne (jour {CAMPAIGN_DAYS})",
            baseline=Baseline(status="to_establish", unit="comptes",
                              note="Aucun comptage précédent n'est enregistré dans ShopPilot : "
                                   "la première semaine sert de référence."),
            target_status="not_set", target_rule=NO_TARGET,
            data_to_collect=("Nombre de comptes uniques ayant envoyé INFO sur la semaine.",)),
        KPI(id="sales.units_sold", objective="increase_sales", product_id=pid,
            name="Unités vendues du produit pendant la campagne",
            how_to_measure="Relever les ventes réelles du produit pendant la semaine de campagne.",
            measurement_source="Registre de ventes du commerçant (non saisi dans ShopPilot)",
            tracked_in_shoppilot=False, frequency="Hebdomadaire",
            baseline=Baseline(status="to_establish", unit="unités",
                              note="Les chiffres de la simulation Olist ne sont pas une référence "
                                   "pour la boutique ; aucune vente réelle n'est enregistrée."),
            target_status="not_set", target_rule=NO_TARGET,
            data_to_collect=("Ventes réelles du produit sur la semaine précédant la campagne.",
                             "Ventes réelles du produit pendant la campagne.")),
    )


def _stock_kpi(ctx, pid):
    evidence = _ids(ctx, f"product.{pid}.stock")
    if evidence:
        baseline = Baseline(status="available", value=_value(ctx, evidence[0]), unit="unités",
                            evidence_ids=evidence,
                            note="Stock déclaré dans le catalogue au moment de l'analyse.")
        collect = ("Stock du produit à la fin de la semaine, saisi dans le catalogue.",)
    else:
        baseline = Baseline(status="unavailable", unit="unités",
                            missing_ids=_missing(ctx, f"missing.product.{pid}.stock"),
                            note="Stock inconnu : renseigner le stock avant de suivre ce KPI.")
        collect = ("Stock actuel du produit.", "Stock du produit à la fin de la semaine.")
    return KPI(id="stock.units_cleared", objective="clear_stock", product_id=pid,
               name="Baisse du stock déclaré du produit",
               how_to_measure="Comparer le stock saisi au début et à la fin de la semaine.",
               measurement_source="Catalogue ShopPilot (stock saisi par le commerçant)",
               tracked_in_shoppilot=True, frequency="Hebdomadaire", baseline=baseline,
               target_status="not_set", target_rule=NO_TARGET, data_to_collect=collect)


def _engagement_kpi(ctx, pid):
    evidence = _ids(ctx, f"product.{pid}.engagement")
    if evidence:
        baseline = Baseline(status="available", value=_value(ctx, evidence[0]), unit="%",
                            evidence_ids=evidence,
                            note="Taux calculé à partir des statistiques Instagram saisies.")
    else:
        baseline = Baseline(status="to_establish", unit="%",
                            missing_ids=_missing(ctx, f"missing.product.{pid}.engagement"),
                            note="Aucune statistique Instagram saisie pour ce produit.")
    return KPI(id="engagement.rate", objective="increase_engagement", product_id=pid,
               name="Taux d'engagement Instagram du produit",
               how_to_measure=("Saisir les vues, mentions J'aime, commentaires et partages des "
                               "publications du produit ; ShopPilot calcule le taux."),
               measurement_source="Statistiques Instagram saisies dans le catalogue ShopPilot",
               tracked_in_shoppilot=True, frequency="Hebdomadaire", baseline=baseline,
               target_status="not_set", target_rule=NO_TARGET,
               data_to_collect=("Vues, J'aime, commentaires et partages des publications de la "
                                "semaine.",))


def _follow_up_kpi():
    return KPI(id="follow_up.requests", objective="follow_up", product_id=None,
               name="Demandes reçues pendant la rupture",
               how_to_measure=("Compter une seule fois chaque compte qui demande des informations "
                               "sur le produit pendant la rupture."),
               measurement_source="Comptage manuel du commerçant dans les messages Instagram",
               tracked_in_shoppilot=False, frequency=f"À la fin de la semaine (jour {CAMPAIGN_DAYS})",
               baseline=Baseline(status="to_establish", unit="comptes",
                                 note="Aucun comptage précédent n'est enregistré dans ShopPilot."),
               target_status="not_set",
               target_rule="Aucun objectif : ce suivi sert à décider du réapprovisionnement.",
               data_to_collect=("Nombre de comptes ayant demandé le produit pendant la rupture.",))


def _objectives(ctx):
    return [e.field.split(".", 1)[1] for e in ctx.evidence
            if e.field.startswith("objective.") and e.value > 0]


def _reviews(ctx, pid):
    reviews = []
    if pid is not None:
        reviews.append(ReviewCondition(
            id="review.stock_out", trigger="Le stock déclaré du produit passe à 0.",
            action="Suspendre la promotion de vente et ne suivre que les demandes existantes.",
            evidence_ids=_ids(ctx, f"product.{pid}.stock")))
        stock_missing = _missing(ctx, f"missing.product.{pid}.stock")
        if stock_missing:
            reviews.append(ReviewCondition(
                id="review.stock_unknown", trigger="Le stock du produit est inconnu.",
                action="Vérifier et saisir le stock avant toute publication.",
                missing_ids=stock_missing))
        price_missing = _missing(ctx, f"missing.product.{pid}.price")
        if price_missing:
            reviews.append(ReviewCondition(
                id="review.price_unconfirmed", trigger="Le prix en MAD n'est pas confirmé.",
                action="Confirmer le prix avant de le mentionner ; sinon, aucun prix publié.",
                missing_ids=price_missing))
    reviews += [
        ReviewCondition(
            id="review.end_of_week", trigger=f"Fin de la campagne (jour {CAMPAIGN_DAYS}).",
            action=("Relever les KPI, les comparer à la référence et décider de la suite ; "
                    "fixer un premier objectif seulement après une semaine mesurée.")),
        ReviewCondition(
            id="review.catalogue_update",
            trigger="Le stock, le prix ou les statistiques Instagram sont mis à jour.",
            action="Relancer l'analyse : le classement et le diagnostic peuvent changer."),
        ReviewCondition(
            id="review.profile_update",
            trigger=("Les objectifs, leur importance, le magasin physique, la liste de contacts "
                     "ou le temps disponible changent."),
            action="Relancer l'analyse et la sélection des canaux.",
            evidence_ids=_ids(ctx, "business.weekly_minutes")),
        ReviewCondition(
            id="review.real_sales",
            trigger="Des ventes réelles de la boutique deviennent disponibles.",
            action="Les utiliser à la place de la simulation Olist pour évaluer la demande.",
            evidence_ids=tuple(e.id for e in ctx.of_kind("simulated") if e.field == "projection")),
    ]
    return tuple(reviews)


def _channels(selection: ChannelSelectionResult | None):
    if selection is None:
        return ()
    notes = {
        "executed": "Canal de la campagne générée (contenus Instagram uniquement).",
        "recommended_not_generated": "Recommandation pour plus tard : aucun contenu n'est généré.",
        "not_suitable": "Non adapté actuellement au profil déclaré.",
    }
    roles = []
    for rec in selection.recommendations:
        role = channel_role(rec.channel_id, rec.level)
        roles.append(ChannelRole(
            channel_id=rec.channel_id, name=rec.name, level=rec.level, role=role,
            weekly_minutes_estimate=tuple(int(m) for m in rec.weekly_minutes_estimate),
            note=notes[role]))
    return tuple(roles)


def _time(ctx, selection: ChannelSelectionResult | None):
    if selection is None:
        return None
    minutes = int(_value(ctx, "business.weekly_minutes"))
    by_id = {r.channel_id: r for r in selection.recommendations}
    executed = by_id[EXECUTED_CHANNEL]
    others = [r for r in selection.recommendations
              if r.level == "prioritaire" and r.channel_id != EXECUTED_CHANNEL]
    minimum = executed.weekly_minutes_estimate[0] + sum(r.weekly_minutes_estimate[0] for r in others)
    return TimeAllocation(
        weekly_minutes_available=minutes, executed_channel=EXECUTED_CHANNEL,
        executed_channel_estimate=tuple(int(m) for m in executed.weekly_minutes_estimate),
        executed_channel_fits=executed.weekly_minutes_estimate[0] <= minutes,
        other_priority_channels=tuple(r.channel_id for r in others),
        priority_channels_minimum_total=int(minimum),
        priority_channels_fit=minimum <= minutes,
        evidence_ids=_ids(ctx, "business.weekly_minutes"),
        note=("Les temps par canal sont des hypothèses initiales de ShopPilot. La campagne "
              "Instagram respecte le temps total déclaré ; ShopPilot ne répartit pas encore le "
              "temps entre plusieurs canaux."),
    )


def build_measurement_plan(
    context: StrategyContext,
    strategy: StrategyResult,
    channels: ChannelSelectionResult | None = None,
) -> MeasurementPlan:
    """KPIs, baselines, review conditions, channel roles and time figures; no target."""
    selected = strategy.recommended_product
    pid = None if selected is None else selected.product_id
    if pid is not None and pid not in context.product_ids:
        raise ValueError("the context does not describe the selected product")
    kpis: list[KPI] = []
    if pid is None:
        # Follow-up only when products exist but are all out of stock; no product, no KPI.
        if strategy.ranked_products:
            kpis.append(_follow_up_kpi())
    else:
        for objective in _objectives(context):
            if objective == "increase_sales":
                kpis += _sales_kpis(context, pid)
            elif objective == "clear_stock":
                kpis.append(_stock_kpi(context, pid))
            elif objective == "increase_engagement":
                kpis.append(_engagement_kpi(context, pid))
    collect = tuple(dict.fromkeys(item for k in kpis for item in k.data_to_collect))
    return MeasurementPlan(
        product_id=pid,
        kpis=tuple(kpis),
        review_conditions=_reviews(context, pid),
        channel_roles=_channels(channels),
        time_allocation=_time(context, channels),
        budget=BudgetPosition(
            declared_mad=float(_value(context, "business.budget_mad")), campaign_mad=0.0,
            allocation_status="not_available", evidence_ids=_ids(context, "business.budget_mad"),
            note=("Budget déclaré enregistré mais non réparti : la répartition du budget n'est pas "
                  "encore disponible et la campagne reste organique.")),
        data_to_collect=collect,
    )


__all__ = ["MeasurementPlan", "build_measurement_plan", "channel_role"]
