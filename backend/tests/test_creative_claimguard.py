import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.main import create_app
from api.settings import Settings


class ClaimTests(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "test.db"
        self.client = self.enterContext(TestClient(create_app(Settings(db_path=path))))
        self.predict = self.enterContext(patch("creative.services.claimguard.predict"))

    def analyze(self, text):
        return self.client.post("/api/creative/claimguard/analyze", json={"text": text})

    def test_validation(self):
        for text in (" ", "", "a" * 10001):
            self.assertEqual(self.analyze(text).status_code, 422)
        self.predict.assert_not_called()

    def test_review(self):
        for status in ("claim_detected", "uncertain", "no_claim_detected"):
            self.predict.return_value = status
            result = self.analyze(" My product ").json()
            self.assertEqual(result["model"], "setfit_v2_final")
            self.assertEqual(result["status"], status)
            self.assertEqual(result["human_validation_required"], status != "no_claim_detected")
            self.assertEqual(result["evidence"], "")
            self.assertNotIn("approved", result)

    def test_unavailable(self):
        self.predict.side_effect = OSError
        with self.assertLogs("creative.services.claimguard"):
            self.assertEqual(self.analyze("Hello").status_code, 503)
