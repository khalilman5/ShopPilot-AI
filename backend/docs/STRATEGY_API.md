# Strategy Agent — backend contract for React / FastAPI

**Status (J8):**
- **Implemented and tested:** the service layer (`strategy/service.py`) and a minimal
  FastAPI layer (`api/`) with three routes: `GET /health`,
  `POST /api/strategy/analyze` and `POST /api/strategy/campaign`.
- **Part 1 routes (phase 5a):** `/api/business/*` (profile, channels, catalogue), served by
  the same app. They are documented in `docs/BUSINESS_API.md`; the routes above are unchanged.
- **Not implemented:** authentication. One API instance serves one profile, chosen by its
  server configuration. Keep the API on localhost until authentication exists.

The machine-readable contract is `docs/openapi.json`. It is generated from the app, and a
test fails when it is out of date. React can generate its TypeScript types from it, for
example with `npx openapi-typescript docs/openapi.json -o src/api/types.ts`.

## 1. Architecture

```
React ──HTTP/JSON──> api/ (FastAPI, thin) ──> strategy.service
                                                ├─ business_data.read_business_snapshot (read-only)
                                                ├─ Olist simulation (predict_week, unchanged)
                                                ├─ request_from_snapshot → run_strategy (deterministic)
                                                ├─ generate_insights (J5, optional, 1 LLM call)
                                                └─ generate_strategy_campaign (J7) → J3a validation
```

The API contains no strategy logic: each route builds the service request and returns the
service's Pydantic response. The Streamlit page uses the same functions, so React and
Streamlit produce the same results.

## 2. Running the API

```powershell
.\.venv-fix\Scripts\python.exe -m pip install -r requirements-api.txt   # once
.\.venv-fix\Scripts\python.exe -m uvicorn api.main:create_app --factory --host 127.0.0.1 --port 8000
$env:SHOPPILOT_DEMO="1"; .\.venv-fix\Scripts\python.exe -m uvicorn api.main:create_app --factory --host 127.0.0.1 --port 8000
```

`requirements-api.txt` adds `fastapi==0.168.4`, and pins `uvicorn==0.58.0`, which
Streamlit already installs. FastAPI's requirements (starlette>=1.6, pydantic>=2.9) are met
by the installed versions, so nothing else changes. The interactive documentation is at
`http://127.0.0.1:8000/docs`.

### Server configuration (environment, never the request)

| Variable | Default | Effect |
|---|---|---|
| `SHOPPILOT_DEMO` | unset | `1` → `data/shoppilot_demo.db`, otherwise `data/shoppilot.db` |
| `SHOPPILOT_PROFILE_ID` | `default` | Profile served by this instance |
| `SHOPPILOT_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Explicit origins; `*` is refused |
| `GEMINI_API_KEY` | from `.env` | Without it, LLM features report "not configured" |

Clients cannot send a database path, a profile identifier or an API key: unknown body
fields are refused with 422.

## 3. Routes

### `GET /health` → 200

```json
{"status": "ok", "service": "shoppilot-strategy", "version": "0.1.0",
 "database": "available|missing", "mode": "main|demo",
 "llm": "configured|not_configured", "authentication": "not_implemented"}
