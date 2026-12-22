# CampaignBrief — contrat de sortie du Strategy Agent (Partie 3) · v1.0

Ce document décrit ce que la Partie 3 (Strategy Lab) fournit au Creative Studio (Partie 4). Le brief reprend uniquement ce que ShopPilot a déjà calculé ou généré : il n'invente aucune valeur et ne remplace jamais une valeur inconnue par zéro.

- Code : `strategy/brief.py` (`CampaignBrief`, `build_campaign_brief`).
- Schéma JSON généré : [`campaign_brief.schema.json`](campaign_brief.schema.json).
- Exemple réaliste : [`campaign_brief.example.json`](campaign_brief.example.json).
- Les deux fichiers sont vérifiés par `tests/test_campaign_brief.py` : un changement du contrat qui n'est pas reporté ici fait échouer les tests.

## Lire un brief

```python
from strategy.brief import CampaignBrief

brief = CampaignBrief.from_json(texte_json)   # ou CampaignBrief.from_dict(json.loads(texte_json))
```

La validation est stricte : un champ inconnu, un type incorrect, un `brief_id` qui ne correspond pas au contenu ou une incohérence (stock, planning, statut) sont refusés. Les modèles sont figés.

## Règles à respecter dans la Partie 4

1. **`null` signifie « inconnu » ou « non produit ».** Ne pas le compléter. Un stock `null` n'est pas un stock nul ; un prix `null` signifie qu'aucun prix ne doit apparaître.
2. **Les champs stratégiques sont vides en v1** (`strategy.status = "not_generated"`) : positionnement, angle, message principal, proposition de valeur, ton et justification. Aucun composant ne les produit encore. Ne pas les présenter comme une décision du Strategy Agent.
3. **Seul Instagram a du contenu.** Un canal `recommended_not_generated` est une recommandation pour plus tard, sans contenu fourni.
4. **`constraints.prohibited_claims`** liste les affirmations refusées par le validateur de campagne (`verifier_campagne`). Tout nouveau texte produit par la Partie 4 doit les respecter.
5. **Caractéristiques du produit :** seules celles qui figurent dans `product.commercial_name` peuvent être citées (`allowed_feature_source = "product_name_only"`).
6. **Indicateurs `olist_simulation`** : simulation historique brésilienne de 2018. Ils servent à comprendre le choix, jamais à être cités dans un contenu.
7. **`product.product_id`** est un identifiant technique, à ne jamais afficher.

## Statuts

| `status` | Signification | `content` | `schedule` |
|---|---|---|---|
| `complete` | Campagne générée et validée pour un produit promouvable | Reel et Story | 7 jours |
| `follow_up_only` | Tous les produits analysés sont en rupture : plan de suivi des demandes, sans publication | vide | 7 jours |
| `strategy_only` | Analyse sans campagne générée | vide | `null` |

## Champs

Légende : **O** obligatoire, **F** facultatif (`null` possible). Nature : *factuel* (saisi ou confirmé), *calculé* (code déterministe), *généré* (Gemini, vérifié par Python).

