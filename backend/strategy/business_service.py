"""Business Management service (Part 1): the entry points of the /api/business routes.

Thin layer over the existing functions (profile.py, inventory.py, storage.py,
channels.py, business_data): no business rule is added or changed here.
- Reads never write: a missing database or table is reported, never created.
- Writes validate everything first, then write in one transaction (all or nothing).
- The catalogue is the set of products of the Olist simulation week, as in the
  Streamlit page (app.py): other products are refused, never saved.
"""

from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from dataclasses import MISSING, fields
from math import isfinite
from pathlib import Path
from typing import Callable

from pydantic import ValidationError

from . import storage
from .adapters import predictions_to_candidates
from .business_schemas import (
    CatalogueInput, CatalogueNotice, CatalogueProduct, CatalogueResponse, ChannelOut,
    ChannelsResponse, Choice, OptionsResponse, ProfileData, ProfileDefaults, ProfileInput,
    ProfileResponse,
)
from .channels import select_channels
from .inventory import parse_inventory_rows
from .models import BUSINESS_TYPES, CHANNELS, LANGUAGES, OBJECTIVES, TEXT_LIMITS, BusinessProfile
from .models import ProfileFieldError
from .profile import (
    BUSINESS_TYPE_LABELS, CHANNEL_LABELS, OBJECTIVE_LABELS, PROFILE_VERSION,
    missing_profile_information, profile_error_message, profile_from_dict, profile_to_dict,
)
from .schemas import ServiceError

LOGGER = logging.getLogger("shoppilot.business.service")

# Same labels as app.LANGUES (the Streamlit page keeps its own copy).
LANGUAGE_LABELS = {"fr": "Français", "ary": "الدارجة المغربية"}

UNREADABLE_PROFILE = ("Le profil enregistré est illisible et n'a pas été utilisé. "
                      "Vérifiez les informations, puis enregistrez-les.")
NOT_SAVED_PROFILE = "Aucun profil n'est encore enregistré pour cette boutique."
NOT_IN_WEEK = ("Ce produit ne fait pas partie du catalogue de la semaine analysée : "
               "il ne peut pas être enregistré ici.")
DUPLICATE_ROW = "Ce produit apparaît plusieurs fois dans la liste."
INSTAGRAM = ("instagram_views", "instagram_likes", "instagram_comments", "instagram_shares")

Simulation = Callable[[str], object]  # week -> predictions DataFrame (test_inference format)


def _error(code, message, field=None) -> ServiceError:
    return ServiceError(code=code, message=message, field=field)


def _parse(model, request):
    """(parsed request, None) or (None, invalid_request error), like strategy.service."""
    if isinstance(request, model):
        return request, None
    try:
        return model.model_validate(request or {}), None
    except ValidationError as error:
        first = error.errors()[0]
        field = ".".join(str(p) for p in first.get("loc", ())) or None
        return None, _error("invalid_request", "Requête invalide : vérifiez les paramètres.",
                            field)


# ---------- options ----------

def _profile_defaults() -> ProfileDefaults:
    values = {}
    for f in fields(BusinessProfile):
        if f.default is not MISSING:
            values[f.name] = f.default
        elif f.default_factory is not MISSING:
            values[f.name] = f.default_factory()
    return ProfileDefaults(**{name: values[name] for name in ProfileDefaults.model_fields})


def business_options() -> OptionsResponse:
    """Allowed values and their French labels, from the existing constants."""
    return OptionsResponse(
        business_types=tuple(Choice(value=v, label=BUSINESS_TYPE_LABELS[v]) for v in BUSINESS_TYPES),
        objectives=tuple(Choice(value=v, label=OBJECTIVE_LABELS[v]) for v in OBJECTIVES),
        channels=tuple(Choice(value=v, label=CHANNEL_LABELS[v]) for v in CHANNELS),
        languages=tuple(Choice(value=v, label=LANGUAGE_LABELS[v]) for v in LANGUAGES),
        text_limits=dict(TEXT_LIMITS),
        profile_defaults=_profile_defaults(),
    )


# ---------- profile ----------

def _snapshot_profile(db_path, profile_id):
    """The saved profile as BusinessSnapshot reads it (read-only), or FileNotFoundError."""
    import business_data  # Looked up at call time, as in strategy.service

    return business_data.read_business_snapshot(db_path, profile_id=profile_id).profile


def get_business_profile(*, db_path, profile_id: str = "default") -> ProfileResponse:
    """Saved profile and its state. Never writes, never saves a default profile."""
    try:
        saved = _snapshot_profile(db_path, profile_id)
    except FileNotFoundError:
        saved = None
    except Exception:
        LOGGER.exception("Lecture du profil impossible")
        return ProfileResponse(status="error", error=_error(
            "internal_error", "Le profil enregistré n'a pas pu être lu."))
    if saved is None:
        return ProfileResponse(status="ok", state="not_saved", message=NOT_SAVED_PROFILE)
    if not saved.valid:
        return ProfileResponse(status="ok", state="unreadable", updated_at=saved.updated_at,
                               message=UNREADABLE_PROFILE)
    profile = profile_from_dict(saved.data)
    return ProfileResponse(
        status="ok", state="saved", profile=ProfileData(**profile_to_dict(profile)),
        missing_information=missing_profile_information(profile), updated_at=saved.updated_at)


