"""Serialize requests to one lazy, offline CPU model per API process."""
import atexit
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
from threading import Lock

from ..schemas.claimguard import ClaimGuardResponse

WORKER = Path(__file__).with_name("claimguard_setfit.py")
RUNTIME = WORKER.parents[2] / "claim_runtime/.venv" / (
    "Scripts/python.exe" if os.name == "nt" else "bin/python"
)
_lock = Lock()
_process = None


def close_worker():
    global _process
    if _process is not None:
        if _process.poll() is None:
            _process.kill()
        _process.wait()
        _process.stdin.close()
        _process.stdout.close()
        _process = None


atexit.register(close_worker)


def predict(text: str) -> str:
    global _process
    with _lock:
        if _process is None or _process.poll() is not None:
            close_worker()
            _process = subprocess.Popen(
                [os.getenv("CLAIMGUARD_PYTHON") or str(RUNTIME if RUNTIME.exists() else sys.executable), "-I", "-B", str(WORKER)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="ascii",
            )
        try:
            _process.stdin.write(json.dumps(text) + "\n")
            _process.stdin.flush()
            with ThreadPoolExecutor(1) as reader:
                try:
                    status = reader.submit(_process.stdout.readline).result(timeout=120).strip()
                except TimeoutError:
                    close_worker()
                    raise
            if status not in {"claim_detected", "no_claim_detected", "uncertain"}:
                raise RuntimeError("Invalid ClaimGuard response")
            return status
        except Exception:
            close_worker()
            raise


class ClaimGuardUnavailable(Exception):
    pass


def analyze_text(text: str) -> ClaimGuardResponse:
    try:
        status = predict(text.strip())
    except Exception as exc:
        logging.getLogger(__name__).exception("ClaimGuard inference failed")
        raise ClaimGuardUnavailable from exc
    sensitive = status != "no_claim_detected"
    return ClaimGuardResponse(
        label="verification_required" if sensitive else "no_sensitive_claim_detected",
        status=status, category="", evidence="",
        reason={
            "uncertain": "Text exceeds model capacity. Review the entire text manually.",
            "claim_detected": "Potential sensitive claim. Verify supporting evidence before use.",
            "no_claim_detected": "No sensitive claim detected. This is not compliance approval.",
        }[status],
        human_validation_required=sensitive,
    )
