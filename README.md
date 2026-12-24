# ShopPilot AI

ShopPilot AI helps small Moroccan shops manage their business and plan their marketing with AI.
This repository brings the team's contributions together. Each part keeps its own folder,
its own Python environment and its own documentation.

| Part | Folder | Contribution | Status |
| --- | --- | --- | --- |
| 1 · Business Management (profile, catalogue, SQLite) | `backend/` | Our contribution | Implemented (Streamlit UI and React interface) |
| 2 · Marketing Copilot (chat with a local Ollama model, history, grounding rules; RAG code included, not yet enabled) | `backend/copilot/`, `frontend/src/features/copilot/` | roumaissaeeljzr-pixel (branch `feature/chatbot`, `b8861c0`), integrated by us | MVP integrated: see `backend/copilot/README.md` |
| 3 · Strategy Lab / Strategy Agent (scoring, channels, plan, AI explanations, guided campaign, FastAPI) | `backend/` | Our contribution | Implemented |
| 4 - Creative Studio | `backend/creative/`, `frontend/src/features/creative/` | Integrated | Qwen3:4b drafts, ClaimGuard SetFit V2 review, human approval, ComfyUI/RealVisXL imagery and browser Canvas; see `backend/docs/CREATIVE_STUDIO.md` |
| Frontend (React) · Landing Page, accounts, Ma boutique, Strategy Lab, Marketing Copilot page (chat components of `feature/chatbot`) | `frontend/` | Our contribution (Copilot components: roumaissaeeljzr-pixel) | Implemented (other modules shown as "À venir") |
| 5 · ML / XAI / Inventory Intelligence (M5 forecast, SHAP, replenishment, Qwen advisor, Flask dashboard) | `predection model/m5/` | Khalil | Implemented |

The two backends are independent. The Strategy Agent (`backend/`) uses its own Olist
simulation (`backend/olist_simulation/`) and does not call the M5 model of Part 5.

## What works today (React frontend + FastAPI backend)

- **Accounts**: registration, login, logout and a session kept across page reloads
  (HttpOnly cookie). Each account has its own shop when authentication is enabled (see below).
- **Dashboard**: a read-only overview of the connected shop (`GET /api/dashboard/summary`): profile,
  saved catalogue (prices, stocks), Instagram statistics typed in Ma boutique, Copilot activity
  and whether campaign generation is configured. It never shows Olist simulated sales.
- **Ma boutique**: the shop profile and the product catalogue.
- **Strategy Lab** (Strategy Agent): diagnosis, product ranking, channels, recommendations,
  optional AI explanations and a 7-day Instagram campaign (Gemini, needs `GEMINI_API_KEY`).
- **Marketing Copilot** (Part 2): marketing questions answered by a local Ollama model
  (`qwen3:4b` by default, `ollama pull qwen3:4b`), based on the Ma boutique profile (never the
  budget), with saved conversations per account. Documents and the knowledge base come later.
- **Creative Studio**: product-ad drafts with Qwen3:4b, ClaimGuard screening and human approval, local ComfyUI/RealVisXL imagery, and browser-side Canvas composition. Local model runtimes are required for generation; see setup below.
- **ML + XAI**: enter a product scenario to explore the Olist LightGBM seven-day forecast and its signed TreeSHAP contributions. The saved model runs without the original Olist CSVs. The separate Part 5 M5 dashboard still runs independently. Learning Loop is planned.
- Sales figures come from a simulation built on public Olist data, never from a real shop.

## Repository layout

```text
README.md                 this file
backend/                  Parts 1 and 3 (Python 3.12): see backend/README.md
frontend/                 React interface (Node.js): see frontend/README.md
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

**Check the configuration** with `GET http://127.0.0.1:8000/health`: `"llm": "configured"` means
the API found `GEMINI_API_KEY`, `"authentication": "enabled"` means each account has its own shop.
The key must be in `backend/.env` (the folder you start the API from): a `.env` elsewhere, for
example next to `.venv-fix`, is not read. Restart the API after changing `.env`.

### Authentication (`SHOPPILOT_AUTH`)

Authentication is **disabled by default**, to keep the historical behaviour of the API (one
configured shop profile in `data/shoppilot.db`, no login), which the existing tests rely on.
The Streamlit UI (`app.py`) does not use accounts and keeps using `data/shoppilot.db` (or the demo database).

To enable it, set `SHOPPILOT_AUTH=1` for the API, either in `backend/.env` (read at start-up)
or in the terminal before starting it (`$env:SHOPPILOT_AUTH = "1"` in PowerShell). Only `0`,
`1` or empty are accepted: any other value stops the API at start-up. When enabled:

- the `/api/business/*` routes (except `GET /api/business/options`) and `/api/strategy/*`
  answer `401` without a valid session;
- accounts are stored in `backend/data/auth.db` (passwords hashed with scrypt; only a hash of
  each session token is stored);
- each user's shop data lives in its own database, `backend/data/users/<user id>.db`, created
  on first use;
- with `SHOPPILOT_DEMO=1`, these become `data/auth_demo.db` and `data/users_demo/`.

Keep `SHOPPILOT_COOKIE_SECURE` unset (or `0`) on `http://localhost`; set it to `1` only behind
HTTPS. The React interface always asks for an account: run the API with `SHOPPILOT_AUTH=1`
when you use it, so that accounts do not share the same shop.

Local data is not versioned: the SQLite databases go in `backend/data/`, and the Olist
CSV files used by the simulation go in `backend/olist_simulation/original data/`
(`olist_orders_dataset.csv`, `olist_order_items_dataset.csv`, `olist_products_dataset.csv`,
`product_category_name_translation.csv`). The automated tests need neither.

## Frontend (`frontend/`)

Node.js `^22.12.0` or `>=24`. Start the backend API first, then the interface, in two terminals.
Before terminal 1, activate the Python virtual environment where you installed the backend
dependencies (see the section above):

```powershell
# terminal 1, from backend/, with your backend virtual environment activated
$env:SHOPPILOT_AUTH = "1"
python -m uvicorn api.main:create_app --factory --host 127.0.0.1 --port 8000

# terminal 2, from frontend/
npm ci          # first time only
npm run dev     # http://127.0.0.1:5173 (proxies /api and /health to 127.0.0.1:8000)
```

Open http://127.0.0.1:5173, then "Commencer gratuitement" to create an account.
See `frontend/README.md` for the frontend tests and build.

## Creative Studio local services

Use the same backend and React setup above. From `frontend/`, `npm run dev` serves the app at `http://127.0.0.1:5173`; open `/app/creative` after signing in and saving a shop profile. The API uses the authenticated shop catalogue and profile. Keep one backend process running because pending human approvals and temporary image jobs are held in memory.

- **Gemini**: copy `backend/.env.example` to `backend/.env`, set `GEMINI_API_KEY` locally, then restart the API. Never commit `.env`; the example intentionally has an empty key. Strategy Lab uses Gemini when configured and falls back to Ollama when available.
- **Ollama / Qwen3:4b**: install and start Ollama, then run `ollama pull qwen3:4b`. The default endpoint is `http://127.0.0.1:11434`; optional `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, and `OLLAMA_TIMEOUT_SECONDS` can be set in `backend/.env`. Creative Studio uses the Copilot Ollama settings and defaults to `qwen3:4b`.
- **ClaimGuard SetFit V2**: install the isolated runtime dependencies from `backend/requirements-claimguard.txt` in a local Python 3.12 environment. Point `CLAIMGUARD_PYTHON` to that environment's interpreter and `CLAIMGUARD_MODEL_DIR` to a locally obtained, approved `setfit_v2_final` model directory (encoder plus classifier head). The default model path is `backend/data/nlp/artifacts/setfit_v2_final`. Runtime and weights are excluded from Git. Missing or uncertain classifier output blocks approval; a human must review and approve, and edits require a fresh review.
- **ComfyUI / RealVisXL**: install ComfyUI separately, start it at `http://127.0.0.1:8188`, and place `RealVisXL_V5.0_fp16.safetensors` in ComfyUI's local checkpoint directory. The versioned workflow is `backend/creative/workflow.json` and expects `SaveImageAdvanced`. Checkpoint weights are not included. Canvas layout and text are composed in the browser after image generation.
- **Olist data**: the Strategy Lab simulation expects the four CSV files listed above under `backend/olist_simulation/original data/`. Obtain permitted copies locally; these datasets are ignored and not shipped. Tests use fixtures/mocks and do not require the CSV files.

Install the backend's normal requirements (`requirements.txt` and `requirements-api.txt`) for the API. The optional ClaimGuard dependencies are separate because of their size and version constraints. Current limitations: image/text generation requires the local services, SetFit assets, and suitable hardware; outputs can fail validation; generated images may contain visual artifacts; human review remains required. No training or model optimization is part of this integration.

## Part 5 (`predection model/m5/`)

Follow `predection model/m5/README.md` and `INTEGRATION.md` (Python 3.11, `py -3.11`).

## Running the tests

Run each test suite from its own folder, with its own interpreter. Do not run `pytest`
from the repository root: it would mix both suites (Python 3.11 and 3.12) in one process,
and `backend/test_gemini.py` is a module, not a test file.
