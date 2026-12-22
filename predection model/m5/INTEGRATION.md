# ShopPilot AI model handoff

**Start in parallel with the demo.** Run the isolated smoke check below before changing any existing routes, schemas or model files. The demo can continue to use the current service while the team compares responses. The portable model requires 84 days of daily sales. A single record containing 7-, 30- and 90-day totals cannot reconstruct those dates.

## First run on Windows

Extract the ZIP, open PowerShell inside the extracted `m5` folder, and use Python 3.11. No training, server, API key or Ollama installation is needed for the first check.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe check_integration.py
```

The check compares 12 real M5 forecasts with saved references, verifies all 17 SHAP factors, calls the HTTP handlers in memory and tests three inventory scenarios. On macOS/Linux use `python3.11 -m venv .venv` and `.venv/bin/python` instead. The supplied Windows dependency snapshot is in `requirements-win311.lock`.

For the dashboard run `.\.venv\Scripts\python.exe app.py --open`. It binds to 127.0.0.1 on port 5187. Run this as a separate local process for the trial. Use server-to-server requests for a frontend on another origin. The local app rejects cross-site POST requests and is not a public deployment.

## Which files matter

| Path | Role |
|---|---|
| `results/portable/model_1.txt` | Active Poisson LightGBM model, loaded as a native Booster. Keep its relative path. |
| `merchant.py` | CSV reader, daily alignment, price snapshots, forecast function and CLI |
| `portable.py` | Feature builder, eight-store training and held-out store tests |
| `benchmark.py` | Shared paths, data loading and original US benchmark. Keep this import dependency even for inference. |
| `explain.py` | Per-row SHAP contributions and plain-language explanations |
| `app.py`, `web/` | Local Flask API, inventory logic and dashboard |
| `advisor.py` | Local Ollama client, language choices, response validation and fallback |
| `results/portable/example_m5_history.csv` | 84 days for each of 12 products at store CA_1 |
| `results/portable/example_m5_forecast.csv`, `explained_m5.csv` | Reference outputs without and with SHAP |
| `examples/` | One complete request and response per integration step |
| `raw/m5.zip` | Training data in the full archive. Forecasts do not read it. |

The full archive includes models 2–5 for the other evaluation splits and `results/model.txt` for the older M5 benchmark. Leave these out of the serving path. The smaller demo archive includes the active model and examples only. Run `py -3.11 -m unittest -v` in the full archive for the full suite. The demo archive supports `check_integration.py` and the advisor and explanation tests.

## Daily input

Use a UTF-8 CSV. The forecast starts on a Monday, supplied separately as YYYY-MM-DD. For each store and item, send one record for every day in the previous 84 calendar days through Sunday inclusive. Rows outside that window are ignored. Check the returned keys against the requested set because a pair entirely outside the window will be absent. Never substitute zero for unknown sales.

| Column | Required | Meaning |
|---|---|---|
| store_id | Yes | Stable text identifier, preserving leading zeros |
| item_id | Yes | Stable text identifier within the store |
| date | Yes | Local calendar date in YYYY-MM-DD format |
| units | Yes | Finite nonnegative quantity sold that day. Explicit zeros are valid. |
| price | No | Positive selling price in a consistent currency, or blank. The latest eight Friday observations feed relative price features. |
| region_id | No | At most one nonempty label per store. Returned for grouping only. |

First two rows of a single real series are shown below. Use the complete CSV for inference.

```csv
store_id,item_id,date,units,price
CA_1,HOBBIES_1_004,2016-02-29,0,4.64
CA_1,HOBBIES_1_004,2016-03-01,0,4.64
```

## Forecast interface

For a Python worker, run from this folder. Keep these modules together because they use sibling imports.

```python
import pandas as pd
from merchant import forecast

history = pd.read_csv("results/portable/example_m5_history.csv",
                      dtype={"store_id": str, "item_id": str, "region_id": str})
