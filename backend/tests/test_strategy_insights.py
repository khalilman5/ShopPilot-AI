"""J5: LLM explanations of the deterministic strategy (strategy/insights.py).

Every provider is a mock: no API key and no network are used.
"""

import json
import subprocess
import sys
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from strategy import insights as ins
from strategy.models import BusinessProfile, ProductCandidate
from strategy.pipeline import StrategyRequest, run_strategy

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 22, 20, 0, tzinfo=timezone.utc)
A, B = "a" * 32, "b" * 32


def profile(**values):
    base = dict(business_name="Boutique Démo", objectives=("increase_sales",),
                objective_weights={"increase_sales": 5}, budget_mad=2750.0,
                available_minutes=450, city="Rabat", business_type="fashion",
                available_channels=("instagram",), target_customers="Jeunes femmes actives",
                has_physical_store=False, has_customer_contacts=False,
                description="Sacs <b>tendance</b> à Rabat.")
    base.update(values)
    return BusinessProfile(**base)


def run_for(stock_a=12, stock_b=5, products=True, **profile_values):
    candidates = (ProductCandidate(A, "Sac rose", 2.0, 3.0, 9.0, stock_a, 10.0, 250.0),
                  ProductCandidate(B, "Sac noir", 1.0, 2.0, 8.0, stock_b, 2.0, 450.0))
    return run_strategy(StrategyRequest(
        profile=profile(**profile_values), candidates=candidates if products else (),
        simulation_week="2018-06-16", historical_prices={A: 49.0, B: 89.9}, generated_at=NOW))


def good_draft(facts, **changes):
    """A careful answer: only facts' identifiers, no new number."""
    any_id = (facts["situation"] or facts["business_facts"])[0]["id"]

    def cite(items):
        return [items[0]["id"]] if items else [any_id]

    products = []
    for p in facts["products"]:
        if p["selected"]:
            text = "Retenu : meilleur indice parmi les produits éligibles."
        elif not p["eligible_for_promotion"]:
            text = "Non éligible : il ne faut pas le promouvoir pour l'instant."
        else:
            text = "Non retenu : son indice est plus faible que celui du produit retenu."
        products.append({"product_id": p["product_id"], "explanation": text,
                         "evidence_ids": cite(p["facts"])})
    draft = {
        "executive_summary": "Le produit retenu est expliqué ci-dessous ; la demande vient "
                             "d'une simulation Olist, pas de vos ventes.",
        "diagnosis_explanation": "Les recommandations reposent en partie sur une simulation.",
        "products": products,
        "opportunities": [{"text": o["statement"], "evidence_ids": [o["id"]]}
                          for o in facts["opportunities"]],
        "risks": [{"text": o["statement"], "evidence_ids": [o["id"]]} for o in facts["risks"]],
        "actions": [{"priority": 1, "action": "Préparer le Reel du produit retenu sur Instagram.",
                     "reason": "Instagram est le canal déjà couvert par la campagne.",
                     "evidence_ids": [any_id]}],
        "channels": [{"channel_id": c["channel_id"], "explanation": f"{c['name']} : {c['level']}.",
                      "evidence_ids": [any_id]} for c in facts["channels"]],
        "missing_information": [{"text": m["statement"], "evidence_ids": [m["id"]]}
                                for m in facts["missing_information"][:2]],
        "first_priority": "Commencez par la campagne Instagram du produit retenu.",
        "review_conditions": [{"text": r["trigger"], "evidence_ids": [r["id"]]}
                              for r in facts["review_conditions"]],
    }
    draft.update(changes)
    return draft


class FakeLLM:
    model_name = "fake-model"

    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.calls = answer, error, []

    def generate_json(self, prompt, schema):
        self.calls.append((prompt, schema))
        if self.error is not None:
            raise self.error
        answer = self.answer
        return answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)


def answer_for(run, **changes):
    return good_draft(ins.build_insights_input(run), **changes)


class InputTests(unittest.TestCase):

    def test_budget_is_never_given_to_the_llm(self):
        run = run_for()
        facts = ins.build_insights_input(run)
        text = json.dumps(facts, ensure_ascii=False)
        self.assertNotIn("budget", text.lower())
        self.assertNotIn("2750", text)
        self.assertNotIn(ins.BUDGET_EVIDENCE, ins._allowed_ids(facts))
        prompt = ins.build_insights_prompt(facts)
        self.assertNotIn("2750", prompt)

    def test_facts_come_from_the_run_and_data_cannot_escape_its_block(self):
        run = run_for()
        facts = ins.build_insights_input(run)
        self.assertEqual(facts["report_id"], run.report().report_id)
        self.assertEqual([p["product_id"] for p in facts["products"]],
                         [a.product_id for a in run.diagnosis.products])
        prompt = ins.build_insights_prompt(facts)
        self.assertIn("<donnees_strategie>", prompt)
        self.assertNotIn("<b>", prompt)
        self.assertIn("simulation historique Olist", prompt)

    def test_unknown_stock_is_stated_as_unknown(self):
        facts = ins.build_insights_input(run_for(stock_b=None))
        self.assertIn("Un stock non renseigné est inconnu, il n'est pas égal à zéro.",
                      facts["constraints"])


