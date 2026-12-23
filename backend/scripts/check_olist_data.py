"""Check that the Olist simulation data is in place (run from backend/).

    .\\.venv-fix\\Scripts\\python.exe scripts\\check_olist_data.py

The Olist CSV files are not versioned: after a new clone, copy them into
olist_simulation/original data/. Exit code 1 when a required file is missing.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from strategy.service import OLIST_DATA_DIR, REQUIRED_OLIST_FILES, missing_olist_files  # noqa: E402


def main() -> int:
    missing = missing_olist_files(OLIST_DATA_DIR)
    print(f"Dossier attendu : {OLIST_DATA_DIR}")
    for name in REQUIRED_OLIST_FILES:
        print(f"  {'MANQUANT' if name in missing else 'ok      '}  {name}")
    if missing:
        print("Copiez ces fichiers depuis les données Olist (voir README), puis relancez l'API.")
        return 1
    print("Données Olist présentes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