rows = forecast(history, pd.Timestamp("2016-05-23"), explain_predictions=True)
print(rows.to_json(orient="records", force_ascii=False))
```

The default function returns a DataFrame with one row per store and item, with keys `store_id`, `item_id`, optional `region_id`, `week_start` and numeric `expected_units`. The output is a seven-day total, Monday through Sunday. Match rows by keys, not position. Retain fractional units until the inventory calculation. Enabling explanations adds `reference_units`, `explanation` and `contributions_json`, a JSON string containing all 17 factors.

The CLI accepts the same input. Choose a fresh output path on each run.

```powershell
.\.venv\Scripts\python.exe merchant.py results/portable/example_m5_history.csv --start 2016-05-23 --explain --out my_forecast.csv
```

## HTTP interface

With the dashboard running, the following commands replay the exact JSON requests. Use JSON bodies, not multipart uploads. The included response files show the complete fields.

```powershell
$base = 'http://127.0.0.1:5187/api'
Invoke-RestMethod -Method Post -Uri "$base/upload" -ContentType 'application/json' -InFile examples/upload.request.json
Invoke-RestMethod -Method Post -Uri "$base/plan" -ContentType 'application/json' -InFile examples/plan.request.json
Invoke-RestMethod -Method Post -Uri "$base/recommend" -ContentType 'application/json' -InFile examples/recommend.request.json
```

1. **POST /api/upload** accepts `csv` as a string including its header and `start` as the Monday date. Supply the date explicitly. If omitted, the service selects the Monday after the latest complete Sunday. The entire JSON request is limited to 12 MiB and the history window to 2,000 store-item pairs. The result is an array. Each object contains `store_id`, `item_id`, `region_id` (nullable), `week_start`, `expected_units`, `reference_units`, `explanation`, `daily` and `prices` (84 values each, oldest first), and `drivers` (17 objects with feature, value, log_contribution and multiplier). The server includes the uploaded history, so only forward fields your application needs. The reference times all multipliers reproduces the forecast.
2. **POST /api/plan** accepts `expected` from expected_units, `stock` excluding reservations, confirmed `incoming` available at opening, `safety` in units and `pack` in units per pack. All except expected must be nonnegative integers with pack at least one. Returns `quantity`, `packs`, `available` and `remaining`. Quantity is the nonnegative shortfall rounded up to full packs. Remaining is expected stock after the order and forecast sales. Assume immediate replenishment and a weekly review. No purchase is submitted.
3. **POST /api/recommend** accepts the same numeric fields, optional `language` (en, fr, ar or ary) and optional `recent` (four weekly unit totals from oldest to newest). Read the numeric result from `plan`. On success expect `source=ollama`, `model`, `priority`, `advice` and `wording`. On an unavailable, busy or invalid LLM response expect HTTP 200 with `source=fallback`, `message` and the unchanged `plan`. Keep this optional request off the critical forecast path. Handle validation errors as HTTP 400 and oversized requests as 413.

### Optional local LLM

Install Ollama separately and run `ollama pull qwen2.5:7b` once. The 4.7 GB language weights and runtime are external to both ZIPs. Use `check_integration.py --llm` to verify the real local API. On request, the advisor tries to start an installed Ollama service on 127.0.0.1:11434 if needed. Qwen prioritizes a check and generates advice in English, French or Arabic. For Darija it chooses an action with fixed local wording. Text can vary. The order quantity is computed by Python.

## Demo decision

- Confirm the existing application can export 84 consecutive daily sales for each store and item and map the store/product IDs. An older aggregate-only interface needs a daily history adapter. Never load a native model text file with a joblib loader.
- Test the included case and a known internal store in parallel. Compare keys, forecast period, unit scale, response time and errors. Reject missing dates without changing existing records. Map `expected_units` to the existing frontend's forecast field behind a temporary switch.
- Keep the current demo path active if the daily history, integration test or rollback path is missing. A standalone dashboard remains available for a walkthrough.
- The evidence covers held-out US M5 stores. The actual application integration and Moroccan sales accuracy still need local validation. See PORTABLE.md for the evaluation design.
