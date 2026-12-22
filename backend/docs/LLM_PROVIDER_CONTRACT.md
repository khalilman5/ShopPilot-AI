# LLM provider contract (Part 3 ↔ Part 2)

No Part 2 code exists in the repository yet. This document describes only what the
Strategy Agent needs, so that the shared Part 2 LLM service can replace the current
adapter without any change to Part 3. It does not assume anything about Part 2's design.

## 1. What Part 3 needs: `StructuredLLM`

The interface is defined in `strategy/insights.py`:

```python
class StructuredLLM(Protocol):
    model_name: str | None                  # recorded in StrategyInsights.model
    def generate_json(self, prompt: str, schema: type[pydantic.BaseModel]) -> str: ...
```

- **Input.**
  - `prompt` is a complete French prompt. It contains the facts block, which is data and
    never instructions.
  - `schema` is the Pydantic class the answer must follow; today it is `InsightsDraft`.
    The provider must ask the model for structured JSON output that conforms to it.
- **Output.** The raw JSON text. Part 3 parses and validates it itself
  (`InsightsDraft.model_validate_json`, then the business rules). The provider must not
  repair, filter or complete the answer.
- **Errors.** Any exception is accepted. Part 3 maps them as follows:
  - `TimeoutError`, or an exception whose class name contains `Timeout`, gives the
    status `timeout`;
  - any other exception gives the status `unavailable`.
  The merchant message comes from `test_gemini.message_erreur_gemini` and never contains
  the exception text. Raising is always safe: the deterministic report stays available.
- **Calls.** Part 3 makes one call per analysis. The provider may retry transient
  errors internally (the current adapter retries 5xx errors up to 4 times, with
  exponential back-off).
- **Timeout.** The provider is responsible for it. The current adapter allows 60 s per
  attempt, so the worst case is about 4 × 60 s plus the back-off delays. For an API,
  a total deadline of 30–60 s is advisable.
- **Configuration.** Model name, API key and endpoint stay inside the provider. Part 3
  never reads or logs the key.

## 2. Current implementation: `GeminiStructuredLLM`

```python
from strategy import llm_config
provider = llm_config.insights_provider(llm_config.gemini_client())   # None without key
```

It calls `test_gemini.appeler_gemini(client, prompt, schema=..., model=...)` with
`response_mime_type="application/json"`, `response_schema=schema` and
`http_options.timeout=60000` ms. The model is `test_gemini.MODELE`. Campaigns use the same
call, with the default schema `Campagne` or `CampagneStrategique`.

## 3. Replacing it with Part 2's service

Any object that has `model_name` and `generate_json(prompt, schema) -> str` can be passed
to:

- `analyze_business(..., insights_provider=<object>)`, and
- `generate_insights(run, <object>)`.

Nothing else changes. The validation rules are Part 3's responsibility, whatever the
provider: identifiers, numbers, decisions, J3a claims and language.

Campaign generation still uses `test_gemini.generer_campagne`, which takes a Gemini
`client`. Moving campaigns onto Part 2's service would need the same `generate_json`
method. That change is not made here, because it touches campaign generation.

## 4. Conformance check for a Part 2 provider

```python
from strategy.insights import InsightsDraft, generate_insights
raw = provider.generate_json("Réponds avec un objet JSON conforme au schéma.", InsightsDraft)
assert isinstance(raw, str)
outcome = generate_insights(run, provider)   # status must be one of the documented values
```

The tests in `tests/test_strategy_insights.py` (`FakeLLM`) and `tests/test_llm_adapter.py`
(`FakeSDK`) show the expected behaviour for success, malformed output, timeouts, provider
errors and answers that the business validation rejects.
