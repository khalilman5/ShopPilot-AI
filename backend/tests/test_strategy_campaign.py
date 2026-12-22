"""J7: campaign generation driven by the strategy run (strategy/campaign_service.py).

Gemini is always mocked at test_gemini.appeler_gemini: the real prompt construction,
parsing and validation of generer_campagne run unchanged.
"""

import json
import types
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import test_gemini
from strategy import campaign_service as cs
from strategy import insights as ins
from strategy.models import BusinessProfile, ProductCandidate
from strategy.pipeline import StrategyRequest, run_strategy
from tests.test_strategy_insights import FakeLLM, answer_for

NOW = datetime(2026, 12, 22, 21, 0, tzinfo=timezone.utc)
A, B = "a" * 32, "b" * 32


def profile(**values):
    base = dict(business_name="Boutique Démo", objectives=("increase_sales", "increase_engagement"),
                objective_weights={"increase_sales": 3, "increase_engagement": 1},
                budget_mad=2750.0, available_minutes=300, city="Rabat", business_type="fashion",
                available_channels=("instagram",), target_customers="Jeunes femmes actives",
                has_physical_store=False, has_customer_contacts=False)
    base.update(values)
    return BusinessProfile(**base)


def run_for(stock_a=12, stock_b=5, price_a=250.0, products=True, **profile_values):
    candidates = (ProductCandidate(A, "Sac rose", 2.0, 3.0, 9.0, stock_a, 10.0, price_a),
                  ProductCandidate(B, "Sac noir", 1.0, 2.0, 8.0, stock_b, 2.0, 450.0))
    return run_strategy(StrategyRequest(
        profile=profile(**profile_values), candidates=candidates if products else (),
        simulation_week="2018-06-16", historical_prices={A: 49.0, B: 89.9}, generated_at=NOW))


ACTIONS = [("reel", "Filmer le sac porté à l'épaule sous plusieurs angles.", 60),
           ("autre", "Publier une photo en gros plan du sac sur le fil.", 30),
           ("story", "Publier une Story avec un sondage sur le style préféré.", 45),
           ("autre", "Répondre aux commentaires reçus sous le Reel.", 30),
           ("autre", "Épingler le Reel en haut du profil.", 15),
           ("autre", "Poser une question ouverte en légende d'une photo.", 30),
           ("autre", "Compter les comptes uniques ayant envoyé INFO.", 30)]


def answer(**changes):
    data = {
        "plan": [{"jour": d, "format": f, "action": a, "minutes": m, "cout_mad": 0}
                 for d, (f, a, m) in enumerate(ACTIONS, start=1)],
        "legende_reel": "Notre sac du jour, à porter à l'épaule.",
        "texte_story": "Quel style préférez-vous ?",
        "suivi_dm": "Compter une fois chaque compte.",
        "concept": "Faire découvrir le sac à travers la façon de le porter.",
        "message_cle": "Un sac à porter au quotidien.",
        "angle_contenu": "Montrer le sac porté, sans promesse sur ses caractéristiques.",
        "idee_reel": "Le sac porté à l'épaule, filmé sous plusieurs angles.",
        "idee_story": "Un sondage sur le style préféré des abonnées.",
    }
    data.update(changes)
    return json.dumps(data, ensure_ascii=False)


class FakeGemini:
    def __init__(self, *answers, error=None):
        self.answers, self.error, self.calls = list(answers), error, []

    def __call__(self, client, prompt, schema=None, model=None):
        self.calls.append({"prompt": prompt, "schema": schema})
        if self.error is not None:
            raise self.error
        return types.SimpleNamespace(text=self.answers.pop(0))