class GenerationTests(unittest.TestCase):

    def test_valid_answer_gives_insights_with_python_decisions(self):
        run = run_for()
        before = run.report().model_dump_json()
        provider = FakeLLM(answer_for(run))
        outcome = ins.generate_insights(run, provider, generated_at=NOW)
        self.assertEqual(outcome.status, "generated", outcome.issues)
        self.assertEqual(len(provider.calls), 1)
        self.assertIs(provider.calls[0][1], ins.InsightsDraft)
        result = outcome.insights
        self.assertEqual(result.selected_product_id, run.diagnosis.selected_product_id)
        self.assertEqual(result.presented_product_id, run.presented_product_id)
        self.assertEqual([(p.product_id, p.rank, p.selected, p.eligible_for_promotion)
                          for p in result.products],
                         [(a.product_id, a.rank, a.selected, a.eligible_for_promotion)
                          for a in run.diagnosis.products])
        self.assertEqual([(c.channel_id, c.role) for c in result.channels],
                         [(r.channel_id, r.role) for r in run.plan.channel_roles])
        self.assertEqual(result.model, "fake-model")
        self.assertEqual(run.report().model_dump_json(), before)  # run untouched
        data = json.loads(outcome.model_dump_json())
        self.assertEqual(data["insights"]["generated_by"], "llm")
        self.assertIn("moteur ShopPilot", data["insights"]["notice"])

    def test_llm_order_does_not_change_the_deterministic_order(self):
        run = run_for()
        draft = answer_for(run)
        draft["products"].reverse()
        outcome = ins.generate_insights(run, FakeLLM(draft))
        self.assertEqual([p.rank for p in outcome.insights.products], [1, 2])

    def test_disabled_without_provider(self):
        outcome = ins.generate_insights(run_for(), None)
        self.assertEqual(outcome.status, "disabled")
        self.assertIsNone(outcome.insights)

    def test_empty_catalogue_makes_no_call(self):
        provider = FakeLLM({})
        outcome = ins.generate_insights(run_for(products=False), provider)
        self.assertEqual(outcome.status, "invalid_input")
        self.assertEqual(provider.calls, [])

    def test_timeout(self):
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            outcome = ins.generate_insights(run_for(), FakeLLM(error=TimeoutError("slow")))
        self.assertEqual(outcome.status, "timeout")
        self.assertIn("reste disponible", outcome.message)

    def test_provider_unavailable_never_shows_raw_errors(self):
        from google.genai.errors import ServerError
        error = ServerError(503, {"error": {"message": "SECRET overloaded"}})
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            outcome = ins.generate_insights(run_for(), FakeLLM(error=error))
        self.assertEqual(outcome.status, "unavailable")
        self.assertNotIn("SECRET", outcome.message)
        self.assertEqual(outcome.error_type, "ServerError")
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            other = ins.generate_insights(run_for(), FakeLLM(error=RuntimeError("SECRET")))
        self.assertEqual(other.status, "unavailable")
        self.assertNotIn("SECRET", other.message)

    def test_malformed_and_empty_answers(self):
        for answer in ("not json", "", json.dumps({"executive_summary": "x"})):
            with self.subTest(answer=answer[:10]), \
                    self.assertLogs("shoppilot.strategy.insights", "WARNING"):
                outcome = ins.generate_insights(run_for(), FakeLLM(answer))
                self.assertEqual(outcome.status, "rejected")
                self.assertEqual([i.code for i in outcome.issues], ["malformed"])


