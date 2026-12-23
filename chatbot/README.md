# Marketing Copilot en français

Ce module autonome réunit FastAPI, React et Ollama. Le formulaire local fournit le profil utilisé par le chat. Le serveur de prévision de l'équipe reste indépendant. Aucun guide, modèle, historique ou index prérempli n'est livré.

## Installation locale sous PowerShell

Ouvrir les terminaux à la racine du dépôt. Utiliser Python 3.14, Node.js 24 et Ollama. Garder les services sur la boucle locale. Le profil sélectionné dans le navigateur ne constitue pas une authentification.

### 1. Modèles

Ouvrir Ollama si nécessaire. Ne pas démarrer une deuxième instance. Télécharger uniquement les modèles manquants.

~~~powershell
ollama list
ollama pull qwen3:4b
ollama pull nomic-embed-text:latest
~~~

Par défaut, le backend utilise http://127.0.0.1:11434. Les variables OLLAMA_BASE_URL, OLLAMA_MODEL et RAG_MODEL permettent de changer ces paramètres pour ce processus.

### 2. FastAPI

~~~powershell
Set-Location chatbot/backend
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~

Pour une installation sans tests, utiliser requirements.txt. Vérifier http://127.0.0.1:8000/api/health.

### 3. React dans un autre terminal

~~~powershell
Set-Location chatbot/frontend
npm ci
npm run dev -- --host localhost --port 5173 --strictPort
~~~

Ouvrir http://localhost:5173, enregistrer un profil de démonstration et ouvrir le Copilote marketing. Garder le même hôte et le même navigateur pour retrouver le profil.

## Recherche documentaire locale (RAG)

Le chat accepte les questions générales dès le démarrage. La bibliothèque est vide et aucune commande d'indexation initiale n'est requise.

1. Dans la base de connaissances du Copilot, ajouter un TXT UTF-8 ou un PDF avec texte sélectionnable dont vous avez le droit d'usage. Aucun OCR. Limite de 5 Mio par fichier.
2. Attendre l'état **Prêt**. Le backend découpe le texte, calcule les vecteurs avec Nomic et indexe les passages avec FAISS. En cas d'échec, vérifier Ollama et la disponibilité du modèle d'embeddings.
3. Pour tester, importer un TXT fictif contenant « Veste ExempleX47. Prix de la veste ExempleX47 : 387 MAD. ». Demander le prix de la veste ExempleX47 et consulter les sources. Les références incluent la page pour les PDF.
4. Après un changement de modèle d'embeddings, réindexer les documents en les important de nouveau avec remplacement.

SQLite conserve profils, messages, documents et index sous chatbot/backend/data/ sur la machine locale. Ne jamais versionner ce dossier. Les références et messages historiques peuvent subsister après le retrait d'un document. Vérifier les conseils commerciaux avant usage.

## Vérifications

Depuis chatbot/backend, la suite unitaire simule les appels Ollama. Le test réel utilise les deux modèles, une base temporaire vide et un document fictif créé en mémoire.

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe -m tests.live_rag
~~~

Depuis chatbot/frontend, lancer npm run lint puis npm run build.