class ArgumentTests(unittest.TestCase):

    def test_context_is_the_application_text(self):
        run = run_for()
        score = run.result.ranked_products[0]
        text = cs.campaign_context(run.request.profile, run.result, score, run.request.candidates[0])
        self.assertEqual(text, "\n".join([
            "Entreprise : Boutique Démo", "Ville de la boutique : Rabat",
            "Produit recommandé : Sac rose", "Stock réel : 12",
            "Taux d'engagement Instagram du produit : 10.00 % (statistiques saisies par le commerçant)",
            "Objectifs commerciaux, par ordre d'importance : Augmenter les ventes (75%), "
            "Améliorer l'engagement Instagram (25%)"]))

    def test_arguments_follow_the_application_rules_and_never_carry_the_budget(self):
        args = cs.campaign_arguments(run_for())
        self.assertEqual(args["budget"], 0)
        self.assertEqual(args["temps_max"], 300)
        self.assertEqual(args["prix_mad"], 250.0)
        self.assertEqual(args["nom_produit"], "Sac rose")
        self.assertEqual(args["langue"], "français")
        self.assertNotIn("2750", json.dumps(args, ensure_ascii=False, default=str))
        self.assertIsNone(cs.campaign_arguments(run_for(price_a=49.0))["prix_mad"])
        self.assertIn("darija", cs.campaign_arguments(run_for(preferred_language="ary"))["langue"])

    def test_orientations_contain_no_figures(self):
        text, used = cs.strategy_orientations(run_for(stock_a=None))
        self.assertIn("ORIENTATIONS DU STRATEGY AGENT", text)
        self.assertIn("Promotion du produit retenu", text)
        lines = text.splitlines()[1:]
        self.assertFalse(any(ch.isdigit() for line in lines for ch in line))
        self.assertFalse(used)

    def test_validated_insights_are_used_only_for_the_same_report(self):
        run = run_for()
        insights = ins.generate_insights(run, FakeLLM(answer_for(run))).insights
        text, used = cs.strategy_orientations(run, insights)
        self.assertTrue(used)
        self.assertIn("Priorités validées", text)
        other = insights.model_copy(update={"report_id": "0" * 64})
        self.assertFalse(cs.strategy_orientations(run, other)[1])


