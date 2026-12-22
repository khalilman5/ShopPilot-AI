"""Deterministic, explainable marketing channel selection.

Reads only the BusinessProfile; independent of products, Streamlit and Gemini.

Two separate questions are answered for each channel:

* Suitability (score 0-100): how well the channel matches the merchant's
  objectives, business type and weekly time. It is a decision-support
  indicator, not a probability of success.
* Feasibility: whether a required condition is met (a customer contact list
  for e-mail, a physical store for in-store promotion).

Scoring (weights configurable in ChannelScoringConfig):

* Objectives (50%): support of each selected objective, strong = 100,
  partial = 50, weak = 0, averaged with the merchant's objective weights.
* Business type (25%): suited = 100, neutral = 50, less suited = 0.
  Excluded, and the other weights re-normalized, when the type is not provided.
* Weekly time (25%): available time >= typical need = 100,
  >= minimum need = 50, below minimum = 0.
* Channels already used: shown, but never change the score.

Displayed scores are rounded half up (62.5 -> 63), and levels are decided on
that displayed whole number, so a score and its level never contradict.

Explanations are split by the points a criterion receives: 100 = favourable,
50 = neutral, 0 = limiting. "Neutral" for a business type means that no
assumption was made for that type.

Levels:

* Non adapté actuellement: a required condition is explicitly missing.
* À vérifier: a required condition is not provided.
* Prioritaire: displayed score >= 70, within the number of priority channels allowed by
  the weekly time (1 below 60 min, 2 below 180 min, otherwise 3).
* Recommandé: displayed score >= 50, or a Prioritaire candidate beyond that number.
* Secondaire: displayed score < 50, or available time below the channel's minimum.

The compatibility levels and time estimates of the catalogue are initial
assumptions made by ShopPilot, not measured performance data. Only free
(organic) use of each channel is assessed: paid options come with budget
allocation.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from math import floor, isfinite
from types import MappingProxyType
from typing import Literal, Mapping

from .models import BUSINESS_TYPES, CHANNELS, OBJECTIVES, BusinessProfile
from .profile import BUSINESS_TYPE_LABELS, OBJECTIVE_LABELS

Support = Literal["strong", "partial", "weak"]
Feasibility = Literal["feasible", "to_verify", "not_feasible"]
Level = Literal["prioritaire", "recommande", "a_verifier", "secondaire", "non_adapte"]
Usage = Literal["used", "not_used", "unknown"]

LEVEL_LABELS = {
    "prioritaire": "Prioritaire",
    "recommande": "Recommandé",
    "a_verifier": "À vérifier",
    "secondaire": "Secondaire",
    "non_adapte": "Non adapté actuellement",
}
LEVEL_ORDER = tuple(LEVEL_LABELS)

FEASIBILITY_LABELS = {
    "feasible": "Réalisable",
    "to_verify": "Condition à vérifier",
    "not_feasible": "Condition non remplie",
}

USAGE_LABELS = {
    "used": "Déjà utilisé",
    "not_used": "Pas encore utilisé",
    "unknown": "Utilisation non renseignée",
}

ASSUMPTIONS_NOTE = (
    "Les niveaux de compatibilité et les temps estimés sont des hypothèses "
    "initiales de ShopPilot, pas des mesures de performance."
)
ORGANIC_NOTE = (
    "Seule l'utilisation gratuite (organique) des canaux est évaluée. "
    "Les options payantes seront étudiées avec la répartition du budget."
)
SCORE_NOTE = (
    "Le score indique l'adéquation du canal à votre profil. "
    "Ce n'est pas une probabilité de résultat."
)


def round_half_up(value: float) -> int:
    """Round a non-negative score to a whole number, halves going up."""
    # The first rounding removes float noise such as 69.49999999999999.
    return int(floor(round(value, 6) + 0.5))


@dataclass(frozen=True)
class MarketingChannel:
    channel_id: str
    name: str
    objective_support: Mapping[str, Support]
    suited_types: tuple[str, ...]
    less_suited_types: tuple[str, ...]
    activities: tuple[str, ...]
    resources: tuple[str, ...]
    minimum_minutes: int  # Per week, assumption
    typical_minutes: int  # Per week, assumption
    advantages: tuple[str, ...]
    limitations: tuple[str, ...]
    first_action: str
    reaches_new_audience: bool
    requires_physical_store: bool = False
    requires_contact_list: bool = False

    def __post_init__(self) -> None:
        if self.channel_id not in CHANNELS:
            raise ValueError(f"Unknown channel: {self.channel_id}")
        if set(self.objective_support) != set(OBJECTIVES):
            raise ValueError("objective_support must cover every objective")
        if any(level not in ("strong", "partial", "weak")
               for level in self.objective_support.values()):
            raise ValueError("Invalid support level")
        types = self.suited_types + self.less_suited_types
        if any(t not in BUSINESS_TYPES for t in types) or len(set(types)) != len(types):
            raise ValueError("Invalid or overlapping business types")
        if not 0 < self.minimum_minutes <= self.typical_minutes:
            raise ValueError("Time needs must satisfy 0 < minimum <= typical")
        object.__setattr__(self, "objective_support", MappingProxyType(dict(self.objective_support)))

    def type_fit(self, business_type: str) -> Literal["suited", "neutral", "less_suited"]:
        if business_type in self.suited_types:
            return "suited"
        if business_type in self.less_suited_types:
            return "less_suited"
        return "neutral"


def _channel(**values) -> MarketingChannel:
    return MarketingChannel(**values)


# Initial qualitative assumptions. Adjust them here; tests check consistency.
CHANNEL_CATALOGUE: tuple[MarketingChannel, ...] = (
    _channel(
        channel_id="instagram",
        name="Instagram",
        objective_support={
            "increase_sales": "strong", "clear_stock": "partial",
            "increase_engagement": "strong",
        },
        suited_types=("fashion", "beauty", "home_decor", "food"),
        less_suited_types=(),
        activities=("Reels", "Stories", "Publications produit", "Réponses aux messages"),
        resources=("Smartphone avec appareil photo", "Compte professionnel Instagram"),
        minimum_minutes=60,
        typical_minutes=120,
        advantages=(
            "Met en valeur l'aspect visuel des produits.",
            "Permet de répondre directement aux demandes en message privé.",
        ),
        limitations=(
            "Demande des publications régulières pour rester visible.",
        ),
        first_action="Publier une Story présentant un produit disponible et inviter à écrire en message privé.",
        reaches_new_audience=True,
    ),
    _channel(
        channel_id="tiktok",
        name="TikTok",
        objective_support={
            "increase_sales": "partial", "clear_stock": "weak",
            "increase_engagement": "partial",
        },
        suited_types=("fashion", "beauty"),
        less_suited_types=(),
        activities=("Courtes vidéos", "Démonstrations de produits", "Coulisses de la boutique"),
        resources=("Smartphone avec caméra", "Compte TikTok", "Montage vidéo simple"),
        minimum_minutes=90,
        typical_minutes=180,
        advantages=("Peut faire découvrir la boutique à des personnes qui ne la connaissent pas.",),
        limitations=(
            "La production de vidéos demande du temps.",
            "La visibilité d'une vidéo est difficile à prévoir.",
        ),
        first_action="Tourner une vidéo de 15 à 30 secondes montrant un produit en situation d'utilisation.",
        reaches_new_audience=True,
    ),
    _channel(
        channel_id="facebook",
        name="Facebook",
        objective_support={
            "increase_sales": "partial", "clear_stock": "partial",
            "increase_engagement": "partial",
        },
        suited_types=("general_retail", "electronics", "home_decor"),
        less_suited_types=(),
        activities=("Publications de la page", "Groupes locaux", "Annonces de produits"),
        resources=("Page Facebook de la boutique",),
        minimum_minutes=45,
        typical_minutes=90,
        advantages=("Permet de partager des annonces détaillées (prix, caractéristiques).",),
        limitations=("La portée gratuite d'une page peut être limitée.",),
        first_action="Publier sur la page de la boutique une annonce claire d'un produit disponible.",
        reaches_new_audience=True,
    ),
    _channel(
        channel_id="whatsapp",
        name="WhatsApp Business",
        objective_support={
            "increase_sales": "strong", "clear_stock": "strong",
            "increase_engagement": "weak",
        },
        suited_types=("food", "general_retail"),
        less_suited_types=(),
        activities=("Catalogue WhatsApp", "Statuts", "Réponses aux demandes", "Messages aux clients"),
        resources=("Application WhatsApp Business", "Numéro de téléphone de la boutique"),
        minimum_minutes=30,
        typical_minutes=60,
        advantages=(
            "Conversation directe avec les personnes intéressées.",
            "Fonctionne aussi pour répondre aux demandes venues d'autres canaux.",
        ),
        limitations=(
            "Touche surtout des personnes qui connaissent déjà la boutique.",
            "Les messages ne doivent être envoyés qu'aux clients qui l'ont accepté.",
        ),
        first_action="Créer le catalogue WhatsApp Business avec les produits disponibles.",
        reaches_new_audience=False,
    ),
    _channel(
        channel_id="email",
        name="E-mail",
        objective_support={
            "increase_sales": "partial", "clear_stock": "strong",
            "increase_engagement": "weak",
        },
        suited_types=(),
        less_suited_types=("food",),
        activities=("Lettre d'information", "Annonce de nouveautés", "Offre aux clients existants"),
        resources=("Liste d'adresses e-mail de clients ayant accepté d'être contactés", "Outil d'envoi d'e-mails"),
        minimum_minutes=45,
        typical_minutes=90,
        advantages=("Message détaillé envoyé directement aux clients existants.",),
        limitations=(
            "Ne touche que les clients déjà inscrits.",
            "Nécessite le consentement des clients.",
        ),
        first_action="Préparer un e-mail court présentant un produit disponible à vos clients inscrits.",
        reaches_new_audience=False,
        requires_contact_list=True,
    ),
    _channel(
        channel_id="in_store",
        name="Promotion en boutique",
        objective_support={
            "increase_sales": "strong", "clear_stock": "strong",
            "increase_engagement": "weak",
        },
        suited_types=("food", "general_retail"),
        less_suited_types=(),
        activities=("Vitrine", "Mise en avant en rayon", "Affichage en caisse", "Conseil en magasin"),
        resources=("Magasin physique", "Affiches ou étiquettes"),
        minimum_minutes=15,
        typical_minutes=45,
        advantages=("Touche directement les personnes présentes dans la boutique.",),
        limitations=("Limité aux personnes qui viennent en magasin.",),
        first_action="Placer un produit disponible en vitrine ou près de la caisse avec une étiquette claire.",
        reaches_new_audience=False,
        requires_physical_store=True,
    ),
)


@dataclass(frozen=True)
class ChannelScoringConfig:
    weights: Mapping[str, float] = field(default_factory=lambda: {
        "objectives": 0.50, "business_type": 0.25, "time": 0.25,
    })
    support_points: Mapping[str, float] = field(default_factory=lambda: {
        "strong": 100.0, "partial": 50.0, "weak": 0.0,
    })
    fit_points: Mapping[str, float] = field(default_factory=lambda: {
        "suited": 100.0, "neutral": 50.0, "less_suited": 0.0,
    })
    priority_threshold: float = 70.0
    recommended_threshold: float = 50.0
    # (weekly minutes below which, number of priority channels allowed)
    priority_limits: tuple[tuple[int, int], ...] = ((60, 1), (180, 2))
    max_priority_channels: int = 3

    def __post_init__(self) -> None:
        if set(self.weights) != {"objectives", "business_type", "time"}:
            raise ValueError("weights must define objectives, business_type and time")
        values = list(self.weights.values()) + list(self.support_points.values()) + list(self.fit_points.values())
        if any(not isfinite(v) or v < 0 for v in values):
            raise ValueError("weights and points must be finite and >= 0")
        if self.weights["objectives"] <= 0:
            raise ValueError("The objectives weight must be positive")
        if not 0 < self.recommended_threshold < self.priority_threshold <= 100:
            raise ValueError("Thresholds must satisfy 0 < recommended < priority <= 100")
        if self.max_priority_channels < 1:
            raise ValueError("max_priority_channels must be >= 1")
        for name in ("weights", "support_points", "fit_points"):
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))

    def priority_limit(self, weekly_minutes: int) -> int:
        for below, limit in self.priority_limits:
            if weekly_minutes < below:
                return limit
        return self.max_priority_channels


DEFAULT_CONFIG = ChannelScoringConfig()


@dataclass(frozen=True)
class ChannelRecommendation:
    channel_id: str
    name: str
    suitability_score: int  # 0-100, rounded half up; decision-support indicator
    criterion_scores: Mapping[str, float | None]  # None = not provided
    weights_used: Mapping[str, float]
    data_coverage: float  # Share of the configured weight with known data
    feasibility: Feasibility
    feasibility_detail: str
    level: Level
    usage: Usage
    reasons: tuple[str, ...]  # Favourable points only
    neutral_points: tuple[str, ...]
    limitations: tuple[str, ...]
    missing_information: tuple[str, ...]
    supported_objectives: tuple[str, ...]
    resources: tuple[str, ...]
    weekly_minutes_estimate: tuple[int, int]  # (minimum, typical), assumption
    first_action: str

    @property
    def level_label(self) -> str:
        return LEVEL_LABELS[self.level]

    @property
    def usage_label(self) -> str:
        return USAGE_LABELS[self.usage]

    @property
    def feasibility_label(self) -> str:
        return FEASIBILITY_LABELS[self.feasibility]

    @property
    def score_label(self) -> str:
        """The score only applies once an unconfirmed condition is met."""
        if self.feasibility == "feasible":
            return "Adéquation"
        return "Adéquation si la condition est remplie"


@dataclass(frozen=True)
class ChannelSelectionResult:
    recommendations: tuple[ChannelRecommendation, ...]
    priority_limit: int
    notes: tuple[str, ...]

    def by_level(self, level: Level) -> tuple[ChannelRecommendation, ...]:
        return tuple(r for r in self.recommendations if r.level == level)


def _usage(profile: BusinessProfile, channel_id: str) -> Usage:
    if profile.available_channels is None:
        return "unknown"
    return "used" if channel_id in profile.available_channels else "not_used"


# (profile field, text when confirmed, when missing, when unknown,
#  first action when missing, first action when unknown)
_PREREQUISITES = {
    "requires_contact_list": (
        "has_customer_contacts",
        "Liste de contacts clients confirmée.",
        "Aucune liste de contacts clients : ce canal n'est pas utilisable pour le moment.",
        "Liste de contacts clients non renseignée : à vérifier avant de choisir ce canal.",
        "Commencer à collecter, avec leur accord, les adresses e-mail de vos clients "
        "(en boutique ou en message privé) avant d'utiliser ce canal.",
        "Vérifier si vous disposez d'une liste de clients ayant accepté de recevoir "
        "vos e-mails, puis l'indiquer dans le profil.",
    ),
    "requires_physical_store": (
        "has_physical_store",
        "Magasin physique confirmé.",
        "Pas de magasin physique : ce canal n'est pas utilisable.",
        "Magasin physique non renseigné : à vérifier avant de choisir ce canal.",
        "Aucune action en boutique sans magasin physique : privilégiez les canaux "
        "en ligne recommandés.",
        "Indiquer dans le profil si la boutique dispose d'un magasin physique.",
    ),
}


def _feasibility(channel: MarketingChannel, profile: BusinessProfile):
    """Return (feasibility, detail, limitation, missing information, first action)."""
    required = [
        _PREREQUISITES[flag] for flag in _PREREQUISITES if getattr(channel, flag)
    ]
    answers = [(getattr(profile, spec[0]), spec) for spec in required]

    for answer, (_, _, missing, _, missing_action, _) in answers:
        if answer is False:
            return "not_feasible", missing, missing, None, missing_action
    for answer, (_, _, _, unknown, _, unknown_action) in answers:
        if answer is None:
            return "to_verify", unknown, None, unknown, unknown_action
    if required:
        detail = " ".join(spec[1] for spec in required)
    else:
        detail = "Aucune condition particulière."
    return "feasible", detail, None, None, channel.first_action


def _assess(channel: MarketingChannel, profile: BusinessProfile, config: ChannelScoringConfig):
    reasons: list[str] = []  # Criteria scoring 100
    neutral: list[str] = []  # Criteria scoring 50
    limitations: list[str] = []  # Criteria scoring 0, unmet conditions
    missing: list[str] = []

    # Objectives, weighted like the merchant's objectives.
    weights = {o: profile.objective_weights[o] for o in profile.objectives}
    total = sum(weights.values())
    objective_score = sum(
        weights[o] * config.support_points[channel.objective_support[o]] for o in weights
    ) / total
    supported = tuple(o for o in profile.objectives if channel.objective_support[o] != "weak")
    for objective in profile.objectives:
        label = OBJECTIVE_LABELS[objective]
        support = channel.objective_support[objective]
        if support == "strong":
            reasons.append(f"Soutien fort à l'objectif « {label} ».")
        elif support == "partial":
            neutral.append(f"Soutien partiel à l'objectif « {label} ».")
        else:
            limitations.append(f"Soutien faible à l'objectif « {label} ».")

    # Business type; not provided = excluded, never negative.
    if profile.business_type is None:
        type_score = None
        missing.append("Type d'activité non renseigné : ce critère est exclu du score.")
    else:
        fit = channel.type_fit(profile.business_type)
        type_score = config.fit_points[fit]
        label = BUSINESS_TYPE_LABELS[profile.business_type]
        if fit == "suited":
            reasons.append(f"Adapté au type d'activité « {label} ».")
        elif fit == "neutral":
            neutral.append(f"Type d'activité « {label} » : neutre (aucune hypothèse).")
        else:
            limitations.append(f"Moins adapté au type d'activité « {label} ».")

    # Weekly time against the channel's estimated needs.
    available = profile.available_minutes
    time_short = available < channel.minimum_minutes
    if available >= channel.typical_minutes:
        time_score = 100.0
        reasons.append(
            f"Temps disponible ({available} min/semaine) suffisant pour un usage régulier "
            f"(environ {channel.typical_minutes} min estimées)."
        )
    elif not time_short:
        time_score = 50.0
        neutral.append(
            f"Temps disponible suffisant pour un usage minimal (environ "
            f"{channel.minimum_minutes} min estimées), pas pour un usage régulier."
        )
    else:
        time_score = 0.0
        limitations.append(
            f"Temps insuffisant : au moins {channel.minimum_minutes} min par semaine estimées, "
            f"{available} min disponibles."
        )

    criteria = {"objectives": objective_score, "business_type": type_score, "time": time_score}
    known = {k: config.weights[k] for k, v in criteria.items() if v is not None}
    known_total = sum(known.values())
    weights_used = {k: w / known_total for k, w in known.items()}
    score = sum(weights_used[k] * criteria[k] for k in weights_used)
    coverage = known_total / sum(config.weights.values())

    feasibility, detail, feasibility_limit, feasibility_missing, first_action = (
        _feasibility(channel, profile)
    )
    if feasibility_limit:
        limitations.insert(0, feasibility_limit)
    if feasibility_missing:
        missing.insert(0, feasibility_missing)

    usage = _usage(profile, channel.channel_id)
    if usage == "unknown":
        missing.append("Canaux déjà utilisés non renseignés.")

    limitations.extend(channel.limitations)

    return score, time_short, ChannelRecommendation(
        channel_id=channel.channel_id,
        name=channel.name,
        suitability_score=round_half_up(score),
        criterion_scores=MappingProxyType({k: (None if v is None else round(v, 1)) for k, v in criteria.items()}),
        weights_used=MappingProxyType({k: round(w, 4) for k, w in weights_used.items()}),
        data_coverage=round(coverage, 4),
        feasibility=feasibility,
        feasibility_detail=detail,
        level="secondaire",  # Set by select_channels
        usage=usage,
        reasons=tuple(reasons),
        neutral_points=tuple(neutral),
        limitations=tuple(limitations),
        missing_information=tuple(missing),
        supported_objectives=supported,
        resources=channel.resources,
        weekly_minutes_estimate=(channel.minimum_minutes, channel.typical_minutes),
        first_action=first_action,
    )


def select_channels(
    profile: BusinessProfile,
    config: ChannelScoringConfig = DEFAULT_CONFIG,
    catalogue: tuple[MarketingChannel, ...] = CHANNEL_CATALOGUE,
) -> ChannelSelectionResult:
    """Rank every channel of the catalogue for this profile."""
    assessed = [(index, *_assess(channel, profile, config)) for index, channel in enumerate(catalogue)]
    # Highest score first; catalogue order breaks ties, so results are stable.
    assessed.sort(key=lambda item: (-item[1], item[0]))

    limit = config.priority_limit(profile.available_minutes)
    priority_count = 0
    results = []
    for _, _, time_short, recommendation in assessed:
        # Levels use the displayed whole number, never the unrounded score.
        score = recommendation.suitability_score
        if recommendation.feasibility == "not_feasible":
            level = "non_adapte"
        elif recommendation.feasibility == "to_verify":
            level = "a_verifier"
        elif time_short or score < config.recommended_threshold:
            level = "secondaire"
        elif score >= config.priority_threshold and priority_count < limit:
            level = "prioritaire"
            priority_count += 1
        else:
            level = "recommande"
            if score >= config.priority_threshold:
                recommendation = replace(recommendation, limitations=(
                    "Non prioritaire pour l'instant : le temps disponible ne permet pas "
                    f"plus de {limit} canal(aux) prioritaire(s).",
                    *recommendation.limitations,
                ))
        results.append(replace(recommendation, level=level))

    results.sort(key=lambda r: LEVEL_ORDER.index(r.level))  # Stable: keeps score order

    notes = [SCORE_NOTE, ASSUMPTIONS_NOTE, ORGANIC_NOTE]
    if profile.available_channels == ():
        notes.append("Vous n'utilisez encore aucun canal : chaque canal peut être lancé.")
    if profile.business_type is None:
        notes.append("Renseignez le type d'activité pour une évaluation plus précise.")

    return ChannelSelectionResult(
        recommendations=tuple(results),
        priority_limit=limit,
        notes=tuple(notes),
    )
