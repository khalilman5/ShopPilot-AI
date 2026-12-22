# Product scoring — method, rules and limitations

Engine: `strategy/scoring.py` (`rank_products`). It is deterministic: the same inputs
always give the same scores. Python computes every number. An LLM never calculates,
changes or invents a score, a weight or an eligibility.

The score is a **decision-support index from 0 to 100**. It compares the shop's own
products with each other. It is not a probability of sale and not a forecast.

## 1. Criteria and their 0–100 scales

| Criterion | Input | Normalization | Absolute or relative |
|---|---|---|---|
| Demand | `predicted_units_7d` (Olist simulation, LightGBM) | min–max over the eligible products: `100 × (x − min) / (max − min)` | Relative |
| Trend | units sold over the last 7 days vs the 23 days before (Olist history) | `50 + 25 × log2(recent daily rate / previous daily rate)`, bounded to [0, 100]; 50 = stable | Absolute |
| Stock | declared `stock_quantity` | min–max over the eligible products; known 0 → 0 | Relative |
| Engagement | `(likes + comments + shares) / views × 100`, entered by the merchant | `50 + 25 × log2(rate / centre)`, bounded to [0, 100] | Relative to the shop |

### Rules that apply to every criterion

- **Nothing to compare gives 50.** With one product, identical values or all zeros, there
  is no difference to measure, so every product gets the neutral value 50. Before the
  fixes, the engagement criterion could give an artificial 100 in this situation.
- **Missing is not zero.** A missing value stays `None`. A missing forecast from the model
  (NaN) becomes "no forecast", never 0.
- **Invalid values are refused.** NaN, infinity and negative values are rejected when the
  product data is created (`ProductCandidate`). An invalid saved row is ignored and
  reported instead.
- **Out-of-stock products do not distort the scales.** Comparison scales use only the
  products that can be promoted, so an out-of-stock product never changes the scores of the
  others.

### Engagement

The centre is the **median** of the measured rates, which resists one outlier.

When the median is 0 % (half of the products or more at 0 %), the ratio `rate / median` is
undefined. In that case the **mean** of the measured rates is used. It is greater than 0
as soon as the rates differ.

A rate of 0 % gives 0 whenever the centre is positive. The scale only increases: a higher
rate never gets a lower score.

The engine uses no external benchmark: there is no reliable reference for Moroccan shops in
the data.

Test examples:
- 0 %, 5 % and 10 % → 0, 50 and 75;
- 10.3 % alone → 50;
- 0 %, 0 % and 0.1 % → 0, 0 and 89.6.

Before the fix, the last case gave 50, 50 and 100: a measured 0 % was scored like unknown
data, and 0.1 % received the maximum.

## 2. Weights

- **Objectives.** One weight per selected objective. The weights are **equal by default**
  (sliders at 5/5/5, model default 1/1/1), and the merchant can adjust them from 1 to 10.
  They are normalized to sum to 1.
- **Objectives that cannot be evaluated.** An objective that no product can measure (for
  example engagement when no Instagram statistics exist) is left out, and the other weights
  are normalized again (`unavailable_objectives`).
- **Sales signal.** It is `0.75 × demand + 0.25 × trend`. It needs the demand forecast. These
  proportions are a **ShopPilot heuristic, not a calibration**.

## 3. Data coverage and missing values

- **Coverage.** For each product, `data_coverage` is the share of the weighted criteria
  that are measured. `data_status` is `complete`, `partial` or `none`.
- **Missing criteria.** A missing criterion uses the neutral value 50 for its weight:
  `score = coverage × score on known criteria + (1 − coverage) × 50`. A missing value
  therefore neither helps nor harms the product compared with the shop's average.
- **Ties.** With equal scores, the **better-supported product comes first**, then the input
  order. Missing data can no longer win a tie. Before the fix, a product without Instagram
  statistics was ranked ahead of an identical measured product.
- **Visibility.** The merchant sees the status, the coverage and a warning. In the Strategy
  Lab, the "Détail du calcul" panel of each product explains that 50 is used for the
  criteria that are not measured.

