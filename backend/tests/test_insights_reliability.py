"""Regression: AI explanations were rejected although they were correct.

Root causes reproduced with realistic, mocked model answers (no real Gemini call):
1. channel (and product) records had no citable id: a model citing "instagram" was
   refused as an unknown reference, and citing nothing as uncited;
2. a real number written rounded (47.73 -> "47,7") was refused as unsupported;
3. "les ventes sont simulées" was refused as a sales claim;
4. "réapprovisionnez X avant de le promouvoir" was refused as promoting an
   ineligible product.
Every legitimate check is still enforced (tests below).
"""

import json
import types
import unittest

from strategy import insights as ins
from strategy.campaign_service import generate_strategy_campaign
from tests.test_llm_adapter import FakeSDK, ReadTimeout
from tests.test_strategy_campaign import answer as campaign_answer
from tests.test_strategy_campaign import run_for as campaign_run
from tests.test_strategy_insights import FakeLLM, run_for
from tests.test_strategy_lab_app import Recorder

import strategy_lab_ui as lab


def realistic(run, **changes):
    """Written the way a model answers: bare ids, rounded numbers, French."""
    facts = ins.build_insights_input(run)
    products = facts["products"]
    selected = next((p for p in products if p["selected"]), products[0])
    draft = {
        "executive_summary": (
            f"Le {selected['commercial_name']} est retenu : il obtient le meilleur indice "
            f"stratégique ({selected['strategic_score']:.1f}/100). Les ventes sont simulées "
            "(simulation historique Olist), pas celles de votre boutique."),
        "diagnosis_explanation": "Votre objectif est d'augmenter les ventes ; les "
                                 "recommandations restent limitées par la simulation.",
        "products": [{"product_id": p["product_id"],
                      "explanation": (f"Indice {p['strategic_score']:.1f}/100. "
                                      + ("Retenu." if p["selected"] else "Non retenu.")),
                      "evidence_ids": [p["product_id"]]} for p in products],
        "opportunities": [{"text": o["statement"], "evidence_ids": [o["id"]]}
                          for o in facts["opportunities"]],
        "risks": [{"text": "Les ventes sont simulées : la demande réelle peut différer.",
                   "evidence_ids": [facts["risks"][0]["id"]] if facts["risks"] else
                   [facts["situation"][0]["id"]]}],
        "actions": [{"priority": 1, "action": "Publier le Reel du produit retenu sur Instagram.",
                     "reason": "C'est le canal couvert par la campagne.",
                     "evidence_ids": ["instagram"]}],
        "channels": [{"channel_id": c["channel_id"],
                      "explanation": f"{c['name']} : {c['level'].lower()}.",
                      "evidence_ids": [c["channel_id"]]} for c in facts["channels"]],
        "missing_information": [{"text": m["statement"], "evidence_ids": [m["id"]]}
                                for m in facts["missing_information"][:2]],
        "first_priority": "Lancez d'abord la campagne Instagram du produit retenu.",
        "review_conditions": [{"text": r["trigger"], "evidence_ids": [r["id"]]}
                              for r in facts["review_conditions"][:2]],
    }
    draft.update(changes)
    return draft


def outcome(run, draft, provider=None):
    provider = provider or FakeLLM(draft)
    return ins.generate_insights(run, provider), provider


