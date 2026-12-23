# ShopPilot AI

ShopPilot AI is a Streamlit prototype that helps a small Moroccan shop choose a product to promote, see which marketing channels suit it, and draft a one-week organic Instagram campaign with Gemini.

It is a demonstrator, not a production tool. The product analysis runs on a **historical simulation built on the Brazilian Olist dataset (2016-2018)**, not on the shop's own sales. See [Limitations](#limitations).

## What the application does today

1. **Business profile** — name, city, business type, sector, objectives and their importance, budget, weekly time, physical store, customer contact list, language, channels used, target customers. Saved locally in SQLite.
2. **Marketing channel selection** — deterministic, explained ranking of six channels from the profile (no AI call).
3. **Product analysis** — LightGBM projection on the Olist simulation, then the deterministic Strategy Agent ranks the products using the stock, price and Instagram statistics entered by the merchant.
4. **Catalogue and stock** — the merchant enters stock, price (MAD) and Instagram statistics for the analysed products; saved in SQLite.
5. **Instagram campaign** — Gemini drafts a 7-day organic plan (0 MAD), a Reel caption and a Story text, in French or Darija. Python checks refuse unsafe or unconfirmed content before anything is shown.
6. **DM follow-up** — day 7 explains how to count, by hand, the accounts that sent INFO in direct messages. The application does not count them.

## Files

| Path | Role |
|---|---|
| `app.py` | Streamlit page: profile, channels, analysis, catalogue, ranking, recommended product, campaign. |
| `test_gemini.py` | **Production campaign module** despite its name: prompt, Gemini call with retries, Python content checks (`verifier_campagne`). |
| `strategy/models.py` | Typed contracts: business profile, product candidates, scores, strategy result. |
| `strategy/profile.py` | French labels and errors, declared context, JSON serialisation of the profile. |
| `strategy/storage.py` | SQLite persistence (`product_inventory`, `business_profile`). |
| `strategy/inventory.py` | Engagement rate, catalogue validation, saved stock applied to candidates. |
| `strategy/scoring.py` | Explainable multi-criteria product ranking. |
| `strategy/channels.py` | Deterministic marketing channel selection. |
| `strategy/adapters.py` | LightGBM predictions → product candidates (used by the page). |
| `strategy/brief.py` | `CampaignBrief` (Pydantic, strict and frozen) and `build_campaign_brief`: the structured output for the Creative Studio. See `docs/CAMPAIGN_BRIEF.md`. |
| `strategy/forecasting.py` | Forecast contract for a future demand model (Olist, labelled mock, none). Not used by the page yet. |
| `strategy/business_service.py`, `strategy/business_schemas.py` | Part 1 service for the API: profile, channels and catalogue of the week, over the functions above. |
| `api/` | FastAPI: `/api/strategy/*` (see `docs/STRATEGY_API.md`) and `/api/business/*` (see `docs/BUSINESS_API.md`). |
| `olist_simulation/` | Olist simulation: LightGBM model and `predict_week` (folder named `predection model/` in the original project; renamed in the shared repository, content unchanged). Needs the Olist CSV files in `olist_simulation/original data/` (not versioned). |
| `tests/` | Unit, Streamlit page and campaign-safety tests (Gemini and the model are mocked). |
| `test_strategy_real.py` | Manual end-to-end script (real Olist data and model). Not part of the test suite. |

## Run

Python 3.12. From this directory:

```bash
pip install -r requirements.txt
cp .env.example .env        # then set GEMINI_API_KEY in .env (never commit it)
streamlit run app.py
python -m unittest discover -s tests -v
```

The database is `data/shoppilot.db` (excluded from Git). Tests never call Gemini, never load the real model and never touch this database.

## Product analysis (Olist simulation)

- The merchant picks a **simulation week** (16/06/2018 or 23/06/2018). `predict_week()` returns, for each Olist product, the units ordered during the 7 days **before** that date and the LightGBM **projection for the 7 days after** it.
- Only one demo category is analysed: `fashion_bags_accessories`, whatever the business type.
- **Ranking rule:** only products with a positive projection that week become candidates. The page explains this rule and lists the saved catalogue products that are not ranked that week (with their stock), stating that they are neither deleted nor changed. They cannot be recommended that week.
- Labels say « Simulation Olist » / « données Olist ». The Olist reference of the recommended product is shown only under « Détails techniques »; products without a commercial name appear as « Produit sans nom commercial · réf. » followed by the first 8 characters of the reference.
- Prices from Olist are Brazilian reais. They are never shown or sent as MAD prices.

## Current scoring logic

