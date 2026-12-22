"""CampaignBrief: the Strategy Agent's structured output for the Creative Studio.

The brief only restates what ShopPilot already computed or generated. It never
fills a missing value: unknown data stays None and is listed in
`constraints.missing_information`. Version 1 has no generated strategy (angle,
message, positioning): those fields exist, stay empty and are marked
`not_generated`, because no component produces them yet.

The module depends on neither Streamlit nor Gemini. The campaign is read from
any object with the attributes of `test_gemini.Campagne` (plan, legende_reel,
texte_story).
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any, Literal, Protocol, Sequence

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .channels import ChannelSelectionResult
from .models import BusinessProfile, ProductCandidate, ProductScore, StrategyResult
from .profile import BUSINESS_TYPE_LABELS, CHANNEL_LABELS, OBJECTIVE_LABELS, missing_profile_information

SCHEMA_VERSION = "1.0"
EXECUTED_CHANNEL = "instagram"  # The only channel the campaign generator writes for.
CTA_KEYWORD = "INFO"

Status = Literal["complete", "follow_up_only", "strategy_only"]
StockState = Literal["unknown", "out_of_stock", "in_stock"]
ContentFormat = Literal["reel", "story"]
ScheduleFormat = Literal["reel", "story", "other"]
ChannelRole = Literal["executed", "recommended_not_generated", "not_suitable"]

# Categories refused by test_gemini.verifier_campagne. They are restated here so
# that the Creative Studio applies the same limits; a test checks each one
# against the validator.
PROHIBITED_CLAIMS: tuple[tuple[str, str], ...] = (
    ("physical_store_action", "Aucune action physique en magasin (vitrine, caisse, essayage, dégustation)."),
    ("store_mention_without_store", "Aucune mention du magasin si sa présence n'est pas confirmée."),
    ("email_or_list_messaging", "Aucun e-mail, SMS, newsletter ou envoi à une liste."),
    ("unsolicited_messages", "Aucun message privé envoyé à des abonnés qui n'ont pas écrit."),
    ("other_platforms", "Aucune action sur une autre plateforme qu'Instagram."),
    ("paid_promotion", "Aucune publicité payante, sponsorisation ou collaboration rémunérée."),
    ("sales_figures_and_forecasts", "Aucun chiffre de ventes, prévision ou score interne."),
    ("availability_without_stock", "Aucune disponibilité affirmée sans stock positif confirmé."),
    ("scarcity_and_urgency", "Aucune rareté ou urgence (dernières pièces, stock limité)."),
    ("delivery_terms", "Aucune condition de livraison (zones, délais, gratuité)."),
    ("payment_terms", "Aucun mode de paiement (paiement à la livraison, en plusieurs fois)."),
    ("returns_and_refunds", "Aucun échange, retour ou remboursement."),
    ("invented_social_proof", "Aucun avis, témoignage, note ou photo de cliente inventé."),
    ("discounts", "Aucune remise, réduction, code promo ou prix barré."),
    ("unconfirmed_price", "Aucun prix autre que le prix confirmé en MAD."),
    ("unconfirmed_product_features",
     "Aucune matière, taille, couleur, nouveauté ou solidité absente du nom du produit."),
    ("technical_references", "Aucune référence technique (identifiant Olist)."),
)

SIMULATION_NOTICE = (
    "Les indicateurs de demande viennent d'une simulation historique Olist (ventes "
    "brésiliennes de 2018) : ce ne sont ni des ventes de la boutique ni une prévision "
    "pour elle. Ils ne doivent jamais être cités dans un contenu."
)


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


# ---------- Sections ----------

class Objective(_Model):
    id: Literal["increase_sales", "clear_stock", "increase_engagement"]
    label: str
    weight: float = Field(ge=0, le=1)  # Normalised share of the merchant's weights


class TargetAudience(_Model):
    text: str = Field(min_length=1)
    basis: Literal["assumption", "customer_data"]


class Business(_Model):
    name: str = Field(min_length=1)
    business_type: str | None = None  # French label
    sector: str | None = None
    city: str | None = None
    description: str | None = None
    target_audience: TargetAudience | None = None
    objectives: tuple[Objective, ...] = Field(min_length=1)
    marketing_budget_mad: float = Field(ge=0)  # Declared by the merchant, not yet allocated
    weekly_minutes: int = Field(ge=0)
    has_physical_store: bool | None = None
    has_customer_contacts: bool | None = None
    channels_used: tuple[str, ...] | None = None  # None = not provided, () = none


class Price(_Model):
    amount: float = Field(ge=0)
    currency: Literal["MAD"]


class Indicator(_Model):
    value: float | None
    unit: str
    source: Literal["strategy_agent", "olist_simulation", "merchant_input"]
    note: str | None = None


class Product(_Model):
    product_id: str = Field(min_length=1)  # Technical identifier; never shown in content
    commercial_name: str | None = None
    eligible_for_promotion: bool
    stock_state: StockState
    stock_quantity: int | None = Field(default=None, ge=0)
    price: Price | None = None  # Only a price confirmed in MAD
    selection_reasons: tuple[str, ...]
    warnings: tuple[str, ...]
    indicators: dict[str, Indicator]

    @model_validator(mode="after")
    def _stock(self) -> "Product":
        expected = (
            "unknown" if self.stock_quantity is None
            else "out_of_stock" if self.stock_quantity == 0 else "in_stock"
        )
        if self.stock_state != expected:
            raise ValueError(f"stock_state must be {expected!r} for this stock_quantity")
        if self.stock_state == "out_of_stock" and self.eligible_for_promotion:
            raise ValueError("an out-of-stock product cannot be eligible for promotion")
        return self


class Strategy(_Model):
    primary_objective: Literal["increase_sales", "clear_stock", "increase_engagement"]
    positioning: str | None = None
    campaign_angle: str | None = None
    main_message: str | None = None
    value_proposition: str | None = None
    tone: str | None = None
    rationale: str | None = None
    status: Literal["not_generated", "generated"]

    @model_validator(mode="after")
    def _status(self) -> "Strategy":
        filled = [n for n in _STRATEGY_TEXT if getattr(self, n) is not None]
        if self.status == "not_generated" and filled:
            raise ValueError(f"not_generated strategy cannot contain {filled}")
        if self.status == "generated" and not filled:
            raise ValueError("a generated strategy needs at least one field")
        return self


_STRATEGY_TEXT = (
    "positioning", "campaign_angle", "main_message", "value_proposition", "tone", "rationale"
)


class ChannelPlan(_Model):
    channel_id: str
    name: str
    level: str
    level_label: str
    suitability_score: int = Field(ge=0, le=100)
    feasibility: Literal["feasible", "to_verify", "not_feasible"]
    feasibility_detail: str
    reasons: tuple[str, ...]
    limitations: tuple[str, ...]
    weekly_minutes_estimate: tuple[int, int]  # (minimum, typical), ShopPilot assumption
    first_action: str
    role: ChannelRole


class CallToAction(_Model):
    kind: Literal["dm_keyword"]
    keyword: str = Field(min_length=1)


class ContentItem(_Model):
    content_id: str
    platform: Literal["instagram"]
    format: ContentFormat
    day: int = Field(ge=1, le=7)
    caption: str = Field(min_length=1)
    call_to_action: CallToAction | None = None
    # Not produced in v1.
    hook: str | None = None
    visual_direction: str | None = None
    target_audience: str | None = None
    objective: str | None = None


class ScheduleItem(_Model):
    day: int = Field(ge=1, le=7)
    channel: Literal["instagram"]
    format: ScheduleFormat
    action: str = Field(min_length=1)
    objective: str | None = None  # Not produced in v1
    estimated_minutes: int = Field(ge=0)
    cost_mad: float = Field(ge=0)


class Schedule(_Model):
    items: tuple[ScheduleItem, ...] = Field(min_length=7, max_length=7)
    total_minutes: int = Field(ge=0)
    max_minutes: int = Field(ge=0)
    total_cost_mad: float = Field(ge=0)

    @model_validator(mode="after")
    def _totals(self) -> "Schedule":
        if [i.day for i in self.items] != list(range(1, 8)):
            raise ValueError("schedule must contain days 1 to 7 in order")
        if sum(i.estimated_minutes for i in self.items) != self.total_minutes:
            raise ValueError("total_minutes must equal the sum of the days")
        if self.total_minutes > self.max_minutes:
            raise ValueError("schedule exceeds the merchant's weekly time")
        if abs(sum(i.cost_mad for i in self.items) - self.total_cost_mad) > 1e-9:
            raise ValueError("total_cost_mad must equal the sum of the days")
        return self


class ProhibitedClaim(_Model):
    id: str
    description: str


class Constraints(_Model):
    campaign_budget_mad: float = Field(ge=0)
    allowed_feature_source: Literal["product_name_only"]
    prohibited_claims: tuple[ProhibitedClaim, ...]
    stock_limitation: str | None = None
    missing_information: tuple[str, ...]
    assumptions: tuple[str, ...]


class DataContext(_Model):
    demand_source: Literal["olist_simulation"]
    simulation_week: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    notice: str


class Validation(_Model):
    checked_by: Literal["verifier_campagne"]
    checks_passed: bool


class CampaignBrief(_Model):
    schema_version: Literal["1.0"]
    brief_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    generated_at: str  # ISO 8601 with time zone
    language: Literal["fr", "ary"]
    status: Status
    data_context: DataContext
    business: Business
    product: Product
    strategy: Strategy
    channels: tuple[ChannelPlan, ...]
    content: tuple[ContentItem, ...]
    schedule: Schedule | None
    constraints: Constraints
    validation: Validation | None

    @model_validator(mode="after")
    def _consistency(self) -> "CampaignBrief":
        datetime.fromisoformat(self.generated_at)
        if self.status == "complete":
            if not self.content or self.schedule is None or self.validation is None:
                raise ValueError("a complete brief needs content, a schedule and validation")
            if not self.product.eligible_for_promotion:
                raise ValueError("a complete brief needs a product eligible for promotion")
        elif self.status == "follow_up_only":
            if self.content or self.schedule is None:
                raise ValueError("a follow-up brief has a schedule and no publication content")
            if self.product.eligible_for_promotion:
                raise ValueError("follow_up_only is reserved for products not eligible for promotion")
        elif self.content or self.schedule is not None or self.validation is not None:
            raise ValueError("a strategy_only brief has no campaign")
        if self.schedule is not None:
            if self.schedule.total_cost_mad > self.constraints.campaign_budget_mad:
                raise ValueError("schedule cost exceeds the campaign budget")
            for item in self.content:
                day = self.schedule.items[item.day - 1]
                if day.format != item.format:
                    raise ValueError(f"content {item.content_id} does not match day {item.day}")
        roles = [c.role for c in self.channels]
        if roles.count("executed") > 1:
            raise ValueError("only one channel is executed by the campaign")
        if any(c.channel_id != EXECUTED_CHANNEL for c in self.channels if c.role == "executed"):
            raise ValueError("only Instagram content is generated")
        if self.brief_id != compute_brief_id(self):
            raise ValueError("brief_id does not match the brief's content")
        return self

    def to_json(self, **options: Any) -> str:
        return self.model_dump_json(**options)

    @classmethod
    def from_json(cls, data: str | bytes) -> "CampaignBrief":
        return cls.model_validate_json(data)

    @classmethod
    def from_dict(cls, data: dict) -> "CampaignBrief":
        """Validate a dict decoded from JSON (lists for tuples), with JSON rules."""
        return cls.model_validate_json(json.dumps(data, ensure_ascii=False, allow_nan=False))


def compute_brief_id(brief: CampaignBrief | dict) -> str:
    """SHA256 of the brief's content, without its identifier and creation time."""
    data = brief.model_dump(mode="json") if isinstance(brief, BaseModel) else dict(brief)
    for key in ("brief_id", "generated_at"):
        data.pop(key, None)
    canonical = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ---------- Builder ----------

