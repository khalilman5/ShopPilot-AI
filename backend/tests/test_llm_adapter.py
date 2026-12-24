"""J8.2: the Gemini adapter, exercised through the real test_gemini.appeler_gemini.

Only the SDK client is faked (client.models.generate_content): the request
configuration, retry policy, timeout handling, parsing and validation are the real ones.
No key and no network are needed.
"""

import json
import types
import unittest
from unittest.mock import patch

from google.genai.errors import ClientError, ServerError

import test_gemini
from strategy import insights as ins
from strategy import llm_config
from strategy.campaign_service import generate_strategy_campaign
from tests.test_strategy_campaign import answer as campaign_answer
from tests.test_strategy_campaign import run_for as campaign_run
from tests.test_strategy_insights import good_draft, run_for


class ReadTimeout(Exception):
    """Same class name as httpx's timeout: test_gemini recognises it by name."""


class FakeSDK:
    def __init__(self, *results):
        self.results, self.requests = list(results), []
        self.models = types.SimpleNamespace(generate_content=self.generate_content)

    def generate_content(self, **request):
        self.requests.append(request)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return types.SimpleNamespace(text=result)


def insights_json(run, **changes):
    return json.dumps(good_draft(ins.build_insights_input(run), **changes), ensure_ascii=False)


class InsightsThroughTheSDKTests(unittest.TestCase):

    def outcome(self, run, sdk):
        with patch.object(test_gemini.time, "sleep"):
            return ins.generate_insights(run, ins.GeminiStructuredLLM(sdk))

    def test_valid_response_and_request_configuration(self):
        run = run_for()
        sdk = FakeSDK(insights_json(run))
        outcome = self.outcome(run, sdk)
        self.assertEqual(outcome.status, "generated", outcome.issues)
        request = sdk.requests[0]
        self.assertEqual(request["model"], test_gemini.MODELE)
        self.assertIs(request["config"]["response_schema"], ins.InsightsDraft)
        self.assertEqual(request["config"]["response_mime_type"], "application/json")
        self.assertEqual(request["config"]["http_options"], {"timeout": test_gemini.DELAI_MAX_S * 1000})
        self.assertEqual(outcome.insights.model, test_gemini.MODELE)

    def test_malformed_and_empty_responses(self):
        for text in ("{not json", "", None):
            with self.subTest(text=text), self.assertLogs("shoppilot.strategy.insights", "WARNING"):
                outcome = self.outcome(run_for(), FakeSDK(text))
                self.assertEqual(outcome.status, "rejected")
                self.assertEqual(outcome.issues[0].code, "malformed")

    def test_timeout_is_not_retried(self):
        sdk = FakeSDK(ReadTimeout("slow"))
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            outcome = self.outcome(run_for(), sdk)
        self.assertEqual(outcome.status, "timeout")
        self.assertEqual(len(sdk.requests), 1)

    def test_temporary_errors_are_retried_then_reported(self):
        run = run_for()
        sdk = FakeSDK(ServerError(503, {"error": {"message": "x"}}), insights_json(run))
        self.assertEqual(self.outcome(run, sdk).status, "generated")
        self.assertEqual(len(sdk.requests), 2)
        sdk = FakeSDK(*[ServerError(503, {"error": {"message": "SECRET"}})] * test_gemini.TENTATIVES_MAX)
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            outcome = self.outcome(run, sdk)
        self.assertEqual(outcome.status, "unavailable")
        self.assertEqual(len(sdk.requests), test_gemini.TENTATIVES_MAX)
        self.assertIn("surchargé", outcome.message)
        self.assertNotIn("SECRET", outcome.model_dump_json())

    def test_permanent_errors_are_not_retried(self):
        sdk = FakeSDK(ClientError(403, {"error": {"message": "SECRET key"}}))
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            outcome = self.outcome(run_for(), sdk)
        self.assertEqual((outcome.status, len(sdk.requests)), ("unavailable", 1))
        self.assertIn("GEMINI_API_KEY", outcome.message)
        self.assertNotIn("SECRET", outcome.model_dump_json())

    def test_business_validation_rejects_a_well_formed_answer(self):
        run = run_for(stock_b=0)
        bad = insights_json(run, executive_summary="Mettez en avant le Sac noir : +40 % de ventes.")
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            outcome = self.outcome(run, FakeSDK(bad))
        codes = {i.code for i in outcome.issues}
        self.assertEqual(outcome.status, "rejected")
        self.assertTrue({"unsupported_number", "ineligible_promoted"} <= codes, codes)

    def test_quality_rules_on_language_stock_and_simulation(self):
        run = run_for(stock_b=None)
        cases = [
            (run, {"diagnosis_explanation": "Le Sac noir est en rupture."}, "unknown_stock_as_zero"),
            (run, {"first_priority": "Vos clientes adorent le Sac rose."}, "social_proof"),
            (run, {"executive_summary": "Vos ventes ont augmenté grâce au Sac rose."}, "sales_claim"),
            (run_for(preferred_language="ary"), {}, "language"),
        ]
        for case_run, changes, code in cases:
            with self.subTest(code=code), self.assertLogs("shoppilot.strategy.insights", "WARNING"):
                outcome = self.outcome(case_run, FakeSDK(insights_json(case_run, **changes)))
                self.assertIn(code, {i.code for i in outcome.issues})