class OriginalFailureTests(unittest.TestCase):

    def test_realistic_answer_is_accepted(self):
        run = run_for()
        result, provider = outcome(run, realistic(run))
        self.assertEqual(result.status, "generated", result.issues)
        self.assertEqual(len(provider.calls), 1)  # no retry for a valid answer
        channels = {c.channel_id: c.evidence_ids for c in result.insights.channels}
        self.assertEqual(channels["instagram"], ("channel.instagram",))  # normalised
        products = {p.product_id: p.evidence_ids for p in result.insights.products}
        self.assertTrue(all(ids == (f"product.{pid}",) for pid, ids in products.items()))
        self.assertIn("channel.<channel_id>", provider.calls[0][0])  # the prompt says so

    def test_each_root_cause_on_its_own(self):
        run = run_for()
        facts = ins.build_insights_input(run)
        ids = ins._allowed_ids(facts)
        self.assertIn("channel.instagram", ids)
        self.assertIn(f"product.{facts['products'][0]['product_id']}", ids)
        score = facts["products"][1]["strategic_score"]
        self.assertIn(round(score, 1), ins._fact_numbers(facts))
        draft = realistic(run, first_priority="Selon la simulation Olist, les ventes "
                                              "prévues sont plus élevées pour ce sac.")
        self.assertEqual(outcome(run, draft)[0].status, "generated")

    def test_json_in_a_markdown_fence_is_the_same_json(self):
        run = run_for()
        fenced = "```json\n" + json.dumps(realistic(run), ensure_ascii=False) + "\n```"
        self.assertEqual(outcome(run, fenced)[0].status, "generated")

    def test_restocking_advice_for_an_out_of_stock_product(self):
        run = run_for(stock_b=0)
        draft = realistic(run, first_priority="Réapprovisionnez le Sac noir avant de le promouvoir.")
        self.assertEqual(outcome(run, draft)[0].status, "generated")
        draft = realistic(run, first_priority="Dès que le Sac noir est réapprovisionné, mettez-le en avant.")
        self.assertEqual(outcome(run, draft)[0].status, "generated")


class StillRejectedTests(unittest.TestCase):

    def rejected(self, run, draft):
        with self.assertLogs("shoppilot.strategy.insights", "WARNING") as logs:
            result, provider = outcome(run, draft)
        self.assertEqual(result.status, "rejected")
        self.assertIsNone(result.insights)
        self.assertEqual(len(provider.calls), 1)
        self.assertTrue(any("[" in line for line in logs.output))  # detailed diagnostics
        return {i.code for i in result.issues}

    def test_unknown_evidence(self):
        run = run_for()
        draft = realistic(run)
        draft["channels"][0]["evidence_ids"] = ["canal.instagram"]
        draft["risks"][0]["evidence_ids"] = ["invented.fact"]
        self.assertIn("unknown_evidence", self.rejected(run, draft))
        draft = realistic(run)
        draft["channels"][0]["evidence_ids"] = []
        self.assertIn("uncited", self.rejected(run, draft))

    def test_unsupported_numbers(self):
        run = run_for()
        self.assertIn("unsupported_number", self.rejected(
            run, realistic(run, first_priority="Vous pouvez gagner 35 % de ventes.")))
        score = ins.build_insights_input(run)["products"][0]["strategic_score"]
        wrong = round(score + 0.5, 1)  # close to a real number, but not its rounding
        self.assertIn("unsupported_number", self.rejected(
            run, realistic(run, first_priority=f"Indice du produit : {wrong}/100.")))

    def test_missing_data_is_not_fabricated(self):
        run = run_for(stock_b=None)
        self.assertIn("unsupported_number", self.rejected(
            run, realistic(run, first_priority="Le Sac noir a 37 unités en stock.")))
        self.assertIn("unknown_stock_as_zero", self.rejected(
            run, realistic(run, diagnosis_explanation="Le Sac noir est en rupture.")))

    def test_ineligible_product_promotion(self):
        run = run_for(stock_b=0)
        self.assertIn("ineligible_promoted", self.rejected(
            run, realistic(run, first_priority="Mettez en avant le Sac noir cette semaine.")))

    def test_unqualified_sales_claims_and_customer_claims(self):
        run = run_for()
        self.assertIn("sales_claim", self.rejected(
            run, realistic(run, first_priority="Vos ventes ont augmenté grâce au Sac rose.")))
        self.assertIn("social_proof", self.rejected(
            run, realistic(run, first_priority="Le Sac rose est un best-seller adoré des clientes.")))

    def test_wrong_language(self):
        run = run_for(preferred_language="ary")
        self.assertIn("language", self.rejected(run, realistic(run)))
        french = run_for()
        self.assertEqual(outcome(french, realistic(french))[0].status, "generated")

    def test_selected_product_must_be_explained(self):
        run = run_for()
        draft = realistic(run)
        draft["products"] = draft["products"][1:]
        self.assertIn("missing_subject", self.rejected(run, draft))


