"""Evidence registry: every fact the Strategy Agent may rely on, typed and traceable.

Nothing here is verified by ShopPilot against an external source. The kinds are:

- declared: entered by the merchant (profile, catalogue). Trusted as stated, not verified.
- calculated: computed by ShopPilot from declared values (e.g. engagement rate).
- simulated: historical Olist simulation (Brazil, 2018). Never the shop's sales.
- assumption: stated by the merchant as a hypothesis (e.g. target audience).

Unknown information is never an evidence item: it is a MissingItem. Unknown
stock stays distinct from zero, and a price is a MAD price only when it was
entered by the merchant and differs from the historical Olist price (same rule
as test_gemini.prix_confirme_mad, checked by a test).

Evidence identifiers are stable ("business.city", "product.<id>.stock") so that
future recommendations can cite them.
"""

from __future__ import annotations

from math import isfinite
from typing import Iterable, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .brief import _commercial_name
from .models import BusinessProfile, ProductCandidate
from .profile import BUSINESS_TYPE_LABELS, CHANNEL_LABELS, OBJECTIVE_LABELS, YES_NO_LABELS

EvidenceKind = Literal["declared", "calculated", "simulated", "assumption"]
# How the information may be used in customer-facing content later on.
ContentUse = Literal["allowed", "context_only", "not_allowed"]

RELIABILITY = {
    "declared": "Déclaré par le commerçant, non vérifié par ShopPilot.",
    "calculated": "Calculé par ShopPilot à partir de données déclarées.",
    "simulated": "Simulation historique Olist (Brésil, 2018) : pas une donnée de la boutique.",
    "assumption": "Hypothèse du commerçant, non vérifiée.",
}


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Evidence(_Model):
    id: str = Field(min_length=1)
    subject: str = Field(min_length=1)  # "business" or a product_id
    field: str = Field(min_length=1)
    statement: str = Field(min_length=1)  # French, as it could be shown to the merchant
    value: str | bool | int | float | tuple[str, ...] | None = None
    source: str = Field(min_length=1)  # Where the value comes from
    kind: EvidenceKind
    reliability: str = Field(min_length=1)
    content_use: ContentUse
    caveat: str | None = None


MissingReason = Literal["not_provided", "unavailable", "invalid"]
# not_provided: the merchant has not entered it; unavailable: it cannot be computed
# (no forecast, Instagram statistics with 0 view); invalid: a saved value was refused.
REASON_FIELDS = ("stock", "price", "engagement")
MISSING_REASONS = ("not_provided", "unavailable", "invalid")


class MissingItem(_Model):
    id: str = Field(min_length=1)
    subject: str = Field(min_length=1)
    field: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    impact: str = Field(min_length=1)  # What cannot be done reliably without it
    reason: MissingReason = "not_provided"


class StrategyContext(_Model):
    simulation_week: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    product_ids: tuple[str, ...]
    evidence: tuple[Evidence, ...]
    missing: tuple[MissingItem, ...]

    @model_validator(mode="after")
    def _unique(self) -> "StrategyContext":
        ids = [e.id for e in self.evidence] + [m.id for m in self.missing]
        if len(ids) != len(set(ids)):
            raise ValueError("evidence and missing identifiers must be unique")
        return self

    def get(self, evidence_id: str) -> Evidence:
        for item in self.evidence:
            if item.id == evidence_id:
                return item
        raise KeyError(evidence_id)

    def has(self, evidence_id: str) -> bool:
        return any(item.id == evidence_id for item in self.evidence)

    def about(self, subject: str) -> tuple[Evidence, ...]:
        return tuple(item for item in self.evidence if item.subject == subject)

    def missing_about(self, subject: str) -> tuple[MissingItem, ...]:
        return tuple(item for item in self.missing if item.subject == subject)

    def of_kind(self, kind: EvidenceKind) -> tuple[Evidence, ...]:
        return tuple(item for item in self.evidence if item.kind == kind)


def confirmed_price_mad(price: float | None, historical_price: float | None) -> float | None:
    """Same rule as test_gemini.prix_confirme_mad (the application's rule)."""
    if price is None or price != price or price <= 0:
        return None
    if historical_price is not None and abs(float(price) - float(historical_price)) < 1e-9:
        return None
    return float(price)


class _Builder:
    def __init__(self) -> None:
        self.evidence: list[Evidence] = []
        self.missing: list[MissingItem] = []

    def add(self, subject, field, statement, value, source, kind, content_use, caveat=None):
        prefix = "business" if subject == "business" else f"product.{subject}"
        self.evidence.append(Evidence(
            id=f"{prefix}.{field}", subject=subject, field=field, statement=statement,
            value=value, source=source, kind=kind, reliability=RELIABILITY[kind],
            content_use=content_use, caveat=caveat,
        ))

    def lack(self, subject, field, statement, impact, reason="not_provided"):
        prefix = "business" if subject == "business" else f"product.{subject}"
        self.missing.append(MissingItem(
            id=f"missing.{prefix}.{field}", subject=subject, field=field,
            statement=statement, impact=impact, reason=reason,
        ))


