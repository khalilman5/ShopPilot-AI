"""Manual smoke test with the real Gemini provider (NOT part of the test suite).

Usage (Windows, from the project folder):
    .\\.venv-fix\\Scripts\\python.exe scripts\\smoke_gemini.py            # 1 call: insights
    .\\.venv-fix\\Scripts\\python.exe scripts\\smoke_gemini.py --campaign # 2 calls

Requires GEMINI_API_KEY in the environment or in .env. The key is never printed.
Uses data/shoppilot_demo.db by default (read-only; --db to change it).
Exit code 0 only when every requested step is "generated".
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(ROOT / "data" / "shoppilot_demo.db"))
    parser.add_argument("--week", default="2018-06-16")
    parser.add_argument("--language", choices=("fr", "ary"), default=None)
    parser.add_argument("--campaign", action="store_true", help="also generate one campaign")
    args = parser.parse_args()

    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    from strategy import llm_config
    from strategy.service import analyze_business, generate_campaign

    if not llm_config.gemini_configured():
        print("GEMINI_API_KEY absente : aucun appel effectué. Ajoutez-la au fichier .env.")
        return 2
    client = llm_config.gemini_client()
    provider = llm_config.insights_provider(client)
    print(f"Modèle : {provider.model_name} · base : {Path(args.db).name} (lecture seule)")

    request = {"simulation_week": args.week, "language": args.language, "include_insights": True}
    analysis = analyze_business(request, db_path=args.db, insights_provider=provider)
    if analysis.status != "ok":
        print("Analyse : erreur", analysis.error.code, "-", analysis.error.message)
        return 1
    outcome = analysis.insights
    print(f"Analyse : ok · rapport {analysis.report.report_id[:12]} · langue "
          f"{analysis.report.language}")
    print(f"Explications IA : {outcome.status}", f"({outcome.error_type})" if outcome.error_type else "")
    for issue in outcome.issues:
        print(f"  refus : {issue.code} · {issue.location} · {issue.message}")
    if outcome.insights is not None:
        print("  résumé :", outcome.insights.executive_summary)
        print("  priorité :", outcome.insights.first_priority)
    ok = outcome.status == "generated"

    if args.campaign:
        response = generate_campaign(
            {"simulation_week": args.week, "language": args.language,
             "expected_report_id": analysis.report.report_id},
            db_path=args.db, gemini_client=client)
        if response.status != "ok":
            print("Campagne : erreur", response.error.code, "-", response.error.message)
            return 1
        campaign = response.campaign
        print(f"Campagne : {campaign.status}", f"({campaign.error_type})" if campaign.error_type else "")
        for issue in campaign.issues:
            print(f"  refus : {issue.location} · {issue.message}")
        if campaign.status == "generated":
            print("  concept :", campaign.concept)
            print("  message clé :", campaign.key_message)
            print("  légende du Reel :", campaign.reel.caption)
        ok = ok and campaign.status == "generated"
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