- **Sales objective:** 75% relative predicted demand + 25% recent sales trend. Excluded when no forecast is available.
- **Clear-stock objective:** relative stock quantity among products with known stock. This is only a proxy for stock-clearance opportunity; stock age, margin and storage cost are not currently available.
- **Engagement objective:** engagement rate compared with the shop's median rate (50 = median, 75 = twice the median, 25 = half).
- **Weights:** equal by default and adjustable by the merchant. A criterion missing for every product is excluded and the weights are re-normalized.
- **Incomplete products:** the score on known criteria (`known_criteria_score`) is moved towards 50 in proportion to the missing weight (`data_coverage`). The result, `total_score`, is used for ranking.
- **No comparison possible:** a single product or tied values get 50, not 100.
- **Comparison scales:** calculated from products that can be promoted only. Sold-out products stay visible and are scored on that scale, but never influence the others.
- **Stock-outs:** a confirmed stock of zero makes a product ineligible. `StrategyResult.recommended_product` is `None` when nothing is eligible. Unknown stock (`None`) is different from zero and triggers a warning.
- Scores are **relative to the candidates of the analysed week**: 100 means "best of this list", not "strong demand". The score is a decision-support index, not a probability of sales or conversion.

## Business profile

`BusinessProfile` is the single input describing the shop, for this and future strategy modules.

- Optional fields: `city`, `business_type`, `sector`, `description`, `preferred_language`, `available_channels`, `target_customers`. `None` means "not provided"; `available_channels=()` means "uses no channel".
- `target_customers_basis` is `"assumption"` unless the merchant says the text comes from real customer data.
- None of these fields affects product scores.
- `budget_mad` and `available_minutes` (per week) are the merchant's real limits. The budget is stored but **not used yet** (no budget allocation). Gemini campaigns stay at 0 MAD and never receive the merchant's budget.
- `profile_to_dict()` / `profile_from_dict()` convert it to and from JSON. Invalid values raise `ProfileFieldError`, whose `field` names the value to correct.
- Storage: the `business_profile` table of `data/shoppilot.db`, created at the first save. One profile per database.

## Marketing channel selection

`select_channels(profile)` ranks Instagram, TikTok, Facebook, WhatsApp Business, e-mail and in-store promotion. It reads only the business profile; free text (description, sector, target customers) is never scored.

- **Rounding:** displayed scores are rounded half up, and levels use that displayed number.
- **Explanations:** criteria scoring 100 are favourable points, 50 neutral points (a neutral business type means no assumption was made), 0 limits.
- **Suitability (0-100):** objectives 50% (strong 100, partial 50, weak 0, using the merchant's objective weights), business type 25% (suited 100, neutral 50, less suited 0; excluded when not provided), weekly time 25% (typical need 100, minimum need 50, below minimum 0). A decision-support indicator, not a probability.
- **Channels already used:** shown, never scored.
- **Feasibility:** e-mail needs a customer contact list, in-store promotion a physical store. No = « Non adapté actuellement », not provided = « À vérifier ». The score is then labelled « Adéquation si la condition est remplie », and the first action checks or prepares the condition instead of assuming it.
- **Levels:** Prioritaire (score >= 70, at most 1 / 2 / 3 channels below 60 / 180 / above 180 min per week), Recommandé (>= 50), Secondaire (< 50 or not enough time).
- Compatibility levels and time estimates in `CHANNEL_CATALOGUE` are initial assumptions, not measured data. Weights and thresholds live in `ChannelScoringConfig`.
- Only free (organic) use is assessed. The recommended channels are **not** passed to the campaign, which is Instagram only.

## Campaign safety (Gemini)

**Model and reliability.** `gemini-3.1-flash-lite`, 60 s timeout, up to 4 attempts on temporary errors (500, 502, 503, 504), clear French error messages without the raw error. One click makes one call; a campaign is identified by a fingerprint and is labelled as outdated when its inputs change. Campaigns are kept in the Streamlit session only (lost on page reload).

**What Gemini receives.** Shop name and city; product commercial name (a technical Olist name is replaced by « ce produit »); stock as entered by the merchant; the product's Instagram engagement rate computed from statistics entered by the merchant; objectives as French labels with their importance; the price only when confirmed in MAD; the physical store and customer contact list as « Oui », « Non » or « Non renseigné »; and the profile information that is filled in (business type, sector, description, channels used, target customers labelled as an assumption). Strategy scores, LightGBM forecasts, Olist orders, the simulation date and the product reference are never sent. The product reference is only part of the campaign fingerprint, so a change of product marks the campaign as outdated.

**Instagram-only plan.** The plan contains only Instagram actions: no e-mail, SMS, newsletter or list sending, and no physical action in the shop (window display, till, display stand, fitting, tasting), even when the store or the contact list is « Oui ». With a confirmed store, posts may invite people to visit the shop or be filmed there. Replying to people who write (DM, comments, incoming WhatsApp messages) is allowed. TikTok, Facebook, YouTube, Snapchat, Pinterest and Twitter are refused.

**Python checks (`verifier_campagne()`)** run on the texts shown to the merchant: actions of days 1 to 6, the Reel caption and the Story text. The day 7 action and `suivi_dm` are never displayed (the application shows its own message review) and are not checked. Refused:

- physical shop actions in every case; shop mentions unless the store is « Oui »;
- e-mails and messages to a list or to followers who did not write first;
- paid promotion, with or without an amount;
- sales, order or demand figures, sales forecasts and internal scores;
- availability or « commandez maintenant » claims unless the stock is positive; scarcity and urgency in every case;
- **sales conditions in every case**, because no profile field confirms them: delivery promises (« livraison gratuite », « livraison partout au Maroc », « frais de port offerts », « التوصيل لجميع المدن »), payment methods (« paiement à la livraison », « en 3 fois », « الدفع عند الاستلام ») and exchanges, returns or refunds (« échange possible sous 7 jours », « satisfaite ou remboursée », « التبديل ممكن »);
- invented reviews, testimonials, customer photos or purchases; discounts; prices other than the confirmed one;
- product features unless they appear in the product's commercial name: material and make (leather, handmade, premium product, 100 % + material, guarantee…), **dimensions, size and capacity** (« 30 x 20 cm », « sa taille réelle », « spacieux »), **colours** (« disponible en rose et en noir »), **novelty** (« nouvelle collection », « nouveau sac », « vient d'arriver ») and **durability** (« très résistant », « fait pour durer »). Colours are compared across French, English and Darija: a product named « sac a main black » may be called « sac noir ». « 100 % » and « 100% » are treated alike;
- technical Olist references; repeated or near-identical actions (days 1 to 6).