def save_business_profile(request: ProfileInput | dict | None, *, db_path,
                          profile_id: str = "default") -> ProfileResponse:
    """Validate the whole profile with BusinessProfile, then replace the saved one."""
    request, error = _parse(ProfileInput, request)
    if error:
        return ProfileResponse(status="error", error=error)
    data = request.model_dump()
    if data["objective_weights"] is None:
        del data["objective_weights"]  # BusinessProfile default: equal importance
    try:
        profile = profile_from_dict({"version": PROFILE_VERSION, **data})
    except ProfileFieldError as exc:
        return ProfileResponse(status="error", error=_error(
            "invalid_input", profile_error_message(exc), exc.field))
    except (ValueError, TypeError):
        return ProfileResponse(status="error", error=_error(
            "invalid_input", "Le profil contient une valeur non valide."))
    try:
        storage.save_profile(profile_to_dict(profile), db_path, profile_id=profile_id)
    except (sqlite3.Error, OSError):
        LOGGER.exception("Enregistrement du profil impossible")
        return ProfileResponse(status="error", error=_error(
            "internal_error", "Le profil n'a pas pu être enregistré. Réessayez."))
    return get_business_profile(db_path=db_path, profile_id=profile_id)


# ---------- channels ----------

def get_business_channels(*, db_path, profile_id: str = "default") -> ChannelsResponse:
    """select_channels on the saved profile: the same function the Strategy Agent uses."""
    try:
        saved = _snapshot_profile(db_path, profile_id)
    except FileNotFoundError:
        return ChannelsResponse(status="error", error=_error(
            "data_not_found", "Aucune donnée enregistrée pour cette boutique."))
    except Exception:
        LOGGER.exception("Lecture du profil impossible")
        return ChannelsResponse(status="error", error=_error(
            "internal_error", "Le profil enregistré n'a pas pu être lu."))
    if saved is None:
        return ChannelsResponse(status="error", error=_error(
            "profile_missing", "Enregistrez le profil de la boutique."))
    if not saved.valid:
        return ChannelsResponse(status="error", error=_error(
            "profile_invalid", "Le profil enregistré est incomplet ou invalide."))
    result = select_channels(profile_from_dict(saved.data))
    return ChannelsResponse(
        status="ok", priority_limit=result.priority_limit, notes=tuple(result.notes),
        channels=tuple(ChannelOut(
            channel_id=r.channel_id, name=r.name, level=r.level, level_label=r.level_label,
            suitability_score=r.suitability_score, data_coverage=r.data_coverage,
            feasibility=r.feasibility, feasibility_detail=r.feasibility_detail,
            usage=r.usage, usage_label=r.usage_label, reasons=tuple(r.reasons),
            neutral_points=tuple(r.neutral_points), limitations=tuple(r.limitations),
            missing_information=tuple(r.missing_information),
            supported_objectives=tuple(r.supported_objectives), resources=tuple(r.resources),
            weekly_minutes_estimate=tuple(r.weekly_minutes_estimate),
            first_action=r.first_action,
        ) for r in result.recommendations))


# ---------- catalogue ----------

def _week(week: str, simulate: Simulation | None):
    """(products of the week, products of the category with no forecast sale)."""
    from .service import CATEGORY, olist_simulation

    predictions = (simulate or olist_simulation)(week)
    candidates = predictions_to_candidates(predictions, category=CATEGORY, positive_only=True)
    without_sale = [
        p for p in predictions_to_candidates(predictions, category=CATEGORY, positive_only=False)
        if p.predicted_units_7d is None or p.predicted_units_7d <= 0
    ]
    return candidates, without_sale


def _saved_rows(db_path, product_ids) -> dict:
    """Saved catalogue rows, read without creating the database or its table."""
    path = Path(db_path)
    if not product_ids or not path.is_file():
        return {}
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'product_inventory'"
        ).fetchone()
    if table is None:
        return {}
    return storage.load_inventory(product_ids, path)


def saved_products(db_path) -> tuple[dict, ...]:
    """All products saved by the merchant (product_inventory), read-only, sorted by name.

    Only merchant-entered values: no Olist simulation is run and no Olist price is used.
    Shared by the Dashboard and the Marketing Copilot (one source for the saved catalogue).
    """
    path = Path(db_path)
    if not path.is_file():
        return ()
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'product_inventory'"
        ).fetchone()
        if table is None:
            return ()
        rows = connection.execute(
            """SELECT product_id, name, stock_quantity, price, category, instagram_views,
                      instagram_likes, instagram_comments, instagram_shares, updated_at
               FROM product_inventory ORDER BY name COLLATE NOCASE, product_id""").fetchall()
    return tuple(dict(row) for row in rows)