class CampaignLike(Protocol):
    plan: Sequence[Any]  # items with jour, format, action, minutes, cout_mad
    legende_reel: str
    texte_story: str


def _commercial_name(name: str, product_id: str) -> str | None:
    """Same rule as test_gemini.nom_commercial (checked by a test): a name that
    contains the technical reference is not a commercial name."""
    name = (name or "").strip()
    if not name or name == f"Produit {product_id}" or str(product_id) in name:
        return None
    return name


def _objectives(profile: BusinessProfile) -> tuple[Objective, ...]:
    total = sum(profile.objective_weights[o] for o in profile.objectives)
    ordered = sorted(profile.objectives, key=lambda o: -profile.objective_weights[o])
    return tuple(
        Objective(id=o, label=OBJECTIVE_LABELS[o], weight=round(profile.objective_weights[o] / total, 4))
        for o in ordered
    )


def _business(profile: BusinessProfile) -> Business:
    return Business(
        name=profile.business_name,
        business_type=(None if profile.business_type is None
                       else BUSINESS_TYPE_LABELS[profile.business_type]),
        sector=profile.sector,
        city=profile.city,
        description=profile.description,
        target_audience=(None if profile.target_customers is None else TargetAudience(
            text=profile.target_customers, basis=profile.target_customers_basis)),
        objectives=_objectives(profile),
        marketing_budget_mad=float(profile.budget_mad),
        weekly_minutes=int(profile.available_minutes),
        has_physical_store=profile.has_physical_store,
        has_customer_contacts=profile.has_customer_contacts,
        channels_used=(None if profile.available_channels is None
                       else tuple(CHANNEL_LABELS[c] for c in profile.available_channels)),
    )


