# Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
# Repris de feature/chatbot (b8861c0), chatbot/backend/app/database/sqlite.py
# Adapté : pas de table business_profiles (le profil est celui de Ma boutique) ; les tables sont créées dans la base de l'utilisateur.
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path


# Adaptation ShopPilot : la base est toujours celle de l'utilisateur (api.dependencies.shop_context).
DEFAULT_DATABASE = None


@contextmanager
def connection(path: Path) -> Iterator[sqlite3.Connection]:
    # Each operation runs in its own transaction on the requesting thread.
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        with db:
            yield db


def initialize(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with connection(path) as db:
        # Adaptation ShopPilot : la table business_profiles n'est pas créée, le profil
        # vient de Ma boutique (strategy.storage) dans la même base de l'utilisateur.
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS copilot_conversations (
                id TEXT PRIMARY KEY NOT NULL,
                profile_id TEXT NOT NULL,
                title TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_copilot_profile_recent
                ON copilot_conversations(profile_id, updated_at DESC);
            CREATE TABLE IF NOT EXISTS copilot_messages (
                id INTEGER PRIMARY KEY,
                conversation_id TEXT NOT NULL REFERENCES copilot_conversations(id),
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_copilot_conversation_history
                ON copilot_messages(conversation_id, id);
            CREATE TABLE IF NOT EXISTS knowledge_documents (
                id TEXT PRIMARY KEY NOT NULL,
                profile_id TEXT,
                name TEXT NOT NULL,
                name_key TEXT NOT NULL,
                fingerprint TEXT NOT NULL,
                payload BLOB NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('indexing','ready','failed')),
                error TEXT,
                model TEXT NOT NULL,
                dimension INTEGER,
                vector_index BLOB,
                created_at TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS knowledge_by_name
                ON knowledge_documents(IFNULL(profile_id, ''), name_key, status)
                WHERE status != 'failed';
            CREATE TABLE IF NOT EXISTS knowledge_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id TEXT NOT NULL REFERENCES knowledge_documents(id) ON DELETE CASCADE,
                page INTEGER,
                content TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS chunks_per_doc ON knowledge_chunks(document_id);
            CREATE TABLE IF NOT EXISTS message_evidence (
                message_id INTEGER PRIMARY KEY REFERENCES copilot_messages(id) ON DELETE CASCADE,
                metadata TEXT NOT NULL
            );
            """
        )
