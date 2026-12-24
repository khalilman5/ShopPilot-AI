# Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
# Repris de feature/chatbot (b8861c0), chatbot/backend/app/services/knowledge.py
# Repris tel quel (seul cet en-tête d'attribution est ajouté).
import hashlib
import logging
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import faiss
import numpy as np

from ..database.sqlite import connection
from ..schemas.knowledge import Document
from .documents import DocumentError, extract, split_pages, validate_file
from .embeddings import SearchSettings, embed

log = logging.getLogger(__name__)
METADATA = """
    SELECT id, name, created_at, status, error,
           CASE WHEN profile_id IS NULL THEN 'shared' ELSE 'private' END AS scope,
           (SELECT COUNT(*) FROM knowledge_chunks WHERE document_id=d.id) AS chunks
    FROM knowledge_documents d
"""


class Library:
    def __init__(self, path: Path, settings: SearchSettings | None = None):
        self.path = path
        self.settings = settings or SearchSettings.load()

    def list(self, owner: str | None) -> list[Document]:
        with connection(self.path) as db:
            rows = db.execute(METADATA + """WHERE profile_id IS NULL OR profile_id=?
                ORDER BY profile_id IS NOT NULL, name_key, created_at DESC""", (owner,))
            return [Document(**row) for row in rows]

    def get(self, owner: str | None, doc_id: str) -> Document:
        with connection(self.path) as db:
            row = db.execute(METADATA + "WHERE id=? AND (profile_id IS NULL OR profile_id=?)",
                             (doc_id, owner)).fetchone()
        if row is None:
            raise DocumentError("missingDoc", 404)
        return Document(**row)

    def shared_pdf(self, doc_id: str):
        with connection(self.path) as db:
            row = db.execute("""SELECT name, payload FROM knowledge_documents
                WHERE id=? AND profile_id IS NULL AND status='ready'""", (doc_id,)).fetchone()
        if not row:
            raise DocumentError("missingDoc", 404)
        return row

    def stage(self, owner: str | None, name: str, data: bytes, *, replace=False) -> tuple[str, bool]:
        """Only the local import command passes owner=None. Never use a filename as a path."""
        name = validate_file(name, data)
        key = name.casefold()
        cfg = self.settings
        version = f"v1:{cfg.model}:{cfg.size}:{cfg.overlap}:{key.split('.')[-1]}".encode()
        fingerprint = hashlib.sha256(version + b"\0" + data).hexdigest()
        with connection(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("""SELECT id, status, name_key, fingerprint FROM knowledge_documents
                WHERE profile_id IS ? AND (name_key=? OR fingerprint=?) ORDER BY created_at DESC""",
                (owner, key, fingerprint)).fetchall()
            for item in existing:
                if item["status"] != "failed" and item["fingerprint"] == fingerprint:
                    return item["id"], False
                if item["status"] == "indexing" or (item["status"] == "ready" and not replace):
                    raise DocumentError("duplicateName", 409)
            db.execute("""DELETE FROM knowledge_documents WHERE profile_id IS ?
                AND name_key=? AND status='failed'""", (owner, key))
            doc_id = str(uuid4())
            db.execute("""INSERT INTO knowledge_documents
                (id, profile_id, name, name_key, fingerprint, payload, status, model, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'indexing', ?, ?)""",
                (doc_id, owner, name, key, fingerprint, data, cfg.model, datetime.now(timezone.utc).isoformat()))
        return doc_id, True

    def resume(self, executor):
        with connection(self.path) as db:
            for row in db.execute("SELECT id FROM knowledge_documents WHERE status='indexing'"):
                executor.submit(self.index, row["id"])

    def index(self, doc_id: str):
        try:
            self._index(doc_id)
            return
        except DocumentError as exc:
            reason = str(exc)
            log.warning("Document %s could not be indexed (%s)", doc_id, reason)
        except Exception:
            reason = "indexFailed"
            log.exception("Indexing failed for document %s", doc_id)
        with connection(self.path) as db:
            db.execute("""UPDATE knowledge_documents SET status='failed', error=?
                WHERE id=? AND status='indexing'""", (reason, doc_id))

    def _index(self, doc_id):
        with connection(self.path) as db:
            doc = db.execute("SELECT * FROM knowledge_documents WHERE id=? AND status='indexing'",
                             (doc_id,)).fetchone()
        if not doc:
            return
        cfg = self.settings
        if doc["model"] != cfg.model:
            raise DocumentError("reindex")
        chunks = split_pages(extract(doc["name"], doc["payload"]), cfg.size, cfg.overlap)
        if not chunks or len(chunks) > 500:
            raise DocumentError("tooLong")
        batches = []
        for start in range(0, len(chunks), 12):
            batch = embed([chunk.text for chunk in chunks[start:start+12]], cfg)
            if batches and batch.shape[1] != batches[0].shape[1]:
                raise DocumentError("badEmbedding")
            batches.append(batch)
        vectors = np.vstack(batches)
        # FAISS bytes and the exact SQLite chunk IDs are published atomically.
        with connection(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM knowledge_documents WHERE id=? AND status='indexing'",
                              (doc_id,)).fetchone():
                return
            ids = [db.execute("""INSERT INTO knowledge_chunks(document_id, page, content)
                   VALUES (?, ?, ?)""", (doc_id, chunk.page, chunk.text)).lastrowid for chunk in chunks]
            index = faiss.IndexIDMap2(faiss.IndexFlatIP(vectors.shape[1]))
            index.add_with_ids(vectors, np.array(ids, dtype="int64"))
            payload = faiss.serialize_index(index).tobytes()
            db.execute("""DELETE FROM knowledge_documents WHERE profile_id IS ?
                       AND name_key=? AND id<>? AND status='ready'""",
                       (doc["profile_id"], doc["name_key"], doc_id))
            db.execute("""UPDATE knowledge_documents SET vector_index=?, dimension=?,
                       status='ready', error=NULL WHERE id=?""", (payload, index.d, doc_id))

    def delete(self, owner: str, doc_id: str):
        with connection(self.path) as db:
            result = db.execute("DELETE FROM knowledge_documents WHERE profile_id=? AND id=?",
                                (owner, doc_id))
            if not result.rowcount:
                raise DocumentError("missingDoc", 404)
