# Marketing Copilot (Partie 2)

**Auteur : roumaissaeeljzr-pixel.** Code repris de la branche `feature/chatbot`
(commit `b8861c0`, dossier `chatbot/backend/app/`), qui reste inchangée.

Copilote marketing en français : conversations, historique, réponses d'Ollama (modèle
local `qwen3:4b` par défaut), règles qui refusent les prix, offres et caractéristiques non
prouvés, et recherche documentaire (RAG avec FAISS et `nomic-embed-text`).

## Repris tel quel
`__init__.py`, `services/ollama.py`, `services/commercial.py`, `services/grounding.py`,
`services/retrieval.py`, `services/knowledge.py`, `services/documents.py`,
`services/embeddings.py`, `schemas/copilot.py`, `schemas/knowledge.py`.
Seul un en-tête d'attribution a été ajouté en haut de chaque fichier.

## Adapté pour ShopPilot
- `services/copilot.py` : une ligne d'import ; le profil est construit depuis Ma boutique.
- `schemas/shop_context.py` (nouveau) : profil du Copilot, en lecture seule, construit
  depuis le profil de Ma boutique, avec les noms de champs d'origine. **Le budget n'est
  jamais transmis à Ollama.**
- `database/sqlite.py` : pas de table `business_profiles` (pas de second profil) ; les
  tables du Copilot sont créées dans la base de l'utilisateur.
- `api/copilot.py` : mêmes quatre routes, sans `profile_id` dans l'URL
  (`/api/copilot/conversations…`) ; l'utilisateur vient de la session ShopPilot ; erreurs
  au format ShopPilot (`{status, error: {code, message, field}}`).

## Pas encore intégré (phase suivante, code présent)
Routes de documents (`chatbot/backend/app/api/knowledge.py`), indexation en arrière-plan
(`lifespan` de `chatbot/backend/app/main.py`), base de connaissances dans l'interface.
Non repris : son profil et son onboarding (`api/business.py`, `services/profiles.py`,
`schemas/business.py`), remplacés par Ma boutique.

## Configuration (variables d'origine)
`OLLAMA_BASE_URL` (défaut `http://127.0.0.1:11434`), `OLLAMA_MODEL` (défaut `qwen3:4b`),
`OLLAMA_TIMEOUT_SECONDS` (défaut 240), `OLLAMA_GPU_LAYERS`, `RAG_*`. Elles peuvent aller
dans `backend/.env`.

```powershell
ollama pull qwen3:4b
```
