"""BusinessSnapshot: a read-only, provenance-aware view of the current SQLite data.

The adapter restates what the database holds; it decides nothing and fills no gap.

- The database is opened with SQLite's read-only mode (`mode=ro`): a missing file is
  an error, never a new database, and no table is created or changed.
- Unknown (NULL) stays distinct from zero.
- The database records no currency. A price is exposed without currency; Part 3
  confirms MAD prices separately (comparison with the historical Olist price).
- Product identifiers are those of the Olist simulation catalogue.
- The database holds no sales at all: neither real merchant sales nor simulated
  Olist sales (those come from the simulation, outside this snapshot).
- Declared values and defaults: the profile is stored with every field, so a
  stored value equal to the model's default cannot be told apart from a value the
  merchant chose; it is reported as `declared_or_default`.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import MISSING, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from strategy.models import BusinessProfile
from strategy.profile import profile_from_dict

SNAPSHOT_VERSION = "1.0"
TIMESTAMP_NOTE = "Horodatage SQLite CURRENT_TIMESTAMP (UTC, format AAAA-MM-JJ HH:MM:SS)."
CURRENCY_NOTE = (
    "La base n'enregistre aucune devise. Le formulaire présente la colonne en MAD, mais "
    "un prix n'est confirmé en MAD que s'il diffère du prix historique Olist (contrôle "
    "fait par la Partie 3)."
)
LIMITATIONS = (
    "Un seul profil par base (identifiant « default »).",
    "Identifiants de produits issus du catalogue de la simulation Olist, pas d'identifiant interne.",
    "Aucune devise enregistrée pour les prix.",
    "Aucune vente réelle de la boutique enregistrée.",
    "Aucune caractéristique de produit (matière, couleur, taille, variantes, usage).",
    "Valeur déclarée et valeur par défaut indiscernables quand elles sont égales.",
    "Un seul horodatage par ligne : il ne dit pas quel champ a changé.",
)

ProfileStatus = Literal["declared", "declared_or_default", "not_provided", "model_default"]
ValueStatus = Literal["known", "unknown", "invalid"]
NameKind = Literal["commercial", "technical", "missing"]


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class ProfileField(_Model):
    name: str
    value: JsonValue
    status: ProfileStatus
    note: str | None = None


class SnapshotProfile(_Model):
    profile_id: str
    json_version: int | None
    updated_at: str | None
    fields: tuple[ProfileField, ...]
    data: dict[str, JsonValue]  # Stored JSON, verbatim
    valid: bool
    validation_error: str | None


class Quantity(_Model):
    value: int | None
    status: ValueStatus
    raw: JsonValue = None  # Original value when it is invalid


class SnapshotPrice(_Model):
    amount: float | None
    status: ValueStatus
    currency: None = None  # Never recorded in the current database
    currency_status: Literal["not_recorded"] = "not_recorded"
    raw: JsonValue = None


class InstagramMetrics(_Model):
    views: Quantity
    likes: Quantity
    comments: Quantity
    shares: Quantity
    complete: bool


class SnapshotProduct(_Model):
    product_id: str
    id_source: Literal["olist_simulation_catalogue"]
    name: str | None  # Stored text, verbatim (may be a technical name)
    name_kind: NameKind
    category: str | None
    stock: Quantity
    price: SnapshotPrice
    instagram: InstagramMetrics
    updated_at: str | None
    provenance: Literal["declared"]  # Entered by the merchant in the catalogue form
    issues: tuple[str, ...]


class DataCoverage(_Model):
    profile_present: bool
    profile_valid: bool
    products: int = Field(ge=0)
    stock_known: int = Field(ge=0)
    price_known: int = Field(ge=0)
    commercial_name_known: int = Field(ge=0)
    instagram_complete: int = Field(ge=0)


class BusinessSnapshot(_Model):
    snapshot_version: Literal["1.0"]
    source_database: str  # File name only
    read_at: str
    tables: tuple[str, ...]
    profile: SnapshotProfile | None
    products: tuple[SnapshotProduct, ...]
    coverage: DataCoverage
    actual_sales: Literal["not_recorded"]
    simulated_data: str
    timestamp_note: str
    currency_note: str
    limitations: tuple[str, ...]

    def product(self, product_id: str) -> SnapshotProduct:
        for item in self.products:
            if item.product_id == product_id:
                return item
        raise KeyError(product_id)


# ---------- reading ----------

def _connect_read_only(db_path: Path) -> sqlite3.Connection:
    path = Path(db_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Base introuvable : {path} (aucune base n'est créée).")
    connection = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def _defaults() -> dict[str, Any]:
    values = {}
    for f in fields(BusinessProfile):
        if f.default is not MISSING:
            values[f.name] = f.default
        elif f.default_factory is not MISSING:
            values[f.name] = f.default_factory()
    return values


def _jsonable(value: Any) -> JsonValue:
    if isinstance(value, tuple):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    return value


def _same(stored: Any, default: Any) -> bool:
    return _jsonable(stored) == _jsonable(default)


def _profile_fields(data: dict) -> tuple[ProfileField, ...]:
    defaults = _defaults()
    result = []
    for f in fields(BusinessProfile):
        name = f.name
        if name not in data:
            if name in defaults:
                result.append(ProfileField(
                    name=name, value=_jsonable(defaults[name]), status="model_default",
                    note="Absent de la base : valeur par défaut du modèle."))
            else:
                result.append(ProfileField(name=name, value=None, status="not_provided",
                                           note="Champ obligatoire absent de la base."))
            continue
        value = _jsonable(data[name])
        if value is None:
            result.append(ProfileField(name=name, value=None, status="not_provided"))
        elif name in defaults and _same(value, defaults[name]):
            result.append(ProfileField(
                name=name, value=value, status="declared_or_default",
                note="Égale à la valeur par défaut : déclarée ou laissée par défaut, indiscernable."))
        else:
            result.append(ProfileField(name=name, value=value, status="declared"))
    return tuple(result)


def _read_profile(connection, profile_id: str) -> SnapshotProfile | None:
    row = connection.execute(
        "SELECT profile_id, profile_json, updated_at FROM business_profile WHERE profile_id = ?",
        (profile_id,)).fetchone()
    if row is None:
        return None
    try:
        data = json.loads(row["profile_json"])
        if not isinstance(data, dict):
            raise ValueError("Le profil enregistré n'est pas un objet JSON.")
    except (ValueError, TypeError) as error:
        return SnapshotProfile(profile_id=row["profile_id"], json_version=None,
                               updated_at=row["updated_at"], fields=(), data={}, valid=False,
                               validation_error=f"JSON illisible : {error}")
    try:
        profile_from_dict(data)
        valid, error = True, None
    except (ValueError, TypeError) as exc:
        valid, error = False, str(exc)
    version = data.get("version")
    return SnapshotProfile(
        profile_id=row["profile_id"],
        json_version=version if isinstance(version, int) and not isinstance(version, bool) else None,
        updated_at=row["updated_at"], fields=_profile_fields(data), data=_jsonable(data),
        valid=valid, validation_error=error,
    )


def _count(raw: Any, label: str, issues: list[str]) -> Quantity:
    if raw is None:
        return Quantity(value=None, status="unknown")
    if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
        return Quantity(value=raw, status="known")
    issues.append(f"{label} invalide : {raw!r}")
    return Quantity(value=None, status="invalid", raw=raw)


def _price(raw: Any, issues: list[str]) -> SnapshotPrice:
    if raw is None:
        return SnapshotPrice(amount=None, status="unknown")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw == raw and raw >= 0:
        return SnapshotPrice(amount=float(raw), status="known")
    issues.append(f"prix invalide : {raw!r}")
    return SnapshotPrice(amount=None, status="invalid", raw=raw)


def _name_kind(name: str | None, product_id: str) -> NameKind:
    """Same rule as test_gemini.nom_commercial (checked by a test)."""
    text = (name or "").strip()
    if not text:
        return "missing"
    if text == f"Produit {product_id}" or product_id in text:
        return "technical"
    return "commercial"


def _read_products(connection) -> tuple[SnapshotProduct, ...]:
    rows = connection.execute(
        """SELECT product_id, name, stock_quantity, price, category, instagram_views,
                  instagram_likes, instagram_comments, instagram_shares, updated_at
           FROM product_inventory ORDER BY product_id""").fetchall()
    products = []
    for row in rows:
        issues: list[str] = []
        pid = str(row["product_id"])
        metrics = {key: _count(row[f"instagram_{key}"], f"instagram_{key}", issues)
                   for key in ("views", "likes", "comments", "shares")}
        products.append(SnapshotProduct(
            product_id=pid, id_source="olist_simulation_catalogue", name=row["name"],
            name_kind=_name_kind(row["name"], pid), category=row["category"],
            stock=_count(row["stock_quantity"], "stock", issues),
            price=_price(row["price"], issues),
            instagram=InstagramMetrics(
                **metrics, complete=all(m.status == "known" for m in metrics.values())),
            updated_at=row["updated_at"], provenance="declared", issues=tuple(issues),
        ))
    return tuple(products)


def read_business_snapshot(
    db_path: str | Path,
    *,
    profile_id: str = "default",
    read_at: datetime | None = None,
) -> BusinessSnapshot:
    """Read the profile and catalogue without writing anything."""
    connection = _connect_read_only(Path(db_path))
    try:
        tables = tuple(sorted(r["name"] for r in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")))
        profile = _read_profile(connection, profile_id) if "business_profile" in tables else None
        products = _read_products(connection) if "product_inventory" in tables else ()
    finally:
        connection.close()
    moment = read_at or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        raise ValueError("read_at must include a time zone")
    return BusinessSnapshot(
        snapshot_version=SNAPSHOT_VERSION, source_database=Path(db_path).name,
        read_at=moment.isoformat(), tables=tables, profile=profile, products=products,
        coverage=DataCoverage(
            profile_present=profile is not None,
            profile_valid=profile is not None and profile.valid,
            products=len(products),
            stock_known=sum(p.stock.status == "known" for p in products),
            price_known=sum(p.price.status == "known" for p in products),
            commercial_name_known=sum(p.name_kind == "commercial" for p in products),
            instagram_complete=sum(p.instagram.complete for p in products),
        ),
        actual_sales="not_recorded",
        simulated_data=("Les ventes et projections Olist ne sont pas dans cette base : elles "
                        "viennent de la simulation (predict_week) et restent hors du snapshot."),
        timestamp_note=TIMESTAMP_NOTE, currency_note=CURRENCY_NOTE, limitations=LIMITATIONS,
    )