def _business(b: _Builder, profile: BusinessProfile) -> None:
    source = "business_profile"
    b.add("business", "name", f"Nom de la boutique : {profile.business_name}.",
          profile.business_name, f"{source}.business_name", "declared", "allowed")
    if profile.city is None:
        b.lack("business", "city", "Ville non renseignée.",
               "Aucune référence locale possible.")
    else:
        b.add("business", "city", f"Ville : {profile.city}.", profile.city,
              f"{source}.city", "declared", "allowed")
    if profile.business_type is None:
        b.lack("business", "business_type", "Type d'activité non renseigné.",
               "L'adéquation des canaux au type d'activité est neutre.")
    else:
        label = BUSINESS_TYPE_LABELS[profile.business_type]
        b.add("business", "business_type", f"Type d'activité : {label}.", profile.business_type,
              f"{source}.business_type", "declared", "context_only")
    if profile.sector is None:
        b.lack("business", "sector", "Secteur non renseigné.", "Contexte d'activité réduit.")
    else:
        b.add("business", "sector", f"Secteur : {profile.sector}.", profile.sector,
              f"{source}.sector", "declared", "context_only")
    if profile.description is None:
        b.lack("business", "description", "Description de la boutique non renseignée.",
               "Contexte d'activité réduit.")
    else:
        b.add("business", "description", f"Description de la boutique : {profile.description}",
              profile.description, f"{source}.description", "declared", "context_only",
              caveat="Texte libre : il ne prouve aucune caractéristique de produit.")
    if profile.target_customers is None:
        b.lack("business", "target_customers", "Clientèle visée non renseignée.",
               "Aucun segment de clientèle ne peut être priorisé.")
    elif profile.target_customers_basis == "assumption":
        b.add("business", "target_customers", f"Clientèle visée (hypothèse) : {profile.target_customers}",
              profile.target_customers, f"{source}.target_customers", "assumption",
              "context_only", caveat="À confirmer avec des données clients réelles.")
    else:
        b.add("business", "target_customers",
              f"Clientèle visée (déclarée comme issue de données clients) : {profile.target_customers}",
              profile.target_customers, f"{source}.target_customers", "declared", "context_only")

    total = sum(profile.objective_weights[o] for o in profile.objectives)
    for objective in sorted(profile.objectives, key=lambda o: -profile.objective_weights[o]):
        share = profile.objective_weights[objective] / total
        b.add("business", f"objective.{objective}",
              f"Objectif : {OBJECTIVE_LABELS[objective]} (importance {share:.0%}).",
              round(share, 4), f"{source}.objectives", "declared", "context_only")
    b.add("business", "budget_mad",
          f"Budget marketing déclaré : {profile.budget_mad:g} MAD (non réparti par ShopPilot).",
          float(profile.budget_mad), f"{source}.budget_mad", "declared", "not_allowed",
          caveat="Les campagnes actuelles restent organiques (0 MAD).")
    b.add("business", "weekly_minutes",
          f"Temps disponible : {profile.available_minutes} minutes par semaine.",
          int(profile.available_minutes), f"{source}.available_minutes", "declared", "context_only")
    for field, label, use_if_yes in (("has_physical_store", "Magasin physique", "allowed"),
                                     ("has_customer_contacts", "Liste de contacts clients",
                                      "context_only")):
        value = getattr(profile, field)
        if value is None:
            b.lack("business", field, f"{label} : non renseigné.",
                   "Les canaux qui en dépendent restent « à vérifier ».")
        else:
            b.add("business", field, f"{label} : {YES_NO_LABELS[value]}.", value,
                  f"{source}.{field}", "declared", use_if_yes if value else "context_only")
    if profile.available_channels is None:
        b.lack("business", "channels_used", "Canaux déjà utilisés non renseignés.",
               "L'usage actuel des canaux est inconnu.")
    else:
        names = tuple(CHANNEL_LABELS[c] for c in profile.available_channels)
        b.add("business", "channels_used",
              "Canaux déjà utilisés : " + (", ".join(names) if names else "aucun") + ".",
              tuple(profile.available_channels), f"{source}.available_channels", "declared",
              "context_only")


INVALID = "Valeur enregistrée invalide, ignorée : "


