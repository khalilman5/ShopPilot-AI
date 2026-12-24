"""Dashboard (overview of Ma boutique, Marketing Copilot and Strategy Lab), read-only.

Every figure comes from data the merchant saved or from the application's own state:
- the business profile (business_service.get_business_profile);
- the saved catalogue (product_inventory, business_service.saved_products): names, prices,
  stocks and Instagram statistics typed by the merchant, and Ma boutique's engagement rate;
- the Marketing Copilot conversations of this shop (counts and last title, no content);
- whether campaign generation is configured (GEMINI_API_KEY present, never its value).
Nothing comes from the Olist simulation: no forecast, no simulated sale, no Olist price.
Strategy Lab results are not stored by the backend (each analysis is recomputed), so none
are reported here. Reads never write and never create a database or a table.
"""

from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .business_service import engagement_rate, get_business_profile, saved_products
from .profile import BUSINESS_TYPE_LABELS, CHANNEL_LABELS, OBJECTIVE_LABELS
from .schemas import ServiceError

LOGGER = logging.getLogger("shoppilot.dashboard")
LANGUAGE_LABELS = {"fr": "Français", "ary": "Darija marocaine"}
INSTAGRAM = ("instagram_views", "instagram_likes", "instagram_comments", "instagram_shares")


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class DashboardProfile(_Model):
    state: Literal["saved", "not_saved", "unreadable"]
    business_name: str | None = None
    business_type: str | None = None  # French label
    sector: str | None = None
    city: str | None = None
    description: str | None = None
    objectives: tuple[str, ...] = ()  # French labels
    channels: tuple[str, ...] | None = None  # None: not stated; (): none
    preferred_language: str | None = None
    missing_information: tuple[str, ...] = ()
    updated_at: str | None = None


class DashboardProduct(_Model):
    name: str | None
    price: float | None
    stock_quantity: int | None
    instagram_views: int | None
    instagram_likes: int | None
    instagram_comments: int | None
    instagram_shares: int | None
    engagement_rate: float | None  # Ma boutique's rate, from the merchant's statistics
    missing: tuple[str, ...]  # "nom", "prix", "stock", "statistiques Instagram"


class DashboardCatalogue(_Model):
    saved_products: int
    products: tuple[DashboardProduct, ...]
    total_stock: int | None  # Sum of the known stocks; None when no stock is known
    out_of_stock: tuple[str, ...]
    incomplete_products: int
    with_instagram_statistics: int


class DashboardCopilot(_Model):
    conversations: int
    messages: int
    last_conversation_title: str | None = None
    last_activity_at: str | None = None


class DashboardStrategy(_Model):
    campaign_generation: Literal["configured", "not_configured"]
    analysis_stored: bool = False  # The backend never stores an analysis


class DashboardResponse(_Model):
    status: Literal["ok", "error"]
    profile: DashboardProfile | None = None
    catalogue: DashboardCatalogue | None = None
    copilot: DashboardCopilot | None = None
    strategy: DashboardStrategy | None = None
    error: ServiceError | None = None


def _int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _float(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _profile(db_path, profile_id) -> DashboardProfile:
    response = get_business_profile(db_path=db_path, profile_id=profile_id)
    if response.status != "ok":
        return DashboardProfile(state="unreadable")
    if response.state != "saved" or response.profile is None:
        return DashboardProfile(state=response.state or "not_saved")
    p = response.profile
    return DashboardProfile(
        state="saved", business_name=p.business_name,
        business_type=BUSINESS_TYPE_LABELS.get(p.business_type, p.business_type),
        sector=p.sector, city=p.city, description=p.description,
        objectives=tuple(OBJECTIVE_LABELS.get(o, o) for o in p.objectives),
        channels=None if p.available_channels is None
        else tuple(CHANNEL_LABELS.get(c, c) for c in p.available_channels),
        preferred_language=LANGUAGE_LABELS.get(p.preferred_language, p.preferred_language),
        missing_information=response.missing_information, updated_at=response.updated_at)


def _product(row: dict) -> DashboardProduct:
    name = row["name"].strip() if isinstance(row.get("name"), str) and row["name"].strip() else None
    stats = {key: _int(row.get(key)) for key in INSTAGRAM}
    missing = [label for label, value in (("nom", name), ("prix", _float(row.get("price"))),
                                          ("stock", _int(row.get("stock_quantity")))) if value is None]
    if all(value is None for value in stats.values()):
        missing.append("statistiques Instagram")
    return DashboardProduct(name=name, price=_float(row.get("price")),
                            stock_quantity=_int(row.get("stock_quantity")), **stats,
                            engagement_rate=engagement_rate(row), missing=tuple(missing))


def _catalogue(db_path) -> DashboardCatalogue:
    products = tuple(_product(row) for row in saved_products(db_path))
    stocks = [p.stock_quantity for p in products if p.stock_quantity is not None]
    return DashboardCatalogue(
        saved_products=len(products), products=products,
        total_stock=sum(stocks) if stocks else None,
        out_of_stock=tuple(p.name or "Produit sans nom" for p in products if p.stock_quantity == 0),
        incomplete_products=sum(1 for p in products if p.missing),
        with_instagram_statistics=sum(1 for p in products if "statistiques Instagram" not in p.missing))


def _copilot(db_path, profile_id) -> DashboardCopilot:
    from copilot.schemas.shop_context import owner_id  # Owner of this shop's conversations

    path = Path(db_path)
    if not path.is_file():
        return DashboardCopilot(conversations=0, messages=0)
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"copilot_conversations", "copilot_messages"} <= tables:
            return DashboardCopilot(conversations=0, messages=0)
        owner = str(owner_id(profile_id))
        conversations = db.execute("SELECT COUNT(*) FROM copilot_conversations WHERE profile_id=?",
                                   (owner,)).fetchone()[0]
        messages = db.execute(
            """SELECT COUNT(*) FROM copilot_messages AS m JOIN copilot_conversations AS c
               ON c.id = m.conversation_id WHERE c.profile_id=?""", (owner,)).fetchone()[0]
        last = db.execute("""SELECT title, updated_at FROM copilot_conversations WHERE profile_id=?
                             ORDER BY updated_at DESC, id DESC LIMIT 1""", (owner,)).fetchone()
    return DashboardCopilot(conversations=conversations, messages=messages,
                            last_conversation_title=last[0] if last else None,
                            last_activity_at=last[1] if last else None)


def get_dashboard_summary(*, db_path, profile_id: str = "default",
                          llm_configured: bool = False) -> DashboardResponse:
    try:
        return DashboardResponse(
            status="ok", profile=_profile(db_path, profile_id), catalogue=_catalogue(db_path),
            copilot=_copilot(db_path, profile_id),
            strategy=DashboardStrategy(
                campaign_generation="configured" if llm_configured else "not_configured"))
    except (sqlite3.Error, OSError):
        LOGGER.exception("Lecture du tableau de bord impossible")
        return DashboardResponse(status="error", error=ServiceError(
            code="internal_error", message="Le tableau de bord n'a pas pu être chargé. Réessayez."))
