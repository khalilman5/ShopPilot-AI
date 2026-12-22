"""Deterministic, explainable product opportunity ranking.

This is a decision-support score, not a probability of conversion or sales.
Signals missing for every product are excluded and the weights re-normalized.
A product with incomplete data is moved towards a neutral score (50) so that it
stays comparable with fully measured products.
Comparison scales use products that can be promoted only, so a sold-out product
never influences the others. It is still scored, for display, on their scale.
"""

from __future__ import annotations

from math import log2
from statistics import fmean, median
from typing import Iterable

from .models import (
    BusinessProfile, ProductCandidate, ProductScore, ScoreContribution, StrategyResult,
)


NEUTRAL = 50.0  # Used when a value cannot be compared or is unknown


def _minmax(value: float, reference: list[float]) -> float:
    """Place a value between the lowest and highest reference values."""
    low, high = min(reference), max(reference)
    if high == low:
        return NEUTRAL  # No difference to measure
    return max(0.0, min(100.0, 100.0 * (value - low) / (high - low)))


def _trend_score(units_7d: float, units_30d: float) -> float:
    """Compare recent daily sales with the preceding 23 days.

    The input windows overlap: previous_23d = max(30d - 7d, 0).
    The score is bounded to [0, 100], with 50 representing stable demand.
    """
    previous_23d = max(units_30d - units_7d, 0.0)
    recent_rate = units_7d / 7.0
    previous_rate = previous_23d / 23.0

    if previous_rate == 0:
        return 100.0 if recent_rate > 0 else 50.0
    if recent_rate == 0:
        return 0.0

    ratio = recent_rate / previous_rate
    return max(0.0, min(100.0, 50.0 + 25.0 * log2(ratio)))


def _relative_engagement(rate: float, reference: list[float]) -> float:
    """Compare an engagement rate with the shop's typical rate, on a log2 scale.

    score = 50 + 25 * log2(rate / centre), bounded to [0, 100]:
    50 is the centre, 75 twice the centre, 25 half of it, and 0 % gives 0.
    The centre is the median of the measured rates (robust to one outlier). When
    the median is 0 % (half of the products or more at 0 %), the ratio would be
    undefined, so the mean of the measured rates is used instead (it is > 0 as
    soon as the rates differ). When all measured rates are equal (one product,
    ties, all at 0 %), there is nothing to compare: every product gets 50.
    """
    if max(reference) == min(reference):
        return NEUTRAL
    centre = median(reference) or fmean(reference)
    if rate <= 0:
        return 0.0
    return max(0.0, min(100.0, NEUTRAL + 25.0 * log2(rate / centre)))


def _by_id(
    products: list[ProductCandidate],
    reference_products: list[ProductCandidate],
    field: str,
    scale,
) -> dict[str, float]:
    """Score one field for every product, on a scale set by the reference products.

    Unknown values are left out. The result is empty when no reference product
    has a value, because the criterion cannot then compare anything.
    """
    reference = [
        float(getattr(p, field)) for p in reference_products
        if getattr(p, field) is not None
    ]
    if not reference:
        return {}
    return {
        p.product_id: scale(float(getattr(p, field)), reference)
        for p in products if getattr(p, field) is not None
    }