class CampaignThroughTheSDKTests(unittest.TestCase):

    def test_valid_and_malformed_campaign_responses(self):
        run = campaign_run()
        sdk = FakeSDK(campaign_answer())
        result = generate_strategy_campaign(run, sdk)
        self.assertEqual(result.status, "generated", result.issues)
        self.assertEqual(sdk.requests[0]["config"]["response_schema"].__name__, "CampagneStrategique")
        malformed = generate_strategy_campaign(run, FakeSDK('{"plan": "x"}'))
        self.assertEqual((malformed.status, malformed.error_type), ("rejected", "ValidationError"))

    def test_timeout_and_provider_error(self):
        run = campaign_run()
        timeout = generate_strategy_campaign(run, FakeSDK(ReadTimeout()))
        self.assertEqual(timeout.status, "unavailable")
        self.assertIn("secondes", timeout.message)
        with patch.object(test_gemini.time, "sleep"):
            error = generate_strategy_campaign(
                run, FakeSDK(*[ServerError(500, {"error": {"message": "SECRET"}})] * 4))
        self.assertEqual(error.status, "unavailable")
        self.assertNotIn("SECRET", error.model_dump_json())


class ConfigurationTests(unittest.TestCase):

    def test_missing_key(self):
        self.assertIsNone(llm_config.gemini_api_key({}))
        self.assertIsNone(llm_config.gemini_api_key({"GEMINI_API_KEY": "  "}))
        self.assertIsNone(llm_config.gemini_client({}))
        self.assertEqual(llm_config.insights_provider(None).model_name, "qwen3:4b")
        self.assertFalse(llm_config.gemini_configured({}))
        self.assertTrue(llm_config.insights_configured({}))

    def test_local_provider_uses_ollama_structured_generation(self):
        provider = llm_config.insights_provider(None)
        draft = ins.InsightsDraft.model_validate(
            good_draft(ins.build_insights_input(run_for())))
        with patch("copilot.services.ollama.OllamaChat.generate", return_value=draft) as generate:
            result = provider.generate_json("prompt", ins.InsightsDraft)
        generate.assert_called_once_with(
            [{"role": "user", "content": "prompt"}], ins.InsightsDraft,
            num_predict=2048)
        self.assertEqual(json.loads(result), draft.model_dump(mode="json"))

    def test_key_is_used_but_never_exposed(self):
        with patch("google.genai.Client") as client:
            llm_config.gemini_client({"GEMINI_API_KEY": "dummy"})
        client.assert_called_once_with(api_key="dummy")
        provider = llm_config.insights_provider(object())
        self.assertNotIn("secret", repr(vars(provider)))


if __name__ == "__main__":
    unittest.main()
