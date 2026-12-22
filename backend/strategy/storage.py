"""Persistance locale du catalogue ShopPilot AI avec SQLite."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path


def _connect(db_path):
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def init_db(db_path):
    """Crée la base et la table si elles n'existent pas déjà."""
    with _connect(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS product_inventory (
                product_id TEXT PRIMARY KEY,
                name TEXT,
                stock_quantity INTEGER,
                price REAL,
                category TEXT,
                instagram_views INTEGER,
                instagram_likes INTEGER,
                instagram_comments INTEGER,
                instagram_shares INTEGER,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )


def load_inventory(product_ids, db_path):
    """Retourne les données persistées, indexées par product_id."""
    ids = list(dict.fromkeys(str(product_id) for product_id in product_ids))
    if not ids:
        return {}

    placeholders = ",".join("?" for _ in ids)
    with _connect(db_path) as connection:
        rows = connection.execute(
            f"""
            SELECT product_id, name, stock_quantity, price, category,
                   instagram_views, instagram_likes,
                   instagram_comments, instagram_shares
            FROM product_inventory
            WHERE product_id IN ({placeholders})
            """,
            ids,
        ).fetchall()

    return {
        row["product_id"]: dict(row)
        for row in rows
    }


def save_inventory(rows, db_path):
    """Insère ou met à jour les informations de chaque produit.

    Toutes les lignes sont validées avant l'écriture : une seule ligne invalide
    lève une ValueError et rien n'est écrit (pas d'écriture partielle).
    """
    from .inventory import parse_inventory_rows

    rows = list(rows)
    parse_inventory_rows(rows)
    values = []
    for row in rows:
        values.append((
            str(row["product_id"]),
            row.get("name"),
            row.get("stock_quantity"),
            row.get("price"),
            row.get("category"),
            row.get("instagram_views"),
            row.get("instagram_likes"),
            row.get("instagram_comments"),
            row.get("instagram_shares"),
        ))

    if not values:
        return

    with _connect(db_path) as connection:
        connection.executemany(
            """
            INSERT INTO product_inventory (
                product_id, name, stock_quantity, price, category,
                instagram_views, instagram_likes,
                instagram_comments, instagram_shares, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(product_id) DO UPDATE SET
                name = excluded.name,
                stock_quantity = excluded.stock_quantity,
                price = excluded.price,
                category = excluded.category,
                instagram_views = excluded.instagram_views,
                instagram_likes = excluded.instagram_likes,
                instagram_comments = excluded.instagram_comments,
                instagram_shares = excluded.instagram_shares,
                updated_at = CURRENT_TIMESTAMP
            """,
            values,
        )


def load_profile(db_path, profile_id="default"):
    """Retourne le profil enregistré, ou None. N'écrit jamais dans la base."""
    if not Path(db_path).exists():
        return None

    with closing(_connect(db_path)) as connection:
        table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'business_profile'"
        ).fetchone()
        if table is None:
            return None
        row = connection.execute(
            "SELECT profile_json FROM business_profile WHERE profile_id = ?",
            (profile_id,),
        ).fetchone()

    return None if row is None else json.loads(row["profile_json"])


def save_profile(profile_data, db_path, profile_id="default"):
    """Enregistre le profil. La table est créée au premier enregistrement."""
    content = json.dumps(profile_data, ensure_ascii=False, allow_nan=False)

    with closing(_connect(db_path)) as connection, connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS business_profile (
                profile_id TEXT PRIMARY KEY,
                profile_json TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            INSERT INTO business_profile (profile_id, profile_json)
            VALUES (?, ?)
            ON CONFLICT(profile_id) DO UPDATE SET
                profile_json = excluded.profile_json,
                updated_at = CURRENT_TIMESTAMP
            """,
            (profile_id, content),
        )
