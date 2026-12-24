"""Strategy Agent service: the stable entry points for a future API (no Streamlit).

    analyze_business(request, db_path=..., ...)  -> AnalyzeResponse
    generate_campaign(request, db_path=..., gemini_client=..., ...) -> CampaignResponse

Flow: BusinessSnapshot (read-only) → Olist simulation → request_from_snapshot →
run_strategy → optional LLM insights (J5) → optional campaign (J7).
The database path and the LLM client are server-side configuration: they are never
taken from the request. Errors are returned as ServiceError, never raised to the caller
(except programming errors in the arguments of these functions).
"""

from __future__ import annotations

import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable

from pydantic import ValidationError

from .adapters import predictions_to_candidates
from .pipeline import StrategyInputError, StrategyRun, run_strategy
from .schemas import (
    AnalyzeRequest, AnalyzeResponse, CampaignRequest, CampaignResponse, DataNotice,
    ServiceError,
)

LOGGER = logging.getLogger("shoppilot.strategy.service")
CATEGORY = "fashion_bags_accessories"  # Same as app.CATEGORIE
ROOT = Path(__file__).resolve().parents[1]

Simulation = Callable[[str], object]  # week -> predictions DataFrame (test_inference format)


# The Olist CSV files read by olist_simulation/test_inference.py. They are not versioned
# (.gitignore): a new clone must copy them into olist_simulation/original data/.
OLIST_DATA_DIR = ROOT / "olist_simulation" / "original data"
REQUIRED_OLIST_FILES = (
    "olist_orders_dataset.csv",
    "olist_order_items_dataset.csv",
    "olist_products_dataset.csv",
    "product_category_name_translation.csv",
)


def missing_olist_files(data_dir: Path = OLIST_DATA_DIR) -> tuple[str, ...]:
    """Required Olist CSV files that are absent from data_dir (empty when all are present)."""
    return tuple(name for name in REQUIRED_OLIST_FILES if not (Path(data_dir) / name).is_file())


def olist_simulation(week: str):
    """The existing LightGBM projection on the Olist simulation (unchanged)."""
    missing = missing_olist_files(OLIST_DATA_DIR)
    if missing:
        # Explicit cause in the server log (callers log it, the merchant gets a 503).
        raise FileNotFoundError(
            f"Données Olist manquantes dans {OLIST_DATA_DIR} : {', '.join(missing)}. "
            "Copiez-y les fichiers CSV Olist (voir README).")
    model_dir = str(ROOT / "olist_simulation")
    if model_dir not in sys.path:
        sys.path.insert(0, model_dir)
    from test_inference import predict_week

    return predict_week(week)


def _error(code, message, field=None) -> ServiceError:
    return ServiceError(code=code, message=message, field=field)


def _parse(model, request):
    if isinstance(request, model):
        return request, None
    try:
        return model.model_validate(request or {}), None
    except ValidationError as error:
        first = error.errors()[0]
        field = ".".join(str(p) for p in first.get("loc", ())) or None
        return None, _error("invalid_request", "Requête invalide : vérifiez les paramètres.",
                            field)