class ValidationTests(unittest.TestCase):

    def rejected(self, run, draft):
        provider = FakeLLM(draft)
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            outcome = ins.generate_insights(run, provider)
        self.assertEqual(outcome.status, "rejected")
        self.assertIsNone(outcome.insights)
        self.assertEqual(len(provider.calls), 1)  # no hidden retry
        return {i.code for i in outcome.issues}

    def test_unknown_and_missing_references(self):
        run = run_for()
        draft = answer_for(run)
        draft["risks"] = [{"text": "Risque inventé.", "evidence_ids": ["invented.fact"]},
                          {"text": "Risque sans source.", "evidence_ids": []}]
        self.assertTrue({"unknown_evidence", "uncited"} <= self.rejected(run, draft))

    def test_unsupported_numbers(self):
        run = run_for()
        draft = answer_for(run, executive_summary="Vos ventes peuvent augmenter de 35 %.")
        self.assertIn("unsupported_number", self.rejected(run, draft))
        darija = answer_for(run, first_priority="Commencez par ٣٥ publications.")
        self.assertIn("unsupported_number", self.rejected(run, darija))

    def test_numbers_from_the_facts_are_accepted(self):
        run = run_for()
        facts = ins.build_insights_input(run)
        score = facts["products"][0]["strategic_score"]
        draft = good_draft(facts, executive_summary=f"Indice du produit retenu : {score:.1f}/100.")
        self.assertEqual(ins.generate_insights(run, FakeLLM(draft)).status, "generated")

    def test_products_and_channels_must_match_the_engine(self):
        run = run_for()
        draft = answer_for(run)
        draft["products"] = draft["products"][:1] + [
            {"product_id": "c" * 32, "explanation": "Inventé.", "evidence_ids": ["situation.objectives"]}]
        draft["channels"] = draft["channels"][1:] + draft["channels"][1:2]
        codes = self.rejected(run, draft)
        self.assertTrue({"unknown_subject", "missing_subject", "duplicate_subject"} <= codes, codes)

    def test_ineligible_product_is_never_promoted(self):
        run = run_for(stock_b=0)
        draft = answer_for(run)
        draft["actions"] = [{"priority": 1, "action": "Mettre en avant le Sac noir cette semaine.",
                             "reason": "Il plaît.", "evidence_ids": [f"product.{B}.stock"]}]
        self.assertIn("ineligible_promoted", self.rejected(run, draft))
        draft["actions"][0]["action"] = "Ne pas promouvoir le Sac noir tant qu'il est en rupture."
        self.assertEqual(ins.generate_insights(run, FakeLLM(draft)).status, "generated")

    def test_unknown_stock_is_not_a_stockout(self):
        run = run_for(stock_b=None)
        draft = answer_for(run, diagnosis_explanation="Le Sac noir est en rupture.")
        self.assertIn("unknown_stock_as_zero", self.rejected(run, draft))

    def test_content_rules_apply_to_advice(self):
        run = run_for()
        cases = {
            "discount": "Proposez -20 % sur le Sac rose.",
            "social_proof": "Vos clientes adorent ce sac, 5 étoiles.",
            "delivery": "Annoncez la livraison gratuite.",
            "technical_reference": f"Le produit {A} est retenu.",
            "paid_promotion": "Lancez une publicité payante.",
        }
        for code, text in cases.items():
            with self.subTest(code=code):
                self.assertIn(code, self.rejected(run, answer_for(run, first_priority=text)))

    def test_requested_language(self):
        run = run_for(preferred_language="ary")
        self.assertIn("language", self.rejected(run, answer_for(run)))
        arabic = "المنتوج المختار هو الأحسن بين المنتوجات المؤهلة"
        draft = answer_for(run, executive_summary=arabic, diagnosis_explanation=arabic,
                           first_priority=arabic)
        self.assertEqual(ins.generate_insights(run, FakeLLM(draft)).status, "generated")

    def test_duplicate_priorities(self):
        run = run_for()
        action = answer_for(run)["actions"][0]
        draft = answer_for(run, actions=[action, dict(action, action="Autre action utile.")])
        self.assertIn("duplicate_priority", self.rejected(run, draft))


class AdapterTests(unittest.TestCase):

    def test_gemini_adapter_reuses_the_existing_call(self):
        import test_gemini
        seen = {}

        def fake(client, prompt, schema=None, model=None):
            seen.update(client=client, schema=schema, model=model)
            return types.SimpleNamespace(text='{"ok": true}')

        with patch.object(test_gemini, "appeler_gemini", fake):
            llm = ins.GeminiStructuredLLM("client")
            self.assertEqual(llm.generate_json("prompt", ins.InsightsDraft), '{"ok": true}')
        self.assertEqual(seen, {"client": "client", "schema": ins.InsightsDraft,
                                "model": test_gemini.MODELE})

    def test_campaign_call_keeps_its_default_schema_and_model(self):
        import test_gemini
        calls = []
        client = types.SimpleNamespace(models=types.SimpleNamespace(
            generate_content=lambda **kw: calls.append(kw) or "response"))
        self.assertEqual(test_gemini.appeler_gemini(client, "p"), "response")
        self.assertEqual(calls[0]["model"], test_gemini.MODELE)
        self.assertIs(calls[0]["config"]["response_schema"], test_gemini.Campagne)

    def test_module_needs_neither_streamlit_nor_gemini(self):
        code = ("import sys, strategy.insights; "
                "print(sorted({m.split('.')[0] for m in sys.modules} & "
                "{'streamlit','google','test_gemini','dotenv'}))")
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                             text=True, check=True)
        self.assertEqual(out.stdout.strip(), "[]")


if __name__ == "__main__":
    unittest.main()
