# Creative Studio

Ouvrir `/app/creative` dans l’interface React et utiliser la même API FastAPI que les autres modules. Vite transmet `/api` au backend sur le port configuré dans `frontend/vite.config.ts`. L’authentification doit être active (`SHOPPILOT_AUTH=1`) ; se connecter avec un compte et enregistrer un profil dans **Ma boutique**. Les routes `/api/creative` déterminent le profil et le catalogue depuis la session du compte.

## Services locaux

- **Ollama et Qwen3:4b** : installer et démarrer Ollama, puis exécuter `ollama pull qwen3:4b`. Creative Studio reprend `OLLAMA_BASE_URL` (défaut `http://127.0.0.1:11434`), `OLLAMA_MODEL` (défaut `qwen3:4b`) et `OLLAMA_TIMEOUT_SECONDS` définis pour Marketing Copilot. Les annonces passent les validations de schéma et de contenu avant ClaimGuard.
- **ClaimGuard SetFit V2** : installer Python 3.12 dans un environnement local isolé, puis installer `backend/requirements-claimguard.txt`. Dans le `backend/.env` local, définir `CLAIMGUARD_PYTHON` comme chemin vers cet interpréteur et `CLAIMGUARD_MODEL_DIR` comme chemin vers le dossier local `setfit_v2_final` (encodeur et tête de classification). Sans variables, le service cherche `backend/claim_runtime/.venv` et `backend/data/nlp/artifacts/setfit_v2_final`. L’inférence est hors ligne. Les poids et l’environnement ne sont pas versionnés. Une analyse indisponible ou incertaine bloque l’approbation ; la validation humaine reste obligatoire.
- **ComfyUI et RealVisXL** : installer ComfyUI séparément et le démarrer sur `http://127.0.0.1:8188`. Placer `RealVisXL_V5.0_fp16.safetensors` dans le répertoire local des checkpoints de ComfyUI. Le workflow `backend/creative/workflow.json` attend les nœuds standards ainsi que `SaveImageAdvanced`. Seul le JSON du workflow est versionné ; les checkpoints sont exclus.
- **Composition Canvas** : les textes, le logo et la mise en page sont assemblés dans le navigateur après génération de l’image. Relire et vérifier le résultat avant téléchargement.

## Configuration et données

Copier `backend/.env.example` vers `backend/.env`, puis y configurer localement `GEMINI_API_KEY` si Gemini est utilisé par Strategy Lab. La valeur d’exemple est vide ; ne jamais versionner le fichier `.env`. Creative Studio utilise Ollama pour les brouillons.

Strategy Lab nécessite localement les fichiers Olist `olist_orders_dataset.csv`, `olist_order_items_dataset.csv`, `olist_products_dataset.csv` et `product_category_name_translation.csv` sous `backend/olist_simulation/original data/`. Cette simulation historique n’est pas une donnée de boutique. Les CSV locaux sont ignorés par Git et ne doivent pas être ajoutés au dépôt.

## Lancement et vérification

Depuis `backend/`, avec les dépendances de `requirements.txt` et `requirements-api.txt` installées dans Python 3.12 :

```powershell
$env:SHOPPILOT_AUTH = "1"
python -m uvicorn api.main:create_app --factory --host 127.0.0.1 --port 8000
```

Dans un second terminal, depuis `frontend/` :

```powershell
npm ci
npm run dev
```

Ouvrir l’URL affichée par Vite (par défaut `http://127.0.0.1:5173`), se connecter, enregistrer le profil et aller sur `/app/creative`.

Les tests backend Creative sont inclus dans `python -m unittest discover -s tests -v`. Les tests frontend sont inclus dans `npm run test`, et `npm run build` vérifie le bundle. Le scénario Playwright facultatif est `npm run test:e2e -- creative.spec.ts` et demande Chromium. Ces tests unitaires utilisent des services IA simulés ; ils ne vérifient pas la présence des modèles locaux.

## Limites

La génération d’annonces exige Ollama et Qwen3:4b. ClaimGuard exige son environnement et ses fichiers de modèle locaux. La génération d’images exige ComfyUI, le checkpoint RealVisXL et du matériel adapté. Les sorties peuvent être refusées par les validations ; aucune validation automatique ne remplace la relecture et l’approbation humaines. Les autorisations de revue et les images temporaires sont en mémoire et sont invalidées au redémarrage du backend. Aucun entraînement ni optimisation de modèle n’est effectué par cette intégration.