class GenerationTests(unittest.TestCase):

    def generate(self, run, fake, **kwargs):
        with patch.object(test_gemini, "appeler_gemini", fake):
            return cs.generate_strategy_campaign(run, "client", generated_at=NOW, **kwargs)

    def test_generated_campaign_combines_python_decisions_and_validated_texts(self):
        run = run_for()
        fake = FakeGemini(answer())
        result = self.generate(run, fake)
        self.assertEqual(result.status, "generated", result.issues)
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(fake.calls[0]["schema"].__name__, "CampagneStrategique")
        prompt = fake.calls[0]["prompt"]
        self.assertIn("CHAMPS STRATÉGIQUES SUPPLÉMENTAIRES", prompt)
        self.assertIn("ORIENTATIONS DU STRATEGY AGENT", prompt)
        self.assertNotIn("2750", prompt)
        self.assertIn("Budget maximum : 0 MAD.", prompt)
        self.assertEqual(result.product_id, run.presented_product_id)
        self.assertEqual(result.mode, "promotion")
        self.assertEqual([o.objective for o in result.objectives],
                         ["increase_sales", "increase_engagement"])
        self.assertEqual(result.target_audience.basis, "assumption")
        self.assertEqual([c.channel_id for c in result.channels_executed], ["instagram"])
        self.assertEqual(result.reel.day, 1)
        self.assertEqual(result.story.day, 3)
        self.assertIn("INFO", result.reel.caption)
        self.assertEqual(result.call_to_action, test_gemini.APPEL_INFO["fr"])
        self.assertEqual(len(result.schedule), 7)
        self.assertEqual(result.total_cost_mad, 0)
        self.assertTrue(result.measurement)
        self.assertEqual(result.validation, {"valid": True, "issues": []})
        json.loads(result.model_dump_json())

    def test_strategic_fields_are_validated_like_drafts(self):
        run = run_for()
        result = self.generate(run, FakeGemini(answer(message_cle="Livraison gratuite partout.")))
        self.assertEqual(result.status, "rejected")
        self.assertIn(("message clé", "condition de livraison non confirmée"),
                      {(i.location, i.message) for i in result.issues})
        self.assertIsNone(result.concept)
        self.assertEqual(result.attempts, 1)

    def test_controlled_retry_only_when_asked(self):
        run = run_for()
        fake = FakeGemini(answer(concept="Nouvelle collection exclusive."), answer())
        result = self.generate(run, fake, max_attempts=2)
        self.assertEqual(result.status, "generated")
        self.assertEqual((len(fake.calls), result.attempts), (2, 2))
        fake = FakeGemini(answer(concept="Nouvelle collection."), answer(), answer())
        self.assertEqual(self.generate(run, fake, max_attempts=9).attempts, 2)  # capped

    def test_unknown_stock_never_claims_availability(self):
        run = run_for(stock_a=None)
        fake = FakeGemini(answer(legende_reel="Disponible dès maintenant !"))
        result = self.generate(run, fake)
        self.assertEqual(result.status, "rejected")
        self.assertIn("INCONNU", fake.calls[0]["prompt"])
        ok = self.generate(run, FakeGemini(answer()))
        self.assertEqual(ok.status, "generated")
        self.assertEqual(ok.call_to_action, test_gemini.APPEL_INFO["fr"])

    def test_full_stockout_is_a_follow_up_campaign_without_call_to_action(self):
        run = run_for(stock_a=0, stock_b=0)
        result = self.generate(run, FakeGemini(answer(
            legende_reel="Ce sac est en rupture : merci pour vos messages.",
            texte_story="Nous vous répondons en DM.")))
        self.assertEqual(result.status, "generated", result.issues)
        self.assertEqual(result.mode, "follow_up")
        self.assertIsNone(result.call_to_action)

    def test_provider_errors_are_reported_without_raw_text(self):
        from google.genai.errors import ServerError
        fake = FakeGemini(error=ServerError(400, {"error": {"message": "SECRET"}}))
        with patch.object(test_gemini.time, "sleep"):
            result = self.generate(run_for(), fake)
        self.assertEqual(result.status, "unavailable")
        self.assertNotIn("SECRET", result.message)
        self.assertEqual(result.error_type, "ServerError")

    def test_malformed_answer_is_rejected(self):
        result = self.generate(run_for(), FakeGemini('{"plan": []}'))
        self.assertEqual(result.status, "rejected")
        self.assertEqual(result.error_type, "ValidationError")

    def test_missing_information_and_empty_inputs(self):
        fake = FakeGemini(answer())
        result = self.generate(run_for(products=False), fake)
        self.assertEqual(result.status, "invalid_input")
        self.assertEqual(fake.calls, [])
        result = self.generate(run_for(available_minutes=0), fake)
        self.assertEqual(result.status, "invalid_input")
        self.assertEqual(fake.calls, [])
        no_audience = self.generate(run_for(target_customers=None), FakeGemini(answer()))
        self.assertIsNone(no_audience.target_audience)

    def test_default_campaign_generation_is_unchanged(self):
        prompts = []

        def fake(client, prompt, *extra, **kw):
            prompts.append((prompt, extra, kw))
            return types.SimpleNamespace(text=answer())

        with patch.object(test_gemini, "appeler_gemini", fake):
            campaign, minutes, cost = test_gemini.generer_campagne(
                None, "2018-06-16", 1, 2.0, budget=0, temps_max=300, stock_reel=3)
        self.assertEqual(type(campaign), test_gemini.Campagne)
        self.assertEqual(prompts[0][1:], ((), {}))  # called exactly as before
        self.assertNotIn("CHAMPS STRATÉGIQUES", prompts[0][0])
        self.assertFalse(hasattr(campaign, "concept"))


if __name__ == "__main__":
    unittest.main()