```

### `POST /api/strategy/analyze`

Body (`AnalyzeOptions`, every field optional):

| Field | Type | Default |
|---|---|---|
| `simulation_week` | `"2018-06-16"` \| `"2018-06-23"` | `"2018-06-16"` |
| `language` | `"fr"` \| `"ary"` \| null | null (the profile's language) |
| `include_insights` | bool | false (true = one LLM call) |

Response (`AnalyzeResponse`):

| Field | Content |
|---|---|
| `status` | `"ok"` \| `"error"` |
| `report` | `StrategyReport` v1.0, deterministic and reproducible. `report_id` = sha256 of the content without `generated_at`. Contains `context` (evidence, missing items), `diagnosis` (situation, products with rank, selection and eligibility, opportunities, risks, readiness), `plan` (KPIs without targets, review conditions, channel roles, time, budget position) and `brief` (CampaignBrief v1.0) |
| `report.promotion_status` | `eligible_product` (a product can be promoted, given by `selected_product_id`), `no_eligible_product` (every product is out of stock: no promotion, and `presented_product_id` is followed up only) or `no_products` |
| `report.diagnosis.products[]` | Besides rank, eligibility and score: `data_status` (`complete`, `partial` or `none`) `confidence` (`high`, `medium`, `low` or `none`: how reliable the score is, separate from its value) and `contributions[]` (`criterion`, `objective`, `status`, `normalized_score`, `value_used`, `weight`, `contribution`, `missing_reason`), whose sum equals `strategic_score`. Each `report.context.missing[]` entry has a `reason`: `not_provided`, `unavailable` or `invalid`. See `docs/SCORING.md` |
| `insights` | `InsightsOutcome` or null. Its `status` is `generated`, `disabled`, `timeout`, `unavailable`, `rejected` or `invalid_input`; its `insights` field holds the explanations only when `generated`. The deterministic `report` is returned in every case |
| `data` | `{simulated_demand: true, demand_source, actual_sales: "not_recorded", ignored_rows}` |
| `error` | `ServiceError` when `status = "error"` |

`StrategyInsights` contains: `report_id` (the report it explains); `selected_product_id`,
`presented_product_id` and `readiness`, copied by Python; `executive_summary`,
`diagnosis_explanation` and `first_priority`; `products[]` (rank, selection and
eligibility from Python, `explanation` from the LLM, `evidence_ids`); `opportunities[]`,
`risks[]`, `missing_information[]` and `review_conditions[]`, as `{text, evidence_ids}`;
`actions[]` (`priority` 1–5, `action`, `reason`); `channels[]` (level and role from Python,
`explanation`); and `notice`, which tells the reader the LLM wrote the text. Every
`evidence_ids` value refers to an `id` found in the `report`.

### `POST /api/strategy/campaign`

Body (`CampaignOptions`, every field optional):

| Field | Type | Default |
|---|---|---|
| `simulation_week`, `language` | as above | |
| `expected_report_id` | string \| null | null. Optional check: the `report.report_id` (64 lowercase hex characters) of an analysis made with the **same `simulation_week` and `language`**. Any other format → 422 on `expected_report_id`. Valid format but no longer matching (data changed, or other week or language) → 409 `report_outdated`, no LLM call, and the response's `report_id` is the current one |
| `use_insights` | bool | false. True adds one insights call before the campaign call |
| `max_attempts` | 1–2 | 1. With 2, the campaign is retried once, and only when the content rules refused it |

The product is never chosen by the client: the campaign is always built for the product
presented by the deterministic engine.

Response (`CampaignResponse`): `status`, `report_id`, `campaign` (`StrategyCampaign`),
`insights` and `error`. The fields of `StrategyCampaign` v1.0 are:

| Group | Fields |
|---|---|
| Outcome | `status`: `generated`, `rejected`, `unavailable` or `invalid_input` |
| Deterministic | `product_id`, `product_name`, `mode` (`promotion` or `follow_up`), `objectives[]`, `target_audience` (the merchant's own text and its basis, or null), `channels_executed[]`, `channels_later[]`, `product_strengths[]`, `product_limitations[]`, `risks[]`, `measurement[]`, `review_conditions[]`, `total_minutes`, `total_cost_mad` (0) |
| Generated, then validated by J3a | `concept`, `key_message`, `content_angle`, `content_ideas[]`, `reel` and `story` (each with `day`, `concept`, `action`, `caption`), `schedule[]` (7 days) |
| Call to action | `call_to_action`: the fixed INFO text, or null for an out-of-stock product |
| Control | `validation` (`{valid, issues}`), `issues[]`, `message` (French), `error_type` (debugging), `insights_used`, `attempts` |

### Errors and HTTP status

Every error has the same shape: `{"status": "error", "error": {"code", "message", "field"}}`.

| `error.code` | HTTP | When |
|---|---|---|
| `invalid_request` | 422 | Unknown or invalid field, malformed JSON |
| `invalid_input` | 422 | Data refused by the pipeline |
| `data_not_found` | 404 | No database |
| `profile_missing` / `profile_invalid` | 409 | No usable saved profile |
| `report_outdated` | 409 | `expected_report_id` no longer matches |
| `simulation_unavailable` | 503 | Model or simulation could not run |
| `internal_error` | 500 | Unexpected error; details stay in the server log |

When the LLM fails, the response is still **200**: `insights.status` or `campaign.status`
says what happened, and the deterministic result is present. Messages never contain raw
provider text, stack traces, paths or keys.

### Analysis → campaign: how a client uses `report_id`

1. Call `POST /api/strategy/analyze` with the parameters the merchant chose, for example
   `{"simulation_week": "2018-06-16", "language": "fr"}`, and keep `report.report_id`.
2. Call `POST /api/strategy/campaign` with the **same** `simulation_week` and `language`, and
   with `expected_report_id` set to that value. The campaign is then guaranteed to be for
   the analysis the merchant saw.
3. On 409 `report_outdated`, the data changed in the meantime. Run the analysis again, show
   it, and retry with the new `report_id`, which is also returned in the 409 response.

`expected_report_id` is optional. Without it, the campaign follows the analysis computed at
the time of the call. React should always send it.

**Swagger:** the bodies Swagger fills in by default are valid examples. Before J8-fix,
"Try it out" filled `expected_report_id` with the placeholder `"string"`, which gave a 409.
That placeholder is now refused with a 422 that names the field.

## 4. Python entry points (no Streamlit, no HTTP)

```python
from strategy.service import analyze_business, generate_campaign
from strategy import llm_config