def _product(score: ProductScore, candidate: ProductCandidate, price_mad: float | None) -> Product:
    stock = candidate.stock_quantity
    indicators = {
        "strategic_score": Indicator(value=score.total_score, unit="score_0_100",
                                     source="strategy_agent",
                                     note="Indice relatif aux produits comparés, pas une probabilité."),
        "known_criteria_score": Indicator(value=score.known_criteria_score, unit="score_0_100",
                                          source="strategy_agent"),
        "data_coverage": Indicator(value=score.data_coverage, unit="share_0_1",
                                   source="strategy_agent"),
        "demand_score": Indicator(value=score.demand_score, unit="score_0_100",
                                  source="olist_simulation"),
        "trend_score": Indicator(value=score.trend_score, unit="score_0_100",
                                 source="olist_simulation"),
        "engagement_rate": Indicator(value=candidate.engagement_score, unit="percent",
                                     source="merchant_input",
                                     note="Calculé à partir des statistiques Instagram saisies."),
        "units_previous_7d": Indicator(value=candidate.units_sold_7d, unit="units",
                                       source="olist_simulation"),
        "projected_units_next_7d": Indicator(value=candidate.predicted_units_7d, unit="units",
                                             source="olist_simulation"),
    }
    return Product(
        product_id=candidate.product_id,
        commercial_name=_commercial_name(candidate.name, candidate.product_id),
        eligible_for_promotion=score.eligible_for_promotion,
        stock_state=("unknown" if stock is None else "out_of_stock" if stock == 0 else "in_stock"),
        stock_quantity=stock,
        price=None if price_mad is None else Price(amount=float(price_mad), currency="MAD"),
        selection_reasons=tuple(score.reasons),
        warnings=tuple(score.warnings),
        indicators=indicators,
    )


