# ShopPilot AI · M5 weekly forecasting

Predict the next seven days of unit sales for each of 30,490 item-store pairs. The input is the [M5 dataset distributed by Nixtla](https://github.com/Nixtla/m5-forecasts/tree/main/datasets), from the [M5 Forecasting Accuracy competition](https://www.kaggle.com/competitions/m5-forecasting-accuracy). The archive is read directly from `raw/m5.zip`.

**For the demo and integration review, start with [INTEGRATION.md](INTEGRATION.md).** Run `python check_integration.py` in the configured environment. The active model is `results/portable/model_1.txt`. The benchmark below is separate and only needs to be rerun for research.

## Reproduce the original benchmark (full package)

Use PowerShell from this folder with Python 3.11. The local archive and results are already present. On a new checkout, install the packages and fetch the archive.

```powershell
py -3.11 -m pip install -r requirements.txt
New-Item -ItemType Directory -Force -Path raw
curl.exe --fail --location --output raw/m5.zip https://raw.githubusercontent.com/Nixtla/m5-forecasts/main/datasets/m5.zip
```

Run the benchmark and verify the results.

```powershell
py -3.11 benchmark.py
py -3.11 -m unittest -v
```

The benchmark verifies the archive checksum, trains a Poisson LightGBM model, reloads it and checks that predictions match. It replaces the generated outputs in `results/`. The archive and generated outputs are ignored by Git.

## Backtest

The model trains on 52 weekly targets ending May 22, 2016. Each pair has lagged sales, moving averages, variability, selling days, prior-year sales, store and item averages, prices from completed retail weeks, and known calendar features. Availability and inventory are not modeled.

Four weekly forecasts begin on May 23, May 30, June 6 and June 13, 2016. Model parameters stay fixed. Once a week finishes, its observed sales become available for the following week's features. This is a rolling seven-day test. The official competition used a different scoring procedure.

| Method | MAE in units | RMSE in units | R² |
|---|---:|---:|---:|
| Repeat last week | 4.204 | 9.272 | 0.845 |
| Mean of four prior weeks | 3.894 | 9.399 | 0.840 |
| LightGBM | 3.636 | 8.645 | 0.865 |

Read `results/metrics.csv` for weekly and pooled scores. Bias is the forecast total divided by actual sales minus one. `results/weekly_predictions.csv` contains the actuals and three predictions per item, store and week. `results/model.txt` is the fitted LightGBM model. R² measures explained variation across item-store weeks. It is sensitive to differences in volume between products. Use more time periods and store-specific data before making operational decisions.

## New-store forecasts

See [the eight-store training experiment and merchant CSV guide](PORTABLE.md) for the model that accepts local sales without state or region inputs. Run `py -3.11 portable.py` before running the complete test suite on a fresh checkout.

## AI recommendations in the local dashboard

Double-click **Start ShopPilot.cmd** or run `py -3.11 app.py --open`. In **Restock planner**, enter your inventory values, select a language and click **Get recommendation**. Editing sales, switching products or changing inventory clears the advice. Ask again to review the new scenario.

The dashboard uses the [Ollama chat API](https://docs.ollama.com/api/chat) on `127.0.0.1:11434` with the local `qwen2.5:7b` model. No API key or paid cloud account is required. On a new machine, install Ollama and run `ollama pull qwen2.5:7b` once. If the API is offline when you request advice, ShopPilot tries to launch the installed Ollama service on loopback with cloud access disabled. This background service may stay running after the dashboard closes. If the model is unavailable, the planner continues to work.

The planner computes the order size in full packs assuming immediate delivery. Qwen prioritizes one relevant check, such as verifying stock or confirming delivery timing. English, French and Arabic advice is generated. For Darija, Qwen selects the action and ShopPilot supplies the wording. Treat generated advice as a suggestion to review. No orders are placed.

`POST /api/recommend` accepts the same numeric inputs as `/api/plan`, plus an optional language (`en`, `fr`, `ar`, `ary`) and four recent weekly sales totals in chronological order. Only those numbers, the calculated plan and instructions are used for inference. Identifiers and raw CSV rows stay out of the LLM prompt.

```json
{"expected":12.99,"stock":6,"incoming":0,"safety":3,"pack":4,"recent":[14,12,7,16],"language":"en"}
```

This example yields three packs of four units. Read the quantity from `plan.quantity`. When `source` is `ollama`, the response also includes `priority`, `advice` and `wording`. When it is `fallback`, show the plan and `message` without claiming the AI produced advice.