**Decision of 22/12/2026: keep the neutral value 50.** A missing value does not mean
poor performance, so products whose statistics are not entered are not penalised. The
reliability of a score is reported **separately** from the score:

| `confidence` | Rule (coverage only) | Shown to the merchant |
|---|---|---|
| `high` | every weighted criterion is measured | "Fiabilité du score : élevée" |
| `medium` | ≥ 67 % of the weight is measured (`LOW_COVERAGE`, the diagnosis' existing heuristic) | "moyenne", with a warning |
| `low` | < 67 % | "faible", with a warning |
| `none` | nothing measured: the score is the neutral 50 | "aucune", with a warning |

The confidence level never changes a score, a weight or the ranking. Because the threshold
is 67 %, two measured criteria out of three (66.7 %) give `low`. That is a consequence of
the existing threshold, which has not been changed.

When the selected product's confidence is not `high`:
- its card says "Produit retenu · à confirmer (fiabilité …)";
- the Strategy Lab shows a warning that the score rests on incomplete data;
- the "Produit recommandé" section shows the reliability as a warning instead of a caption.

### Why a value is missing

`context.missing[].reason` and `contributions[].missing_reason` say why a value is missing.
They are annotations, never inputs of the score.

- **`not_provided`.** The merchant has not entered the value: stock, price or Instagram
  statistics left empty, or a product that is not saved.
- **`unavailable`.** The value cannot be computed: no forecast for the product, or Instagram
  statistics entered with 0 view.
- **`invalid`.** A saved value was refused by the validation and ignored. If a whole row is
  refused, its stock, price and engagement are all `invalid`.

## 4. Numerical breakdown

Each `ProductScore.contributions` entry, copied to `diagnosis.products[].contributions` in
the report, has the fields `criterion`, `objective`, `status` (known or missing),
`normalized_score`, `value_used` (50 when missing), `weight` and
`contribution = weight × value_used`.

The weights sum to 1, and **the sum of the contributions equals the score**. The tests check
this to within 0.01, which is display rounding.

Example from the tests: three objectives with equal weights give
- demand: weight 0.25 (0.75 × 1/3);
- trend: weight 0.0833 (0.25 × 1/3);
- stock: weight 0.3333;
- engagement: weight 0.3333.

## 5. Eligibility (Python only)

- **Known stock 0 means out of stock.** The product has `eligible_for_promotion = False` and
  is never recommended (`recommended_product` considers eligible products only).
- **Unknown stock is not out of stock.** The product stays eligible, with a "vérifier le
  stock" warning. Invalid stock is refused or ignored and reported.
- **When every product is out of stock:**
  - `selected_product_id` is null and `report.promotion_status` is `no_eligible_product`;
  - the product shown (`presented_product_id`) is used **only to follow up the requests
    already received**: the brief is in follow-up mode, the campaign is in `follow_up` mode,
    and there is no call to action;
  - no other product is invented.
- **States.** `promotion_status` is `eligible_product`, `no_eligible_product` or
  `no_products`. It is available in the report, the service, the API and the Strategy Lab
  banner.
- **LLM.** The LLM receives the eligibility of each product as a fact. A text that promotes
  an ineligible product is rejected.

## 6. Data provenance and limitations

- **No real sales.** Demand and trend come from the **Olist simulation (Brazil, 2016–2018)**.
  They are not the sales of a Moroccan shop. Measured performance of the current LightGBM
  model, from the audit: MAE 0.299, R² 0.193, 87 % zero predictions, 71 % under-estimation
  in total. It must not be presented as a forecast for the merchant.
- **The model is not modified.** `olist_simulation/` (named `predection model/` in the original project) is unchanged. Model-specific column
  names stay in `strategy/adapters.py`. `strategy/forecasting.py` defines a provider
  contract (predicted, mock or unavailable, with source, reference date and horizon). The
  pipeline does not use it yet, and that will be done when the new model is integrated.
- **Heuristics.** The constants 50, 25 × log2, 0.75/0.25 and the diagnosis thresholds
  (70/30, 5 units, 0.67) are ShopPilot heuristics, not calibrated values.