Only promise forms are matched, not isolated words: « bilan des demandes de livraison », « questions sur la livraison », « retours positifs », « photo en noir et blanc », « fond blanc », « nouveau Reel » or « nouvelle Story » are accepted.

Negations are accepted (« Ne proposez pas… »), but incitation formulas are not negations (« N'hésitez pas », « Ne ratez pas », « N'attendez plus »). In Darija, « ما », « بلا » and « ماشي » are negations only as whole words. Conditional wording and questions are accepted in internal actions, never in customer-facing drafts, and never for physical shop actions, e-mails, list sending or paid promotion.

The prompt states the same rules, so Gemini is asked not to write what the checks refuse.

**After the checks**, the INFO call to action is added to the Reel and Story drafts when missing, unless the product is out of stock. A refused campaign is not saved; the previous one stays, labelled as outdated. A price equal to the product's historical Olist price (Brazilian reais) is treated as unconfirmed; no currency conversion is made.

**These checks are not a guarantee.** They are rules and regular expressions written from known examples. They do not understand the text: wording that is not listed (other phrasings, spelling variants, partial Darija coverage, attached negations such as « ماتنساش ») can pass, and an unusual legitimate sentence can be refused. Every draft must be read by the merchant before publication.

## Campaign brief (output for the Creative Studio)

`build_campaign_brief()` assembles a `CampaignBrief` from existing outputs only: business profile, ranked product, channel selection and the validated campaign. It is serialisable to JSON, independent of Streamlit and Gemini, and versioned (`schema_version` 1.0). Unknown values stay `null`. In v1 the strategic fields (positioning, angle, main message, value proposition, tone, rationale) and the hooks and visual directions are empty and marked `not_generated`, because no component produces them yet. The Streamlit page does not call the builder yet. Contract, field table and rules: [`docs/CAMPAIGN_BRIEF.md`](docs/CAMPAIGN_BRIEF.md); JSON schema and example in `docs/`.

## Demand forecasts

`strategy/forecasting.py` defines the contract used to plug in a demand model, with three providers: the current Olist model, labelled mock values, and no forecast. The Streamlit page still uses `strategy/adapters.py`. The new ML model announced by the team has **not been delivered or integrated**; it needs its own provider once its real output is known.

## Limitations

- **Historical simulation:** forecasts and recent sales come from the Brazilian Olist dataset (2016-2018) for two fixed weeks of 2018. They are not the shop's sales and not a forecast for a Moroccan shop.
- **Catalogue tied to Olist:** products are Olist product identifiers in one demo category; the merchant renames them and adds stock, price and Instagram statistics. A saved product without a positive projection that week is not ranked.
- **Instagram only:** the campaign does not use the other recommended channels.
- **Manual INFO tracking:** the application explains how to count INFO messages but does not record or count them.
- **Rule-based checks:** campaign validation relies on rules and patterns and is not exhaustive (see above).
- **Budget not used:** the marketing budget is stored but no budget allocation exists yet; campaigns stay at 0 MAD.
- **New ML model not integrated.**
- No campaign history; one profile per database; Gemini outputs have only been checked manually on a few real generations.

## Not yet implemented

Generated campaign strategy (angle, message, positioning), brief export in the page, budget allocation, use of recommended channels other than Instagram in campaigns, INFO counting, the new ML model, a merchant catalogue independent of Olist, FastAPI and React.