def _channels(selection: ChannelSelectionResult) -> tuple[ChannelPlan, ...]:
    plans = []
    for rec in selection.recommendations:
        if rec.channel_id == EXECUTED_CHANNEL:
            role = "executed"
        elif rec.level == "non_adapte":
            role = "not_suitable"
        else:
            role = "recommended_not_generated"
        plans.append(ChannelPlan(
            channel_id=rec.channel_id, name=rec.name, level=rec.level,
            level_label=rec.level_label, suitability_score=int(rec.suitability_score),
            feasibility=rec.feasibility, feasibility_detail=rec.feasibility_detail,
            reasons=tuple(rec.reasons), limitations=tuple(rec.limitations),
            weekly_minutes_estimate=tuple(int(m) for m in rec.weekly_minutes_estimate),
            first_action=rec.first_action, role=role,
        ))
    return tuple(plans)


def _schedule(campaign: CampaignLike, max_minutes: int) -> Schedule:
    items = tuple(
        ScheduleItem(
            day=int(day.jour), channel=EXECUTED_CHANNEL,
            format="other" if day.format == "autre" else day.format,
            action=day.action, estimated_minutes=int(day.minutes), cost_mad=float(day.cout_mad),
        )
        for day in sorted(campaign.plan, key=lambda d: d.jour)
    )
    return Schedule(
        items=items, total_minutes=sum(i.estimated_minutes for i in items),
        max_minutes=int(max_minutes), total_cost_mad=float(sum(i.cost_mad for i in items)),
    )


def _content(campaign: CampaignLike, schedule: Schedule) -> tuple[ContentItem, ...]:
    items = []
    for fmt, caption in (("reel", campaign.legende_reel), ("story", campaign.texte_story)):
        day = next(i.day for i in schedule.items if i.format == fmt)
        items.append(ContentItem(
            content_id=f"{fmt}-day{day}", platform=EXECUTED_CHANNEL, format=fmt, day=day,
            caption=caption.strip(),
            call_to_action=(CallToAction(kind="dm_keyword", keyword=CTA_KEYWORD)
                            if CTA_KEYWORD in caption else None),
        ))
    return tuple(items)