def _product(b: _Builder, p: ProductCandidate, historical_price: float | None,
             has_history: bool, status: Mapping[str, str] | None = None) -> None:
    pid = p.product_id
    status = status or {}
    name = _commercial_name(p.name, pid)
    if name is None:
        b.lack(pid, "name", "Nom commercial non renseigné.",
               "Le produit ne peut être désigné que comme « ce produit » ; aucune caractéristique citable.")
    else:
        b.add(pid, "name", f"Nom commercial : {name}.", name, "product_inventory.name",
              "declared", "allowed",
              caveat="Seule source admise pour citer une caractéristique du produit.")

    if p.stock_quantity is None:
        invalid = status.get("stock") == "invalid"
        b.lack(pid, "stock",
               (INVALID if invalid else "") + "Stock non renseigné (inconnu, différent de zéro).",
               "Aucune disponibilité ne peut être affirmée.",
               "invalid" if invalid else "not_provided")
    elif p.stock_quantity == 0:
        b.add(pid, "stock", "Stock déclaré : 0, rupture confirmée.", 0,
              "product_inventory.stock_quantity", "declared", "not_allowed",
              caveat="Produit non éligible à une promotion de vente.")
    else:
        b.add(pid, "stock", f"Stock déclaré : {p.stock_quantity} unité(s).", p.stock_quantity,
              "product_inventory.stock_quantity", "declared", "context_only",
              caveat="À reconfirmer le jour de la publication ; ne pas en tirer de rareté.")

    reference = historical_price if has_history else p.price
    price = confirmed_price_mad(p.price, reference)
    if price is None:
        invalid = status.get("price") == "invalid"
        b.lack(pid, "price", (INVALID if invalid else "") + "Prix en MAD non confirmé.",
               "Aucun prix ne peut apparaître dans un contenu.",
               "invalid" if invalid else "not_provided")
    else:
        b.add(pid, "price", f"Prix confirmé : {price:g} MAD.", price,
              "product_inventory.price", "declared", "allowed")

    if p.engagement_score is None:
        reason = status.get("engagement", "not_provided")
        statement = {
            "not_provided": "Statistiques Instagram du produit non renseignées.",
            "unavailable": "Statistiques Instagram renseignées avec 0 vue : taux "
                           "d'engagement non calculable.",
            "invalid": INVALID + "statistiques Instagram du produit.",
        }[reason]
        b.lack(pid, "engagement", statement,
               "L'objectif engagement ne peut pas être mesuré pour ce produit.", reason)
    else:
        b.add(pid, "engagement", f"Taux d'engagement Instagram : {p.engagement_score:.2f} %.",
              float(p.engagement_score), "product_inventory.instagram_*", "calculated",
              "not_allowed", caveat="Calculé à partir des statistiques saisies par le commerçant.")

    for field, value, label in (("units_previous_7d", p.units_sold_7d, "7 jours avant la semaine"),
                                ("units_previous_30d", p.units_sold_30d, "30 jours avant la semaine")):
        b.add(pid, field, f"Unités commandées dans la simulation Olist ({label}) : {value:g}.",
              float(value), "olist_simulation.predict_week", "simulated", "not_allowed")
    if p.predicted_units_7d is None:
        b.lack(pid, "projection", "Projection simulée indisponible.",
               "Le critère de ventes est exclu pour ce produit.", "unavailable")
    else:
        b.add(pid, "projection",
              f"Projection simulée sur les données Olist (7 jours suivants) : {p.predicted_units_7d:.2f}.",
              float(p.predicted_units_7d), "olist_simulation.predict_week", "simulated",
              "not_allowed")


def build_context(
    profile: BusinessProfile,
    candidates: Iterable[ProductCandidate],
    *,
    simulation_week: str,
    historical_prices: Mapping[str, float | None],
    data_status: Mapping[str, Mapping[str, str]] | None = None,
) -> StrategyContext:
    """Collect every available fact as evidence, and every gap as a missing item.

    `historical_prices` maps product ids to their historical Olist price (in
    reais). As in the application, a product absent from this mapping has no
    confirmable price. `data_status` (product id -> field -> reason) says why a
    stock, price or engagement value is missing; by default it is "not_provided".
    """
    products = list(candidates)
    ids = [p.product_id for p in products]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate product_id in candidates")
    for value in historical_prices.values():
        if value is not None and not isfinite(value):
            raise ValueError("historical prices must be finite or None")
    builder = _Builder()
    _business(builder, profile)
    for p in products:
        _product(builder, p, historical_prices.get(p.product_id),
                 p.product_id in historical_prices, (data_status or {}).get(p.product_id))
    return StrategyContext(simulation_week=simulation_week, product_ids=tuple(ids),
                           evidence=tuple(builder.evidence), missing=tuple(builder.missing))
