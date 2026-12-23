# Business Management API (Part 1) — contract for React

**Status (phase 5a):** six routes under `/api/business`, implemented and tested
(`tests/test_business_api.py`). They expose the existing Part 1 functions
(`strategy/profile.py`, `strategy/inventory.py`, `strategy/storage.py`,
`strategy/channels.py`, `business_data`) without adding or changing a business rule.
The machine-readable contract is `docs/openapi.json` (see `docs/STRATEGY_API.md`, section 8,
to regenerate it). Authentication is not implemented: keep the API on localhost.

```
React ──HTTP/JSON──> api/routes/business.py (thin) ──> strategy.business_service
                                                        ├─ profile.py / models.BusinessProfile (validation, French messages)
                                                        ├─ storage.save_profile / save_inventory (writes)
                                                        ├─ business_data.read_business_snapshot (read-only)
                                                        ├─ channels.select_channels
                                                        └─ Olist simulation (products of the week)
```

## 1. Routes

| Route | Purpose | Errors |
| --- | --- | --- |
| `GET /api/business/options` | Allowed values with French labels (business types, objectives, channels, languages), text limits, simulation weeks, profile defaults | — |
| `GET /api/business/profile` | Saved profile, `state` (`saved`, `not_saved`, `unreadable`), missing optional information, `updated_at` | 500 |
| `PUT /api/business/profile` | Replaces the whole profile after full validation; returns it as saved | 422 `invalid_request` / `invalid_input`, 500 |
| `GET /api/business/channels` | `select_channels` on the saved profile: level, score, reasons, limitations, feasibility, first action, weekly minutes, notes | 404 `data_not_found`, 409 `profile_missing` / `profile_invalid` |
| `GET /api/business/catalogue?simulation_week=2018-06-16` | Products of the simulation week, completed by the merchant's saved values; saved products with no forecast sale in `excluded` | 422, 503 `simulation_unavailable`, 500 |
| `PUT /api/business/catalogue` | Saves every row or none; returns the updated catalogue | 422, 503, 500 |

The profile (`SHOPPILOT_PROFILE_ID`) and the database are chosen by the server, as for
`/api/strategy/*`: a body field such as `profile_id` or `db_path` is refused (422). Every
error has the same envelope: `{"status": "error", "error": {"code", "message", "field"}}`.

- `invalid_request` (422): the request does not match the schema (unknown field, wrong JSON
  type, unknown enum value). The message is generic; `field` names the field, for example
  `rows.0.stock_quantity`.
- `invalid_input` (422): a value is refused by the existing validation. `message` is the
  French text for the merchant, `field` the field to correct (`budget_mad`, `rows.3`,
  `rows.1.product_id`).

Types are strict: `true` is not `1`, `"12"` is not `12`, `1.5` is not an integer.

## 2. Rules

- **`null` means "not provided", never zero.** `stock_quantity: null` is unknown stock,
  `0` is a confirmed stock-out. `available_channels: null` is "not provided", `[]` is
  "uses no channel". React never sends `0` for an empty field.
- **Reads never write.** `GET` routes never create the database or a table.
- **Profile.** `PUT /profile` sends the whole profile and replaces the saved one. Values are
  validated by `BusinessProfile`, and the message is the one Streamlit shows
  (`profile_error_message`). `objective_weights: null` means equal importance. No default
  profile is ever saved for the merchant: with nothing saved, `GET /profile` returns
  `state: "not_saved"` and `profile: null`, and the form starts from
  `options.profile_defaults`. The budget is saved, never sent to the LLM.
- **Catalogue.** The catalogue is the set of products of the Olist simulation week
  (category `fashion_bags_accessories`, positive forecast), as in the Streamlit page.
  - `category` is never sent: it always comes from the analysed catalogue (422 otherwise).
  - `price` is the price in MAD entered by the merchant; the Olist price (in reais) is never
    returned.
  - `engagement_rate` (%) is calculated by Python (`inventory.engagement_rate`), never by React.
  - A saved row that is invalid is returned with `issue` (French) and is not used.
  - Products with no forecast sale this week are listed in `excluded`: kept, not editable here.
- **Writes are all or nothing.** Every row is checked before anything is written: an
  unknown or duplicate `product_id`, then the existing `parse_inventory_rows` validation.
  The first refused row stops the request (`field: rows.N`); nothing is saved. The rows are
  then written in one SQLite transaction (`save_inventory`).
- **No product creation or deletion.** A product outside the week's catalogue is refused
  (`rows.N.product_id`): the Strategy Agent would never analyse it.
- **Consistency with the Strategy Agent.** `/api/strategy/analyze` reads the same database and
  profile. A saved profile or catalogue changes the next `report.report_id`; a campaign asked
  with the previous one gets 409 `report_outdated`. `GET /channels` and
  `report.brief.channels` come from the same `select_channels`; the route also works when
  no product is presented (`brief` is then `null`).

## 3. Examples

```json
PUT /api/business/profile
{
  "business_name": "Boutique Amal", "city": "Berkane", "business_type": "fashion",
  "sector": null, "description": null, "preferred_language": "fr",
  "objectives": ["increase_sales", "clear_stock"],
  "objective_weights": {"increase_sales": 8, "clear_stock": 5},
  "budget_mad": 0, "available_minutes": 120, "available_channels": ["instagram", "whatsapp"],
  "target_customers": null, "target_customers_basis": "assumption",
  "has_physical_store": true, "has_customer_contacts": null
}
```

```json
PUT /api/business/catalogue
{
  "simulation_week": "2018-06-16",
  "rows": [
    {"product_id": "<Olist product_id from GET /api/business/catalogue>", "name": "Sac cabas cuir",
     "stock_quantity": 12, "price": 249.0, "instagram_views": 1800, "instagram_likes": 140,
     "instagram_comments": 12, "instagram_shares": 9}
  ]
}
```

```json
422
{"status": "error", "error": {"code": "invalid_input",
 "message": "Sac noir : le stock doit être un nombre entier positif ou nul.", "field": "rows.1"}}
```

## 4. Testing without the main database

`tests/test_business_api.py` uses temporary databases and a fake Olist simulation only, and
checks that `data/shoppilot.db` is unchanged. To try the routes by hand, use a copy in demo
mode (`SHOPPILOT_DEMO=1` serves `data/shoppilot_demo.db`), never `data/shoppilot.db`.