| Champ | | Type | Source | Nature |
|---|---|---|---|---|
| `schema_version` | O | `"1.0"` | constante | — |
| `brief_id` | O | SHA256 (64 hex) du contenu, hors `brief_id` et `generated_at` | constructeur | calculé |
| `generated_at` | O | date ISO 8601 avec fuseau | appelant | — |
| `language` | O | `fr` \| `ary` | langue de la campagne | factuel |
| `status` | O | voir ci-dessus | constructeur | calculé |
| `data_context.demand_source` | O | `olist_simulation` | application | factuel |
| `data_context.simulation_week` | O | `AAAA-MM-JJ` | semaine choisie | factuel |
| `business.name`, `weekly_minutes` | O | texte, entier ≥ 0 | `BusinessProfile` | factuel |
| `business.business_type`, `sector`, `city`, `description` | F | texte | `BusinessProfile` | factuel |
| `business.target_audience` | F | `{text, basis}`, `basis` = `assumption` \| `customer_data` | `BusinessProfile` | factuel |
| `business.objectives` | O | liste `{id, label, weight}`, poids normalisés, du plus important au moins important | profil | factuel |
| `business.marketing_budget_mad` | O | nombre ≥ 0 | budget déclaré, **non utilisé** | factuel |
| `business.has_physical_store`, `has_customer_contacts` | F | booléen | profil | factuel |
| `business.channels_used` | F | liste ; `[]` = aucun canal, `null` = non renseigné | profil | factuel |
| `product.product_id` | O | texte | catalogue | factuel |
| `product.commercial_name` | F | texte | catalogue (même règle que `nom_commercial`) | factuel |
| `product.eligible_for_promotion` | O | booléen | `ProductScore` | calculé |
| `product.stock_state`, `stock_quantity` | O, F | `unknown` \| `out_of_stock` \| `in_stock`, entier ≥ 0 | stock enregistré | factuel |
| `product.price` | F | `{amount, currency: "MAD"}`, uniquement s'il est confirmé | `prix_confirme_mad` | factuel |
| `product.selection_reasons`, `warnings` | O | listes de textes | `ProductScore` | calculé |
| `product.indicators` | O | `{nom: {value, unit, source, note}}` | `ProductScore`, `ProductCandidate` | calculé / simulation |
| `strategy.primary_objective` | O | identifiant d'objectif | objectif au poids le plus élevé | calculé |
| `strategy.positioning`, `campaign_angle`, `main_message`, `value_proposition`, `tone`, `rationale` | F | texte, **`null` en v1** | — | généré (futur) |
| `strategy.status` | O | `not_generated` en v1 | constructeur | — |
| `channels[]` | O | `{channel_id, name, level, level_label, suitability_score, feasibility, feasibility_detail, reasons, limitations, weekly_minutes_estimate, first_action, role}` | `select_channels` | calculé (hypothèses) |
| `channels[].role` | O | `executed` (Instagram) \| `recommended_not_generated` \| `not_suitable` | constructeur | calculé |
| `content[]` | O | `{content_id, platform, format, day, caption, call_to_action, hook, visual_direction, target_audience, objective}` | `Campagne` | généré et vérifié |
| `content[].call_to_action` | F | `{kind: "dm_keyword", keyword: "INFO"}` si la légende contient INFO | légende | calculé |
| `content[].hook`, `visual_direction`, `target_audience`, `objective` | F | **`null` en v1** | — | — |
| `schedule.items[]` | O | 7 × `{day, channel: "instagram", format: reel \| story \| other, action, objective (null en v1), estimated_minutes, cost_mad}` | `Campagne.plan` | généré et vérifié |
| `schedule.total_minutes`, `max_minutes`, `total_cost_mad` | O | totaux contrôlés | plan, profil | calculé |
| `constraints.campaign_budget_mad` | O | 0 : campagne organique | application | factuel |
| `constraints.allowed_feature_source` | O | `product_name_only` | règle du validateur | factuel |
| `constraints.prohibited_claims` | O | liste `{id, description}` | catégories de `verifier_campagne` | factuel |
| `constraints.stock_limitation` | F | texte | stock | calculé |
| `constraints.missing_information`, `assumptions` | O | listes de textes | profil, analyse, catalogue | calculé |
| `validation` | F | `{checked_by: "verifier_campagne", checks_passed}` ; `null` sans campagne | `generer_campagne` | calculé |

## Construire un brief (Partie 3)

```python
from strategy.brief import build_campaign_brief

brief = build_campaign_brief(
    profile=profil, strategy=strategie, product_score=meilleur, candidate=candidat_recommande,
    channels=select_channels(profil), simulation_week=date, language="fr",
    price_mad=prix_mad,          # déjà confirmé par prix_confirme_mad, sinon None
    campaign=campagne,           # résultat validé de generer_campagne, ou None
)
texte = brief.to_json(indent=2)
```

Le constructeur ne prend aucune décision : il refuse un produit absent du classement ou des données incohérentes. L'application Streamlit ne l'appelle pas encore (pas de bouton d'export en v1).

## Évolutions prévues (non implémentées)

- Remplir `strategy.*`, `content[].hook`, `visual_direction` et `objective` avec Gemini. Cela demande d'étendre le prompt **et** le validateur à ces champs ; c'est une étape séparée, à approuver.
- Champs de prévision, d'explication et de stock du module ML de la Partie 5, après intégration. Ils seront ajoutés comme champs facultatifs, avec une nouvelle `schema_version`.
- Export depuis l'interface Streamlit.