client = llm_config.gemini_client()                     # None without GEMINI_API_KEY
r = analyze_business({"include_insights": True}, db_path=DB,
                     insights_provider=llm_config.insights_provider(client))
c = generate_campaign({"expected_report_id": r.report.report_id}, db_path=DB, gemini_client=client)
r.model_dump(mode="json"); c.model_dump_json()          # JSON-safe
```

## 5. Streamlit (current interface)

- **Strategy Lab:**
  - The **Expliquer la stratégie avec l'IA** button calls J5 once. The explanations are
    shown only for the exact diagnosis they explain (same `report_id`).
  - Without a key, or when the provider fails, a message is shown and the diagnosis stays
    visible.
- **Campagne Instagram:**
  - The **Guider la campagne avec le diagnostic du Strategy Agent (nouveau)** checkbox
    generates the campaign through J7: strategy orientations, explanations when they were
    validated for the same diagnosis, the extra strategic fields, then J3a validation.
  - If that generation fails, an error is shown and no old-style campaign is produced
    instead.
  - The checkbox is unchecked by default, so the previous generation remains the default
    behaviour.

## 6. Ownership, security, limitations

- **No authentication yet.** Before exposing the API beyond localhost, an authentication
  layer must map each merchant to their `profile_id`. This needs a decision with the Part 1
  owner on profiles, and storage today supports only the single profile `default`.
- **Read-only.** The service only reads business data; campaigns and explanations are not
  persisted.
- **Budget.** The declared budget appears in the merchant's own report (`plan.budget`), but
  it is never sent to an LLM, and campaigns stay at 0 MAD.
- **Data limitations.** Demand comes from the Olist simulation (Brazil 2018), so there are no
  actual sales. Products have no attributes, and prices have no stored currency.
- **Channels.** Only Instagram content is generated.

## 7. LLM

The LLM adapter and the contract for Part 2 are in `docs/LLM_PROVIDER_CONTRACT.md`.

Manual test with the real provider, not part of the suite:
`.\.venv-fix\Scripts\python.exe scripts\smoke_gemini.py [--campaign]`.

## 8. Regenerating `docs/openapi.json`

```powershell
.\.venv-fix\Scripts\python.exe -c "import json; from pathlib import Path; from api.main import create_app; from api.settings import Settings; Path('docs/openapi.json').write_text(json.dumps(create_app(Settings(db_path=Path('data/x.db'))).openapi(), ensure_ascii=False, indent=1, sort_keys=True) + '\n', encoding='utf-8')"
```
