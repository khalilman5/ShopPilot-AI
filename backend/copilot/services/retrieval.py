# Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
# Repris de feature/chatbot (b8861c0), chatbot/backend/app/services/retrieval.py
# Repris tel quel (seul cet en-tête d'attribution est ajouté).
"""FAISS cosine search followed by a bilingual lexical relevance check."""
import re
import unicodedata

import faiss
import numpy as np

from ..database.sqlite import connection
from ..schemas.knowledge import Passage
from .documents import DocumentError
from .embeddings import embed
from .knowledge import Library


STOP = set("""a au aux avec ce ces comment dans de des du en est et etre fait il je la le les leur
l ma me mes mon notre nous on ou par pas pour pourquoi qu que quel quelle quelles quels qui se son
sont sur tu un une vos votre vous ai dois peut peux connaitre donner propose indique dis moi
about and are can do does for from how in is it my of or our should the this to we what when
where which why with would you your small business entreprise activite petite please help merci
montrer comprendre suivre plus sujet avoir faire donne""".split())
ALIASES = {
    "market": "marche", "target": "cible", "objective": "objectif", "goals": "objectif",
    "advertising": "publicitaire", "ad": "publicitaire", "claims": "promesse",
    "claim": "promesse", "verified": "verifier", "verify": "verifier",
    "calculated": "calculer", "calculate": "calculer", "plan": "planifier",
    "planning": "planifier", "social": "sociaux", "media": "reseaux",
    "segmentation": "segmentation", "indicateur": "kpi", "indicateurs": "kpi",
    "kpis": "kpi", "metrics": "kpi", "products": "produit", "product": "produit",
    "price": "prix", "cost": "cout", "campaign": "campagne", "available": "disponible",
    "service": "prestation", "produits": "produit", "services": "prestation",
    "catalog": "catalogue", "shop": "boutique", "tarif": "prix", "tarifs": "prix",
    "local": "local", "reach": "portee", "revenue": "ventes",
}


def normalize(text):
    return unicodedata.normalize("NFKD", text.casefold()).encode("ascii", "ignore").decode()


def terms(text):
    tokens = re.findall(r"[a-z0-9]+", normalize(text))
    return {ALIASES.get(t, t).removesuffix("s") for t in tokens if t not in STOP and len(t) > 1}


def fact_type(question: str) -> str | None:
    q = normalize(question)
    if re.search(r"\b(prix|tarifs?|coute|coutent|prices?|how much (?:is|does|are)|how much(?=[ ?!.]*$)|combien vaut|combien ca coute)\b", q):
        if re.search(r"\b(fixer|choisir|determiner|definir|how to set|how should i set|how much should i spend|how much to spend)\b", q):
            return None
        return "price"
    if re.search(r"\b(promouvoir|promotion|publicite|promote|market|advertise|campagne|campaign)\b", q):
        return None
    if re.search(r"\b(catalogue|catalog|menu|produits?|products?|prestations?|services?|stocks?|articles?)\b", q) and (
        re.search(r"\b(disponibles?|available|vend|vendons|propose|offre|sell|offer|liste|list|nos|mes|my|our|quels?|quelles?|what|which|dans|stock)\b", q)
        or len(q.split()) < 4
    ):
        return "catalogue"
    return None


def search(library: Library, owner: str, question: str) -> list[Passage]:
    cfg = library.settings
    intent = fact_type(question)
    normalized = normalize(question).strip(" ?!.")
    if normalized in {"salut", "bonjour", "hello", "hi", "merci", "thanks", "thank you", "bonsoir"}:
        return []
    wanted = terms(question)
    codes = {term for term in wanted if re.search("[a-z]", term) and re.search("[0-9]", term)}
    if not wanted and not intent:
        return []
    scope = "profile_id=?" if intent else "(profile_id IS NULL OR profile_id=?)"
    with connection(library.path) as db:
        docs = db.execute(f"""SELECT id, profile_id, name, dimension, model
            FROM knowledge_documents WHERE status='ready' AND {scope}""", (owner,)).fetchall()
    if not docs:
        return []
    query = embed([question[:1400]], cfg, query=True)
    hits = []
    faiss.omp_set_num_threads(1)
    with connection(library.path) as db:
        for doc in docs:
            if doc["model"] != cfg.model or doc["dimension"] != query.shape[1]:
                raise DocumentError("reindex", 503)
            row = db.execute(f"""SELECT vector_index FROM knowledge_documents
                WHERE id=? AND status='ready' AND {scope}""", (doc["id"], owner)).fetchone()
            if not row:
                continue
            try:
                index = faiss.deserialize_index(np.frombuffer(row[0], dtype="uint8"))
                scores, ids = index.search(query, min(index.ntotal, max(16, cfg.top_k)))
            except RuntimeError as exc:
                raise DocumentError("reindex", 503) from exc
            for similarity, chunk_id in zip(scores[0], ids[0]):
                chunk = db.execute("SELECT page, content FROM knowledge_chunks WHERE id=? AND document_id=?",
                                   (int(chunk_id), doc["id"])).fetchone()
                if not chunk:
                    continue
                content = chunk["content"]
                tokens = terms(content)
                if intent and codes and not codes.intersection(tokens):
                    continue
                matches = wanted & tokens
                coverage = len(matches) / max(1, len(wanted))
                # A single generic marketing word cannot establish relevance.
                specific = matches - {"marketing", "campagne", "digital", "objectif", "local"}
                distinctive = any(len(t) >= 4 and any(ch.isdigit() for ch in t) for t in matches)
                if intent == "price" and not re.search(r"\d", content):
                    continue
                if intent == "catalogue" and doc["profile_id"] and re.search(
                    r"\b(catalogue|catalog|menu|produits?|products?|services?|prestations?)\b",
                    normalize(doc["name"] + " " + content)
                ):
                    specific.add("catalogue")
                    coverage = max(coverage, .45)
                if not specific and not (coverage >= .6 and len(matches) >= 2):
                    if similarity < .72:
                        continue
                if similarity < cfg.threshold and not distinctive:
                    continue
                score = float(similarity) + .30 * coverage + .10 * distinctive
                hits.append(Passage(
                    document_id=doc["id"], name=doc["name"], page=chunk["page"],
                    scope="private" if doc["profile_id"] else "shared", chunk_id=int(chunk_id),
                    text=content, score=score,
                ))
    hits.sort(key=lambda item: item.score, reverse=True)
    if not hits:
        return []
    # Prefer one passage from each relevant collection before filling remaining slots.
    eligible = [hit for hit in hits if hit.score >= hits[0].score - .14]
    other = next((h for h in eligible if h.scope != eligible[0].scope), None)
    if other:
        eligible.remove(other)
        eligible.insert(1, other)
    chosen, remaining = [], cfg.context
    for hit in eligible:
        if len(hit.text) <= remaining:
            chosen.append(hit)
            remaining -= len(hit.text)
        if len(chosen) == cfg.top_k:
            break
    return chosen