def build_run(request, *, db_path, simulate: Simulation | None = None,
              generated_at: datetime | None = None) -> tuple[StrategyRun | None, DataNotice | None,
                                                         ServiceError | None]:
    """Snapshot → simulation → pipeline. Returns (run, data notice, error)."""
    import business_data  # Looked up at call time (tests substitute the reader)
    from .sources import request_from_snapshot

    try:
        snapshot = business_data.read_business_snapshot(db_path, profile_id=request.profile_id)
    except FileNotFoundError:
        return None, None, _error("data_not_found", "Aucune donnée enregistrée pour cette boutique.")
    except Exception:
        LOGGER.exception("Lecture des données impossible")
        return None, None, _error("internal_error", "Les données enregistrées n'ont pas pu être lues.")
    if snapshot.profile is None:
        return None, None, _error("profile_missing", "Enregistrez le profil de la boutique.")
    if not snapshot.profile.valid:
        return None, None, _error("profile_invalid",
                                  "Le profil enregistré est incomplet ou invalide.")
    try:
        predictions = (simulate or olist_simulation)(request.simulation_week)
        simulated = predictions_to_candidates(predictions, category=CATEGORY, positive_only=True)
    except Exception:
        LOGGER.exception("Simulation Olist indisponible")
        return None, None, _error("simulation_unavailable",
                                  "La simulation des ventes est indisponible pour le moment.")
    try:
        strategy_request, ignored = request_from_snapshot(
            snapshot, simulated, simulation_week=request.simulation_week,
            historical_prices={p.product_id: p.price for p in simulated},
            language=request.language, generated_at=generated_at)
        run = run_strategy(strategy_request)
    except StrategyInputError as error:
        LOGGER.warning("Entrée refusée par le pipeline (%s)", error.field)
        return None, None, _error("invalid_input", "Les données actuelles ne permettent pas "
                                  "d'établir la stratégie.", error.field)
    except Exception:
        LOGGER.exception("Erreur inattendue du pipeline")
        return None, None, _error("internal_error", "La stratégie n'a pas pu être établie.")
    return run, DataNotice(ignored_rows=tuple(ignored)), None


def analyze_business(request: AnalyzeRequest | dict | None = None, *, db_path,
                     simulate: Simulation | None = None, insights_provider=None,
                     generated_at: datetime | None = None) -> AnalyzeResponse:
    """Deterministic analysis, plus validated LLM explanations when asked and configured."""
    request, error = _parse(AnalyzeRequest, request)
    if error:
        return AnalyzeResponse(status="error", error=error)
    run, notice, error = build_run(request, db_path=db_path, simulate=simulate,
                                   generated_at=generated_at)
    if error:
        return AnalyzeResponse(status="error", error=error)
    insights = None
    if request.include_insights:
        from .insights import generate_insights
        insights = generate_insights(run, insights_provider, generated_at=generated_at)
    return AnalyzeResponse(status="ok", report=run.report(), insights=insights, data=notice)


def generate_campaign(request: CampaignRequest | dict | None = None, *, db_path,
                      gemini_client=None, simulate: Simulation | None = None,
                      insights_provider=None, generator=None,
                      generated_at: datetime | None = None) -> CampaignResponse:
    """Campaign of the presented product, from a fresh deterministic run."""
    request, error = _parse(CampaignRequest, request)
    if error:
        return CampaignResponse(status="error", error=error)
    run, _, error = build_run(request, db_path=db_path, simulate=simulate,
                              generated_at=generated_at)
    if error:
        return CampaignResponse(status="error", error=error)
    report_id = run.report().report_id
    if request.expected_report_id and request.expected_report_id != report_id:
        # report_id is a hash of the analysis: it differs when the data changed, or when
        # the week or the language differ from those of the analysis it comes from.
        return CampaignResponse(status="error", report_id=report_id, error=_error(
            "report_outdated",
            "Le report_id fourni ne correspond pas à l'analyse actuelle : les données ont "
            "changé, ou la semaine ou la langue diffèrent de celles de l'analyse. Relancez "
            "l'analyse avec les mêmes paramètres et utilisez son report.report_id (le "
            "report_id actuel est renvoyé dans cette réponse).",
            "expected_report_id"))
    from .campaign_service import StrategyCampaign, generate_strategy_campaign

    if gemini_client is None and generator is None:
        return CampaignResponse(status="ok", report_id=report_id, campaign=StrategyCampaign(
            status="unavailable", report_id=report_id, error_type="not_configured",
            message="La génération de campagne n'est pas configurée : GEMINI_API_KEY est absente de backend/.env. Ajoutez-la puis redémarrez l'API."))
    outcome = None
    if request.use_insights:
        from .insights import generate_insights
        outcome = generate_insights(run, insights_provider, generated_at=generated_at)
    campaign = generate_strategy_campaign(
        run, gemini_client, insights=outcome.insights if outcome else None,
        max_attempts=request.max_attempts, generator=generator, generated_at=generated_at)
    return CampaignResponse(status="ok", report_id=report_id, campaign=campaign,
                            insights=outcome)