def rank_products(
    products: Iterable[ProductCandidate],
    profile: BusinessProfile,
) -> StrategyResult:
    """Rank products using available demand, stock and engagement signals."""
    items = list(products)
    if not items:
        return StrategyResult(
            business_name=profile.business_name,
            objective_weights_used={},
            ranked_products=(),
            data_gaps=("Aucun produit candidat n'a été fourni.",),
            decision_notes=("Aucune recommandation produit ne peut être calculée.",),
        )

    # Sold-out products are compared with each other only when nothing is available.
    reference = [p for p in items if p.stock_quantity != 0] or items

    demand_scores = _by_id(items, reference, "predicted_units_7d", _minmax)
    stock_scores = _by_id(items, reference, "stock_quantity", _minmax)
    engagement_scores = _by_id(items, reference, "engagement_score", _relative_engagement)
    for product in items:
        if product.stock_quantity == 0 and stock_scores:
            stock_scores[product.product_id] = 0.0

    # A signal is available only if at least one reference product has a value.
    demand_available = bool(demand_scores)
    stock_available = bool(stock_scores)
    engagement_available = bool(engagement_scores)

    active_weights: dict[str, float] = {}
    if "increase_sales" in profile.objectives and demand_available:
        active_weights["increase_sales"] = profile.objective_weights["increase_sales"]
    if "clear_stock" in profile.objectives and stock_available:
        active_weights["clear_stock"] = profile.objective_weights["clear_stock"]
    if "increase_engagement" in profile.objectives and engagement_available:
        active_weights["increase_engagement"] = profile.objective_weights["increase_engagement"]

    weight_total = sum(active_weights.values())
    normalized_weights = {key: value / weight_total for key, value in active_weights.items()} if weight_total else {}

    scores: list[ProductScore] = []
    for product in items:
        demand_score = demand_scores.get(product.product_id)
        stock_score = stock_scores.get(product.product_id)
        engagement_score = engagement_scores.get(product.product_id)
        trend_score = _trend_score(product.units_sold_7d, product.units_sold_30d)

        components: list[tuple[float, float]] = []
        reasons: list[str] = []
        warnings: list[str] = []
        rows: list[ScoreContribution] = []

        def row(criterion, objective, value, weight):
            used = NEUTRAL if value is None else value
            rows.append(ScoreContribution(
                criterion=criterion, objective=objective,
                status="missing" if value is None else "known",
                normalized_score=None if value is None else round(value, 2),
                value_used=round(used, 2), weight=round(weight, 4),
                contribution=round(weight * used, 4),
            ))

        # Numerical breakdown, identical to the formula below: the sales signal is
        # 75 % demand + 25 % trend, and needs the demand forecast.
        if "increase_sales" in normalized_weights:
            weight = normalized_weights["increase_sales"]
            row("demand", "increase_sales", demand_score, 0.75 * weight)
            row("trend", "increase_sales", trend_score if demand_score is not None else None,
                0.25 * weight)
        if "clear_stock" in normalized_weights:
            row("stock", "clear_stock", stock_score, normalized_weights["clear_stock"])
        if "increase_engagement" in normalized_weights:
            row("engagement", "increase_engagement", engagement_score,
                normalized_weights["increase_engagement"])

        if "increase_sales" in normalized_weights and demand_score is not None:
            # Demand is the primary signal; trend moderates it.
            sales_signal = 0.75 * demand_score + 0.25 * trend_score
            components.append((normalized_weights["increase_sales"], sales_signal))
            reasons.append(f"Potentiel de demande : {demand_score:.1f}/100.")
            reasons.append(f"Tendance récente : {trend_score:.1f}/100.")

        if "clear_stock" in normalized_weights and stock_score is not None:
            components.append((normalized_weights["clear_stock"], stock_score))

        if "increase_engagement" in normalized_weights and engagement_score is not None:
            components.append((normalized_weights["increase_engagement"], engagement_score))
            reasons.append(
                f"Engagement Instagram : {product.engagement_score:.2f} %, soit "
                f"{engagement_score:.1f}/100 par rapport à la médiane de la boutique."
            )

        # Stock safety applies whatever the selected objectives are.
        if product.stock_quantity is None:
            warnings.append("Stock inconnu : vérifier manuellement avant toute publication commerciale.")
        elif product.stock_quantity == 0:
            warnings.append("Rupture confirmée : promotion de vente interdite.")
        elif (
            product.predicted_units_7d is not None
            and product.predicted_units_7d > product.stock_quantity
        ):
            warnings.append("Stock inférieur à la demande prévue : risque de rupture.")
        elif "clear_stock" in normalized_weights:
            reasons.append("Stock disponible pour une éventuelle campagne de déstockage.")

        if product.engagement_score is None and "increase_engagement" in profile.objectives:
            warnings.append("Données Instagram absentes : objectif engagement non mesuré pour ce produit.")

        # Missing criteria are excluded and the known weights re-normalized. The
        # result is then moved towards the neutral value in proportion to what is
        # missing, so that an unknown value never beats a good measured one.
        coverage = sum(weight for weight, _ in components)
        known_score = (
            sum(weight * value for weight, value in components) / coverage
            if coverage else NEUTRAL
        )
        total_score = coverage * known_score + (1.0 - coverage) * NEUTRAL
        if normalized_weights and coverage < 0.9999:
            warnings.append(
                f"Données incomplètes : {coverage:.0%} des critères pondérés sont connus ; "
                "le score est ramené vers la valeur neutre (50)."
            )

        scores.append(ProductScore(
            product_id=product.product_id,
            name=product.name,
            total_score=round(total_score, 2),
            demand_score=round(demand_score, 2) if demand_score is not None else None,
            stock_score=round(stock_score, 2) if stock_score is not None else None,
            engagement_score=round(engagement_score, 2) if engagement_score is not None else None,
            trend_score=round(trend_score, 2),
            eligible_for_promotion=product.stock_quantity != 0,
            reasons=tuple(reasons),
            warnings=tuple(warnings),
            data_coverage=round(coverage, 4),
            known_criteria_score=round(known_score, 2),
            data_status=("none" if not normalized_weights or coverage == 0
                         else "complete" if coverage >= 0.9999 else "partial"),
            contributions=tuple(rows),
        ))

    # Equal scores: the product supported by more measured data comes first, so
    # missing data never wins a tie.
    scores.sort(key=lambda item: (item.eligible_for_promotion, item.total_score,
                                  item.data_coverage), reverse=True)

    known_demand = [
        p.predicted_units_7d for p in reference if p.predicted_units_7d is not None
    ]
    gaps: list[str] = []
    if not demand_available:
        gaps.append("Prévisions indisponibles : le critère de ventes est exclu du score.")
    if not stock_available:
        gaps.append("Stock indisponible : le critère de gestion du stock est exclu du score.")
    if not engagement_available:
        gaps.append("Métriques Instagram indisponibles : le critère d'engagement est exclu du score.")
    if len(reference) == 1:
        gaps.append("Un seul produit disponible à comparer : les scores relatifs sont neutres et ne permettent pas de comparaison.")
    elif len(known_demand) > 1 and len(set(known_demand)) == 1:
        gaps.append("Prévisions identiques : la demande ne départage pas les produits.")

    notes = ["Le score est un indicateur multicritère, pas une probabilité de vente."]
    notes.append("Les poids ont été renormalisés selon les signaux réellement disponibles.")
    if not any(score.eligible_for_promotion for score in scores):
        notes.append("Aucun produit éligible à la promotion : tous sont en rupture de stock.")
    if profile.budget_mad == 0:
        notes.append("Budget nul : seules des actions organiques pourront être proposées.")

    return StrategyResult(
        business_name=profile.business_name,
        objective_weights_used={k: round(v, 4) for k, v in normalized_weights.items()},
        ranked_products=tuple(scores),
        data_gaps=tuple(gaps),
        decision_notes=tuple(notes),
        selected_objectives=tuple(profile.objectives),
        evaluable_objectives=tuple(
            objective for objective in profile.objectives
            if objective in active_weights
        ),
        unavailable_objectives=tuple(
            objective for objective in profile.objectives
            if objective not in active_weights
        ),
    )
