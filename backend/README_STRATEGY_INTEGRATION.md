# ShopPilot AI — installation et état de l'intégration

Ce document décrit comment lancer le projet et ce qui est réellement connecté
aujourd'hui. La documentation technique détaillée (scores, canaux, sécurité des
campagnes) se trouve dans `README.md`.

## Sécurité
Le fichier `.env` n'est jamais versionné (voir `.gitignore`). Copie `.env.example`
en `.env` à la racine, puis ajoute ta propre clé `GEMINI_API_KEY`.
Ne partage jamais cette clé et ne la place jamais dans le code.

## Lancer le projet
1. Ouvre le dossier `ShopPilot-AI` dans VS Code.
2. Active l'environnement virtuel (Python 3.12), par exemple `.venv-fix`.
3. Installe les dépendances : `pip install -r requirements.txt`.
4. Lance l'application : `streamlit run app.py`.
5. Lance les tests depuis la racine : `python -m unittest discover -s tests -v`.
   Les tests n'appellent jamais Gemini, ne chargent pas le vrai modèle et ne
   modifient pas `data/shoppilot.db`.

`test_strategy_real.py` est un script manuel de bout en bout (vraies données
Olist et vrai modèle) ; il ne fait pas partie de la suite de tests.

## Ce qui est connecté aujourd'hui
- **Profil de la boutique** (`strategy/models.py`, `strategy/profile.py`) :
  saisi dans Streamlit, validé et enregistré dans la table `business_profile`.
- **Sélection des canaux marketing** (`strategy/channels.py`) : classement
  déterministe et expliqué de six canaux, sans appel à Gemini.
- **Analyse des produits** : `predict_week()` (modèle LightGBM existant, dossier
  `olist_simulation/`) → `strategy/adapters.py` → `strategy/scoring.py`.
- **Catalogue et stock** (`strategy/inventory.py`, `strategy/storage.py`) :
  stock, prix en MAD et statistiques Instagram saisis par le commerçant, enregistrés
  dans la table `product_inventory`.
- **Campagne Instagram** (`test_gemini.py`, module de production malgré son nom) :
  Gemini rédige un plan organique de 7 jours à 0 MAD ; des contrôles Python
  refusent les contenus non confirmés avant affichage.

## Données Olist
Les données Olist sont des données historiques d'une marketplace brésilienne
(2016-2018). Elles servent ici de **simulation** : les deux semaines analysables
datent de 2018, une seule catégorie de démonstration est utilisée
(`fashion_bags_accessories`) et les prix Olist sont en réais. Elles ne représentent
ni les ventes réelles d'une boutique marocaine, ni une prévision pour celle-ci.
L'interface l'indique (« Simulation Olist », « données Olist »).

Le stock, le prix en MAD et les statistiques Instagram doivent être fournis par le
commerçant ; ils ne sont jamais inventés.

## Limites actuelles
- Simulation historique Olist de 2018, pas de données de vente de la boutique.
- Catalogue lié aux identifiants Olist : un produit enregistré sans vente prévue
  dans la simulation pour la semaine analysée n'est pas classé (il est signalé,
  ni supprimé ni modifié).
- Campagne Instagram uniquement : les autres canaux recommandés ne sont pas utilisés.
- Suivi INFO manuel : l'application explique comment compter les messages INFO,
  mais ne les enregistre pas et ne les compte pas.
- Validation des campagnes par règles et motifs : utile mais non exhaustive ;
  chaque brouillon doit être relu avant publication.
- Budget marketing enregistré mais pas encore utilisé (pas de répartition du budget).
- Nouveau modèle ML de l'équipe non livré et non intégré.
- Campagnes conservées seulement pendant la session Streamlit.

## Prochaines étapes (non commencées)
1. Répartition du budget marketing.
2. Intégration du nouveau modèle ML via `strategy/forecasting.py`, après inspection
   de ses sorties réelles et validation d'un plan d'intégration.
3. Catalogue du commerçant indépendant d'Olist.
4. API FastAPI et interface React.

## Notes
- Dans le dépôt partagé, le dossier de prédiction Olist s'appelle `olist_simulation/` (nom d'origine : `predection model/`, contenu inchangé) ; il est distinct du dossier `predection model/` de Khalil (Partie 5).
- La base `data/shoppilot.db` et les sauvegardes `backups/` restent locales.
