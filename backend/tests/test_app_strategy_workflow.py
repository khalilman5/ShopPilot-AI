"""J8: the Streamlit page uses the J5 explanations and the J7 strategy-guided campaign.

Same mocks as the page tests (temporary database, mock model); Gemini is mocked at
test_gemini.appeler_gemini, so the real generation, parsing and validation run.
"""

import unittest
from unittest.mock import patch

import test_gemini
from strategy.insights import build_insights_input
from tests import test_strategy_lab_app as page
from tests.test_app_regressions import saved
from tests.test_strategy_campaign import answer as full_answer
from tests.test_strategy_insights import good_draft

REAL_GENERER = test_gemini.generer_campagne  # Captured before any test patches it
GENERATE = "Générer la campagne"
EXPLAIN = "Expliquer la stratégie avec l'IA"


def answer(**changes):
    """A campaign answer that fits the page profile's 120 minutes."""
    import json
    data = json.loads(full_answer(**changes))
    for day in data["plan"]:
        day["minutes"] = 10
    return json.dumps(data, ensure_ascii=False)


class FakeCall:
    """appeler_gemini: insights answer for the insights schema, campaign answer otherwise."""

    def __init__(self, insights_answer=None, campaign_answer=None, error=None):
        self.insights_answer, self.campaign_answer, self.error = (
            insights_answer, campaign_answer, error)
        self.calls = []

    def __call__(self, client, prompt, schema=None, model=None):
        import json
        import types
        self.calls.append({"prompt": prompt, "schema": getattr(schema, "__name__", None)})
        if self.error is not None:
            raise self.error
        if getattr(schema, "__name__", "") == "InsightsDraft":
            return types.SimpleNamespace(text=json.dumps(self.insights_answer, ensure_ascii=False))
        return types.SimpleNamespace(text=self.campaign_answer)


class StrategyWorkflowPageTests(unittest.TestCase):

    setUp_page = page.StrategyLabPageTests.setUp
    setUp_base = page.StrategyLabPageTests.setUp_base
    click = page.StrategyLabPageTests.click
    analyse = page.StrategyLabPageTests.analyse
    save_default_profile = page.StrategyLabPageTests.save_default_profile
    page_text = page.StrategyLabPageTests.page_text
    expected_run = page.StrategyLabPageTests.expected_run

    def setUp(self):
        self.setUp_page()
        self.save_default_profile()
        self.store = {"A": saved("A", 12), "B": saved("B", 30)}

    def use_real_generation(self):
        # The regression set-up replaces generer_campagne: the guided path needs the real one.
        patcher = patch.object(test_gemini, "generer_campagne", REAL_GENERER)
        patcher.start()
        self.addCleanup(patcher.stop)

    def guided(self, at):
        at.checkbox(key="campagne_guidee").check().run()
        self.assertFalse(at.exception)
        return at

    def insights_answer(self):
        return good_draft(build_insights_input(self.expected_run()))

    # ---------- J5 in the page ----------

    def test_explanations_are_shown_for_the_current_diagnosis(self):
        fake = FakeCall(insights_answer=self.insights_answer())
        with patch.object(test_gemini, "appeler_gemini", fake):
            at = self.click(self.analyse(), EXPLAIN)
        self.assertEqual([c["schema"] for c in fake.calls], ["InsightsDraft"])
        text = self.page_text(at)
        self.assertIn("**Explications de l'IA**", text)
        self.assertIn("moteur ShopPilot", text)
        self.assertNotIn("2000", fake.calls[0]["prompt"])  # declared budget never sent

    def test_explanations_without_key_or_with_a_provider_error(self):
        with patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
            at = self.click(self.analyse(), EXPLAIN)
        self.assertTrue(any("GEMINI_API_KEY" in w.value for w in at.warning))
        self.assertIn("Strategy Lab : diagnostic et plan d'action",
                      [s.value for s in at.subheader])
        with patch.object(test_gemini, "appeler_gemini", FakeCall(error=TimeoutError())):
            at = self.click(self.analyse(), EXPLAIN)
        self.assertTrue(any("reste disponible" in w.value for w in at.warning))

    # ---------- J7 in the page ----------

    def test_default_campaign_path_is_unchanged(self):
        self.click(self.analyse(), GENERATE)
        self.assertEqual(len(self.campaign_calls), 1)
        self.assertNotIn("schema", self.campaign_calls[0])

    def test_guided_campaign_uses_the_strategy_and_is_displayed(self):
        self.use_real_generation()
        fake = FakeCall(campaign_answer=answer())
        with patch.object(test_gemini, "appeler_gemini", fake):
            at = self.click(self.guided(self.analyse()), GENERATE)
        self.assertEqual([c["schema"] for c in fake.calls], ["CampagneStrategique"])
        self.assertIn("ORIENTATIONS DU STRATEGY AGENT", fake.calls[0]["prompt"])
        self.assertIn("Budget maximum : 0 MAD.", fake.calls[0]["prompt"])
        text = self.page_text(at)
        self.assertIn("**Orientation stratégique de la campagne**", text)
        self.assertIn("Faire découvrir le sac", text)
        self.assertFalse(at.error)
        self.assertNotIn("Générez une campagne pour afficher", text)

    def test_guided_campaign_uses_validated_explanations(self):
        self.use_real_generation()
        fake = FakeCall(insights_answer=self.insights_answer(), campaign_answer=answer())
        with patch.object(test_gemini, "appeler_gemini", fake):
            at = self.click(self.analyse(), EXPLAIN)
            at = self.click(self.guided(at), GENERATE)
        self.assertEqual([c["schema"] for c in fake.calls], ["InsightsDraft", "CampagneStrategique"])
        self.assertIn("Priorités validées", fake.calls[1]["prompt"])
        self.assertIn("explications validées de l'IA", self.page_text(at))

    def test_guided_campaign_failure_is_shown_without_fallback(self):
        self.use_real_generation()
        fake = FakeCall(campaign_answer=answer(message_cle="Livraison gratuite partout."))
        with patch.object(test_gemini, "appeler_gemini", fake):
            at = self.click(self.guided(self.analyse()), GENERATE)
        self.assertEqual(len(fake.calls), 1)  # no second, older-style generation
        self.assertTrue(any("livraison" in e.value.lower() for e in at.error))
        self.assertTrue(any("Générez une campagne" in i.value for i in at.info))

    def test_incomplete_generation_is_refused(self):
        # The regression fake returns a campaign without the strategic fields.
        at = self.click(self.guided(self.analyse()), GENERATE)
        self.assertTrue(any("incomplète" in e.value for e in at.error))
        self.assertTrue(any("Générez une campagne" in i.value for i in at.info))

    def test_guided_campaign_needs_a_saved_diagnosis(self):
        self.stored_profile = None
        at = self.click(self.guided(self.analyse()), GENERATE)
        self.assertTrue(any("ne correspond pas au produit affiché" in e.value for e in at.error))


if __name__ == "__main__":
    unittest.main()