class SafeFailureTests(unittest.TestCase):

    def assert_deterministic_kept(self, run, before):
        self.assertEqual(run.report().model_dump_json(), before)

    def test_invalid_json_missing_fields_and_unexpected_structure(self):
        run = run_for()
        before = run.report().model_dump_json()
        draft = realistic(run)
        missing = {k: v for k, v in draft.items() if k != "actions"}
        wrong = dict(draft, products="Sac rose")
        for text in ("{pas du json", json.dumps(missing), json.dumps(wrong), json.dumps([draft]),
                     "Voici la réponse : " + json.dumps(draft)):
            with self.subTest(text=text[:20]), self.assertLogs("shoppilot.strategy.insights", "WARNING"):
                result, _ = outcome(run, text)
                self.assertEqual((result.status, result.issues[0].code), ("rejected", "malformed"))
        self.assert_deterministic_kept(run, before)

    def test_timeout_unavailable_and_refusal(self):
        run = run_for()
        before = run.report().model_dump_json()
        from google.genai.errors import ServerError
        cases = [(FakeLLM(error=TimeoutError()), "timeout"),
                 (FakeLLM(error=ServerError(503, {"error": {"message": "SECRET"}})), "unavailable"),
                 (FakeLLM(""), "rejected"),  # model refusal: empty answer
                 (ins.GeminiStructuredLLM(FakeSDK(None)), "rejected")]  # refusal through the SDK
        for provider, status in cases:
            with self.subTest(status=status), self.assertLogs("shoppilot.strategy.insights", "WARNING"):
                result = ins.generate_insights(run, provider)
                self.assertEqual(result.status, status)
                self.assertIsNone(result.insights)
                self.assertNotIn("SECRET", result.model_dump_json())
                self.assertIn("reste disponible", result.message)
        self.assert_deterministic_kept(run, before)


class CampaignTests(unittest.TestCase):

    def test_campaign_works_without_and_with_explanations(self):
        run = campaign_run()
        sdk = FakeSDK(campaign_answer())
        without = generate_strategy_campaign(run, sdk, insights=None)
        self.assertEqual((without.status, without.insights_used), ("generated", False))
        valid = ins.generate_insights(run, FakeLLM(realistic(run))).insights
        self.assertIsNotNone(valid)
        with_insights = generate_strategy_campaign(run, FakeSDK(campaign_answer()), insights=valid)
        self.assertTrue(with_insights.insights_used)

    def test_rejected_explanations_never_reach_the_campaign(self):
        run = campaign_run()
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            rejected = ins.generate_insights(run, FakeLLM(realistic(
                run, first_priority="Proposez -30 % sur le Sac rose.")))
        self.assertIsNone(rejected.insights)
        sdk = FakeSDK(campaign_answer())
        result = generate_strategy_campaign(run, sdk, insights=rejected.insights)
        self.assertFalse(result.insights_used)
        self.assertNotIn("-30", sdk.requests[0]["contents"])


class InterfaceTests(unittest.TestCase):

    def test_rejected_explanation_is_clear_for_the_merchant_and_detailed_for_the_team(self):
        run = run_for()
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            result, _ = outcome(run, realistic(run, first_priority="Vous gagnerez 35 % de ventes."))
        recorder = Recorder()
        lab.render_insights(recorder, result)
        kinds = [kind for kind, _ in recorder.calls]
        self.assertEqual(kinds[0], "warning")
        self.assertIn("le diagnostic calculé reste disponible", recorder.calls[0][1])
        self.assertIn(("expander", "Détails pour l'équipe technique"), recorder.calls)
        self.assertIn("unsupported_number", recorder.text())
        self.assertNotIn("**Explications de l'IA**", recorder.text())

    def test_generated_explanation_is_shown_as_explaining_the_engine(self):
        run = run_for()
        result, _ = outcome(run, realistic(run))
        recorder = Recorder()
        lab.render_insights(recorder, result)
        self.assertIn("**Explications de l'IA**", recorder.text())
        self.assertIn("moteur ShopPilot", recorder.text())
        self.assertNotIn("Détails pour l'équipe technique", recorder.text())


if __name__ == "__main__":
    unittest.main()