def _missing(profile, strategy, candidate, price_mad) -> tuple[str, ...]:
    missing = [f"Profil : {label}" for label in missing_profile_information(profile)]
    missing += [f"Analyse : {gap}" for gap in strategy.data_gaps]
    if candidate.stock_quantity is None:
        missing.append("Stock du produit non renseigné : vérifier la disponibilité avant publication.")
    if price_mad is None:
        missing.append("Prix en MAD non confirmé : aucun prix ne doit apparaître dans les contenus.")
    if candidate.engagement_score is None:
        missing.append("Statistiques Instagram du produit non renseignées.")
    if _commercial_name(candidate.name, candidate.product_id) is None:
        missing.append("Nom commercial non renseigné : désigner le produit comme « ce produit ».")
    return tuple(dict.fromkeys(missing))


def _assumptions(profile) -> tuple[str, ...]:
    assumptions = [SIMULATION_NOTICE,
                   "Niveaux de compatibilité et temps des canaux : hypothèses initiales de ShopPilot."]
    if profile.target_customers is not None and profile.target_customers_basis == "assumption":
        assumptions.append("Clientèle visée : hypothèse du commerçant, non vérifiée.")
    return tuple(assumptions)


def _stock_limitation(candidate) -> str | None:
    stock = candidate.stock_quantity
    if stock is None:
        return "Stock inconnu : aucune disponibilité ne doit être affirmée."
    if stock == 0:
        return "Produit en rupture : aucune promotion, seulement le suivi des demandes existantes."
    return f"Stock déclaré : {stock} unité(s), à reconfirmer le jour de la publication."


def build_campaign_brief(
    *,
    profile: BusinessProfile,
    strategy: StrategyResult,
    product_score: ProductScore,
    candidate: ProductCandidate,
    channels: ChannelSelectionResult,
    simulation_week: str,
    language: Literal["fr", "ary"],
    price_mad: float | None = None,
    campaign: CampaignLike | None = None,
    campaign_budget_mad: float = 0.0,
    generated_at: datetime | None = None,
) -> CampaignBrief:
    """Assemble the brief from existing Strategy Agent outputs, without new decisions.

    `product_score` and `candidate` are the product the application presents
    (the recommended product, or the followed product when everything is out of
    stock). `price_mad` must already be confirmed (test_gemini.prix_confirme_mad).
    `campaign` is a campaign returned by generer_campagne, i.e. already validated.
    """
    if product_score.product_id != candidate.product_id:
        raise ValueError("product_score and candidate describe different products")
    if product_score.product_id not in {p.product_id for p in strategy.ranked_products}:
        raise ValueError("the product is not part of the strategy result")
    date.fromisoformat(simulation_week)
    created = generated_at or datetime.now(timezone.utc)
    if created.tzinfo is None:
        raise ValueError("generated_at must include a time zone")

    product = _product(product_score, candidate, price_mad)
    schedule = content = validation = None
    if campaign is not None:
        schedule = _schedule(campaign, profile.available_minutes)
        # Out-of-stock campaigns only follow existing requests: their drafts are
        # not displayed by the application and are not publication content.
        content = _content(campaign, schedule) if product.eligible_for_promotion else ()
        validation = Validation(checked_by="verifier_campagne", checks_passed=True)
    status = (
        "strategy_only" if campaign is None
        else "complete" if product.eligible_for_promotion else "follow_up_only"
    )
    data = dict(
        schema_version=SCHEMA_VERSION,
        generated_at=created.isoformat(),
        language=language,
        status=status,
        data_context=DataContext(demand_source="olist_simulation",
                                 simulation_week=simulation_week, notice=SIMULATION_NOTICE),
        business=_business(profile),
        product=product,
        strategy=Strategy(primary_objective=_objectives(profile)[0].id, status="not_generated"),
        channels=_channels(channels),
        content=content or (),
        schedule=schedule,
        constraints=Constraints(
            campaign_budget_mad=float(campaign_budget_mad),
            allowed_feature_source="product_name_only",
            prohibited_claims=tuple(ProhibitedClaim(id=i, description=d)
                                    for i, d in PROHIBITED_CLAIMS),
            stock_limitation=_stock_limitation(candidate),
            missing_information=_missing(profile, strategy, candidate, price_mad),
            assumptions=_assumptions(profile),
        ),
        validation=validation,
    )
    dumped = {k: (v.model_dump(mode="json") if isinstance(v, BaseModel)
                  else [x.model_dump(mode="json") for x in v] if isinstance(v, tuple) else v)
              for k, v in data.items()}
    return CampaignBrief.model_validate({**data, "brief_id": compute_brief_id(dumped)})