def engagement_rate(row: dict) -> float | None:
    """Ma boutique's engagement rate (inventory.parse_inventory_rows), None when not computable."""
    try:
        return parse_inventory_rows([row])[0].engagement_score
    except (ValueError, TypeError):
        return None


def _count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _amount(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        return None
    return float(value)


def _product(candidate, saved: dict | None) -> CatalogueProduct:
    """One catalogue row, merged as in app.py: saved values over empty defaults,
    reference and category from the analysed catalogue, never the Olist price."""
    row = {"product_id": candidate.product_id, "name": candidate.name, "stock_quantity": None,
           "price": None, "category": candidate.category, **{key: None for key in INSTAGRAM}}
    row.update(saved or {})
    row["product_id"], row["category"] = candidate.product_id, candidate.category
    name = row["name"] if isinstance(row["name"], str) and row["name"].strip() else candidate.name
    row["name"] = name
    issue, rate = None, None
    try:
        rate = parse_inventory_rows([row])[0].engagement_score
    except (ValueError, TypeError) as error:
        issue = str(error)
    return CatalogueProduct(
        product_id=candidate.product_id, name=name, name_is_default=name == candidate.name,
        category=candidate.category, stock_quantity=_count(row["stock_quantity"]),
        price=_amount(row["price"]), **{key: _count(row[key]) for key in INSTAGRAM},
        engagement_rate=rate, saved=saved is not None, issue=issue)


def _catalogue(week, candidates, without_sale, db_path) -> CatalogueResponse:
    saved = _saved_rows(db_path, [p.product_id for p in candidates + without_sale])
    return CatalogueResponse(
        status="ok", simulation_week=week, notice=CatalogueNotice(),
        products=tuple(_product(p, saved.get(p.product_id)) for p in candidates),
        excluded=tuple(_product(p, saved[p.product_id]) for p in without_sale
                       if p.product_id in saved))


def _simulation_error():
    return CatalogueResponse(status="error", error=_error(
        "simulation_unavailable", "La simulation des ventes est indisponible pour le moment."))


def get_business_catalogue(simulation_week: str | None = None, *, db_path,
                           simulate: Simulation | None = None) -> CatalogueResponse:
    """Products of the week, completed by the merchant's saved values. Never writes."""
    request, error = _parse(CatalogueInput, {"rows": [], **(
        {} if simulation_week is None else {"simulation_week": simulation_week})})
    if error:
        return CatalogueResponse(status="error", error=error)
    try:
        candidates, without_sale = _week(request.simulation_week, simulate)
    except Exception:
        LOGGER.exception("Simulation Olist indisponible")
        return _simulation_error()
    try:
        return _catalogue(request.simulation_week, candidates, without_sale, db_path)
    except Exception:
        LOGGER.exception("Lecture du catalogue impossible")
        return CatalogueResponse(status="error", error=_error(
            "internal_error", "Le catalogue enregistré n'a pas pu être lu."))


def save_business_catalogue(request: CatalogueInput | dict | None, *, db_path,
                            simulate: Simulation | None = None) -> CatalogueResponse:
    """Validate every row, then save them all in one transaction, or none."""
    request, error = _parse(CatalogueInput, request)
    if error:
        return CatalogueResponse(status="error", error=error)
    try:
        candidates, without_sale = _week(request.simulation_week, simulate)
    except Exception:
        LOGGER.exception("Simulation Olist indisponible")
        return _simulation_error()
    week = {p.product_id: p for p in candidates}
    rows, seen = [], set()
    for index, item in enumerate(request.rows):
        if item.product_id not in week:
            return CatalogueResponse(status="error", error=_error(
                "invalid_input", NOT_IN_WEEK, f"rows.{index}.product_id"))
        if item.product_id in seen:
            return CatalogueResponse(status="error", error=_error(
                "invalid_input", DUPLICATE_ROW, f"rows.{index}.product_id"))
        seen.add(item.product_id)
        # The category always comes from the analysed catalogue (as in app.py).
        row = {**item.model_dump(), "category": week[item.product_id].category}
        try:
            parse_inventory_rows([row])
        except (ValueError, TypeError) as exc:
            return CatalogueResponse(status="error", error=_error(
                "invalid_input", str(exc), f"rows.{index}"))
        rows.append(row)
    if rows:
        try:
            storage.init_db(db_path)
            storage.save_inventory(rows, db_path)  # Validates all rows again, then one transaction
        except ValueError as exc:
            return CatalogueResponse(status="error", error=_error("invalid_input", str(exc)))
        except (sqlite3.Error, OSError):
            LOGGER.exception("Enregistrement du catalogue impossible")
            return CatalogueResponse(status="error", error=_error(
                "internal_error", "Le catalogue n'a pas pu être enregistré. Réessayez."))
    return _catalogue(request.simulation_week, candidates, without_sale, db_path)
