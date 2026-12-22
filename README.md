# ShopPilot AI

ShopPilot AI helps small Moroccan shops manage their business and plan their marketing with AI.
This repository brings the team's contributions together. Each part keeps its own folder,
its own Python environment and its own documentation.

| Part | Folder | Contribution | Status |
| --- | --- | --- | --- |
| 1 · Business Management (profile, catalogue, SQLite) | `backend/` | Our contribution | Implemented (Streamlit UI) |
| 2 · LLM component | — | Future coordination | Contract only: `backend/docs/LLM_PROVIDER_CONTRACT.md` |
| 3 · Strategy Lab / Strategy Agent (scoring, channels, plan, AI explanations, guided campaign, FastAPI) | `backend/` | Our contribution | Implemented |
| 4 · Creative Studio | — | Future coordination | Contract only: `backend/docs/CAMPAIGN_BRIEF.md` (CampaignBrief v1.0) |
| 5 · ML / XAI / Inventory Intelligence (M5 forecast, SHAP, replenishment, Qwen advisor, Flask dashboard) | `predection model/m5/` | Khalil | Implemented |

The two backends are independent. The Strategy Agent (`backend/`) uses its own Olist
simulation (`backend/olist_simulation/`) and does not call the M5 model of Part 5.

## Repository layout

```text
README.md                 this file
backend/                  Parts 1 and 3 (Python 3.12): see backend/README.md
predection model/m5/      Part 5 (Python 3.11): see predection model/m5/README.md
ShopPilot-Demo.zip        Part 5 archives (trained model and examples)
ShopPilot-Full.zip
run_example.py            Part 5 example, run next to ShopPilot-Demo.zip
example_result.json
```

## Parts 1 and 3 (`backend/`)

Run every command from `backend/`, with a Python 3.12 environment built from
`requirements.txt` (and `requirements-api.txt` for the API). Windows commands:

```powershell
cd backend
py -3.12 -m venv .venv-fix
.\.venv-fix\Scripts\python.exe -m pip install -r requirements.txt -r requirements-api.txt
copy .env.example .env    # then put your own GEMINI_API_KEY in .env (never commit it)

.\.venv-fix\Scripts\python.exe -m unittest discover -s tests -v                         # tests
.\.venv-fix\Scripts\python.exe -m streamlit run app.py                                  # Streamlit UI
.\.venv-fix\Scripts\python.exe -m uvicorn api.main:create_app --factory --host 127.0.0.1 --port 8000   # API
.\.venv-fix\Scripts\python.exe scripts\smoke_gemini.py                                  # real Gemini check
```

Local data is not versioned: the SQLite database goes in `backend/data/`, and the Olist
CSV files used by the simulation go in `backend/olist_simulation/original data/`
(`olist_orders_dataset.csv`, `olist_order_items_dataset.csv`, `olist_products_dataset.csv`,
`product_category_name_translation.csv`). The automated tests need neither.

## Part 5 (`predection model/m5/`)

Follow `predection model/m5/README.md` and `INTEGRATION.md` (Python 3.11, `py -3.11`).

## Running the tests

Run each test suite from its own folder, with its own interpreter. Do not run `pytest`
from the repository root: it would mix both suites (Python 3.11 and 3.12) in one process,
and `backend/test_gemini.py` is a module, not a test file.
