"""Business profile helpers shared by the interface and the strategy modules.

This module depends on neither Streamlit nor SQLite.
"""

from __future__ import annotations

from dataclasses import asdict, fields
from typing import Any, Mapping

from .models import TEXT_LIMITS, BusinessProfile, ProfileFieldError

PROFILE_VERSION = 1

BUSINESS_TYPE_LABELS = {
    "fashion": "Boutique de mode",
    "beauty": "Beauté et cosmétiques",
    "electronics": "Électronique",
    "food": "Alimentation et épicerie",
    "home_decor": "Décoration de la maison",
    "general_retail": "Commerce général",
    "other": "Autre",
}

OBJECTIVE_LABELS = {
    "increase_sales": "Augmenter les ventes",
    "clear_stock": "Déstocker",
    "increase_engagement": "Améliorer l'engagement Instagram",
}

CHANNEL_LABELS = {
    "instagram": "Instagram",
    "tiktok": "TikTok",
    "facebook": "Facebook",
    "whatsapp": "WhatsApp Business",
    "email": "E-mail",
    "in_store": "Promotion en boutique",
}

_OPTIONAL_LABELS = {
    "city": "ville",
    "business_type": "type d'activité",
    "sector": "secteur",
    "description": "description",
    "available_channels": "canaux utilisés",
    "target_customers": "clientèle visée",
}

_ERRORS = {
    "business_name": "Le nom de la boutique est obligatoire ({limit} caractères maximum).",
    "city": "La ville ne doit pas dépasser {limit} caractères.",
    "sector": "Le secteur ne doit pas dépasser {limit} caractères.",
    "description": "La description ne doit pas dépasser {limit} caractères.",
    "target_customers": "La clientèle visée ne doit pas dépasser {limit} caractères.",
    "budget_mad": "Le budget doit être un nombre positif ou nul.",
    "available_minutes": "Le temps disponible doit être un nombre entier de minutes, positif ou nul.",
    "objectives": "Sélectionnez au moins un objectif valide, sans doublon.",
    "objective_weights": "L'importance des objectifs n'est pas valide.",
    "available_channels": "La liste des canaux n'est pas valide.",
    "business_type": "Le type d'activité n'est pas valide.",
    "preferred_language": "La langue n'est pas valide.",
    "target_customers_basis": "L'origine de la description de la clientèle n'est pas valide.",
    "has_physical_store": "La réponse sur le magasin physique n'est pas valide.",
    "has_customer_contacts": "La réponse sur la liste de contacts clients n'est pas valide.",
}

YES_NO_LABELS = {None: "Non renseigné", True: "Oui", False: "Non"}


def profile_error_message(error: ProfileFieldError) -> str:
    """Return a French message for the merchant."""
    template = _ERRORS.get(error.field, "Le profil contient une valeur non valide.")
    return template.format(limit=TEXT_LIMITS.get(error.field))


def missing_profile_information(profile: BusinessProfile) -> tuple[str, ...]:
    """List the optional information that was not provided, in French."""
    return tuple(
        label for name, label in _OPTIONAL_LABELS.items()
        if getattr(profile, name) is None
    )


def profile_context(profile: BusinessProfile) -> dict[str, Any]:
    """Return what the merchant declared about the shop, in French.

    Missing information is left out, never replaced. The merchant's budget is
    deliberately absent: only Python code may calculate or allocate spending.
    """
    context: dict[str, Any] = {}
    if profile.business_type is not None:
        context["type_activite"] = BUSINESS_TYPE_LABELS[profile.business_type]
    if profile.sector is not None:
        context["secteur"] = profile.sector
    if profile.description is not None:
        context["description"] = profile.description
    if profile.available_channels is not None:
        context["canaux_utilises"] = [
            CHANNEL_LABELS[channel] for channel in profile.available_channels
        ]
    if profile.target_customers is not None:
        context["clientele_visee"] = {
            "texte": profile.target_customers,
            "fiabilite": (
                "déclarée par le commerçant comme issue de données clients"
                if profile.target_customers_basis == "customer_data"
                else "hypothèse du commerçant, non vérifiée"
            ),
        }
    if profile.has_physical_store is not None:
        context["magasin_physique"] = YES_NO_LABELS[profile.has_physical_store]
    if profile.has_customer_contacts is not None:
        context["liste_contacts_clients"] = YES_NO_LABELS[profile.has_customer_contacts]
    return context


def profile_to_dict(profile: BusinessProfile) -> dict[str, Any]:
    """Return JSON-compatible data for storage or a future API."""
    data = asdict(profile)
    data["objectives"] = list(profile.objectives)
    if profile.available_channels is not None:
        data["available_channels"] = list(profile.available_channels)
    return {"version": PROFILE_VERSION, **data}


def profile_from_dict(data: Mapping[str, Any]) -> BusinessProfile:
    """Rebuild and validate a profile. Raises ValueError when it is unusable."""
    if not isinstance(data, Mapping):
        raise ValueError("The profile must be a dictionary")
    if data.get("version") != PROFILE_VERSION:
        raise ValueError(f"Unsupported profile version: {data.get('version')}")
    known = {f.name for f in fields(BusinessProfile)}
    values = {name: value for name, value in data.items() if name in known}
    if "business_name" not in values:
        raise ProfileFieldError("business_name", "is missing")
    return BusinessProfile(**values)
