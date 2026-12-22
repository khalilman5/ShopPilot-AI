# Weekly forecasts for new merchants

This experiment tests whether a model trained on eight M5 stores can predict sales at two other stores. Each test store supplies its own recent sales at forecast time. This measures transfer to an unseen store with history. It does not measure demand for a new product with no history, or establish performance in Morocco.

## Forecast from daily sales

Use Python 3.11 from this directory. The saved first-run model is ready to use. The included example uses 12 real products from CA_1, a store excluded from this model's training. Choose a new output filename for each run.

```powershell
py -3.11 merchant.py results/portable/example_m5_history.csv --start 2016-05-23 --out results/portable/replay.csv
```

For a merchant's data, copy `merchant_template.csv` and fill it with one row per store, product and day for the 84 days immediately before a Monday. Supply the filename, that Monday's date and a new output path. The command ignores dates outside this window. Include only products with complete histories. Missing observations and duplicate dates cause a validation error. Record zero for genuinely observed zero sales.

| Field | Meaning |
|---|---|
| store_id | Stable store code used to group observations |
| item_id | Stable product code within the store |
| date | Calendar day in YYYY-MM-DD format |
| units | Nonnegative units sold that day |
| price | Optional selling price in a consistent currency such as MAD. Friday values give a weekly snapshot. Leave unknown prices empty. |
| region_id | Optional merchant-provided جهة name or code. Use one per store. The label is copied to forecasts for reporting. |

The output gives expected sales over the seven days beginning on `week_start`. It estimates sales in units. It does not calculate a replenishment quantity. To compare three regions, group the output by region_id and week_start and sum expected_units. No state, preselected region names, product category or exchange rate is required.

## Reproduce the experiment

With the same archive and dependencies as the original benchmark, run the following commands. The new model and reports are under `results/portable/`. Running the original benchmark is needed for its separate tests on a fresh checkout.

```powershell
py -3.11 portable.py
py -3.11 -m unittest -v test_portable
```

Each fit uses 1,268,384 item-store weeks over 52 training weeks ending May 22, 2016. The five runs pair the first five sorted store codes with the last five in order. Each store is evaluated once, using four rolling weekly starts from May 23 to June 13, 2016. The model stays fixed while each new week of observed history becomes available. All sales and price features come from the same item in the same store. Price ratios use only completed weeks. The model sees no direct identifiers, region, absolute price, SNAP indicators or events.

| Run | Excluded stores | MAE | WAPE | R² |
|---|---|---:|---:|---:|
| 1 | CA_1, TX_2 | 3.612 | 35.36% | 0.891 |
| 2 | CA_2, TX_3 | 3.672 | 35.33% | 0.869 |
| 3 | CA_3, WI_1 | 4.042 | 34.73% | 0.855 |
| 4 | CA_4, WI_2 | 3.477 | 37.47% | 0.840 |
| 5 | TX_1, WI_3 | 3.263 | 36.83% | 0.890 |

Across 121,960 predictions, pooled MAE was 3.613 units, WAPE 35.85%, RMSE 8.522 units, R² 0.869 and bias −1.13%. The four-week mean had MAE 3.894 and WAPE 38.64%. WAPE divides the sum of absolute errors by total observed units. Bias allows overestimates and underestimates to cancel.

See `splits.json` for model inputs and assignments, `metrics.csv` for breakdowns and `predictions.csv` for individual results in `results/portable/`. Each model file belongs to one run. The merchant command uses model_1.txt, the prespecified first split. Pooled results combine predictions from the five held-out runs.

All stores belong to the same US retailer and share the catalog. The four evaluation weeks have been used in earlier experiments. Validate against later real sales for each Moroccan region, including holidays, price changes and stockouts, before relying on forecasts for buying decisions.

## Explain a forecast locally

Add `--explain` to include a short explanation and machine-readable evidence with every forecast. The standard CSV stays unchanged when you omit the flag. The example output is in `results/portable/explained_m5.csv`. Choose a fresh filename when running the command.

```powershell
py -3.11 merchant.py results/portable/example_m5_history.csv --start 2016-05-23 --explain --out results/portable/explanation_replay.csv
```

In Python, call `forecast(history, start, explain_predictions=True)` from `merchant.py`, with a DataFrame and a Monday pandas Timestamp. No additional package or web service is required.

| Output | Meaning |
|---|---|
| expected_units | The unrounded forecast for the next seven days |
| reference_units | The exponential of the model's reference log score. This is a shared model reference and can differ from average historical sales. |
| explanation | Up to three strongest signals by absolute log contribution, with their observed values and directions |
| contributions_json | All features sorted by absolute contribution. Each entry contains feature, value, log_contribution and multiplier. A missing feature value is JSON null. |

[LightGBM's native contributions](https://lightgbm.readthedocs.io/en/stable/pythonapi/lightgbm.Booster.html#lightgbm.Booster.predict) supply TreeSHAP values for each prediction. For this Poisson model, contributions add on the log scale. The code verifies that exponentiating the reference log score plus all contributions recovers the expected units. Equivalently, multiply reference_units by every multiplier. Do not add multipliers or interpret log contributions as extra units.

These signals describe how the model arrived at its estimate. Correlated features, such as last week and the four-week average, can share attribution. They cannot establish why shoppers bought a product or how a future discount would change sales. An explanation also does not measure confidence.

## Proposed inventory recommendations

Keep inventory calculations in local code. Treat the forecast and the explanation as separate outputs. Use the forecast for the calculation. Use the explanation to help a merchant review the decision.

For a weekly review with immediate delivery, use the seven-day forecast plus the merchant's safety stock target, subtract available inventory and confirmed receipts available at the start, then round a positive shortfall up to the order pack size. Account for existing reservations only once. With nonzero supplier lead time, forecast demand through lead time plus the review interval and check dated deliveries for gaps before the new order arrives. A seven-day forecast alone cannot cover a longer interval.

The current sales CSV has no inventory position, confirmed deliveries, lead times or safety stock policy. Until those are supplied, show the forecast and its drivers without inventing a purchase quantity. A language model can optionally translate or phrase approved results. Keep quantities and calculations fixed in the application.
