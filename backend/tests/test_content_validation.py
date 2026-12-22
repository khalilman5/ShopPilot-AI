"""J3a: reusable campaign text validation (strategy/content_validation.py).

The rules moved from test_gemini.py unchanged. A golden file, produced by the
implementation before the move on 20,000 generated campaigns (all 20,000 identical),
pins the behaviour of the historical interface.
"""

import json
import subprocess
import sys
import types
import unittest
from pathlib import Path

import test_gemini
from strategy import content_validation as cv
from strategy.content_validation import (
    ContentRules, ContentText, structure_issues, validate_campaign,
    validate_campaign_content, validate_texts,
)

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "tests" / "data" / "content_validation_golden.json"

ACTIONS = {
    1: "Tourner un Reel montrant le sac porté à l'épaule.",
    2: "Publier une photo du sac en gros plan sur le fil.",
    3: "Publier une Story avec un sondage sur le style préféré.",
    4: "Répondre aux commentaires reçus sous le Reel.",
    5: "Épingler le Reel en haut du profil.",
    6: "Partager une photo d'une cliente satisfaite, si une photo authentique et "
       "autorisée est disponible.",
    7: "Compter les comptes uniques ayant envoyé INFO.",
}
FORMATS = {1: "reel", 3: "story"}


def campaign(legende="Notre sac du jour.", story="Quel style préférez-vous ?", actions=None):
    actions = {**ACTIONS, **(actions or {})}
    plan = [types.SimpleNamespace(jour=d, action=actions[d],
                                  format=FORMATS.get(d, "autre"), minutes=10, cout_mad=0)
            for d in range(1, 8)]
    return types.SimpleNamespace(plan=plan, legende_reel=legende, texte_story=story,
                                 suivi_dm="Compter une fois chaque compte.")


class GoldenCompatibilityTests(unittest.TestCase):

    def test_historical_interface_matches_the_pre_move_results(self):
        cases = json.loads(GOLDEN.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(cases), 100)
        for index, case in enumerate(cases):
            plan = [types.SimpleNamespace(jour=d, action=a, format="autre", minutes=10, cout_mad=0)
                    for d, a in enumerate(case["plan"], start=1)]
            camp = types.SimpleNamespace(plan=plan, legende_reel=case["legende_reel"],
                                         texte_story=case["texte_story"])
            with self.subTest(case=index):
                self.assertEqual(test_gemini.verifier_campagne(camp, **case["args"]),
                                 case["expected"])

    def test_golden_file_covers_every_rule_family_and_valid_cases(self):
        cases = json.loads(GOLDEN.read_text(encoding="utf-8"))
        messages = {m.split(" : ", 1)[1] for c in cases for m in c["expected"]}
        self.assertGreaterEqual(len(messages), 20)
        self.assertTrue(any(not c["expected"] for c in cases))

    def test_test_gemini_reexports_the_same_objects(self):
        for name in ("verifier_campagne", "verifier_variete", "_LIVRAISON", "_affirme",
                     "_phrases", "_MONTANT", "structure_issues"):
            self.assertIs(getattr(test_gemini, name), getattr(cv, name))

    def test_module_imports_neither_gemini_nor_streamlit(self):
        code = ("import sys, strategy.content_validation; "
                "print(any(m.split('.')[0] in ('google','streamlit','test_gemini','dotenv') "
                "for m in sys.modules))")
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                             text=True, check=True)
        self.assertEqual(out.stdout.strip(), "False")


class StructuredValidationTests(unittest.TestCase):

    def test_valid_campaign(self):
        result = validate_campaign(campaign(), ContentRules(stock_reel=3), temps_max=200,
                                   budget=0)
        self.assertTrue(result.valid)
        self.assertEqual(result.to_dict(), {"valid": True, "issues": []})

    def test_invalid_content_has_codes_locations_and_original_messages(self):
        camp = campaign(legende="Livraison gratuite partout au Maroc, -20% aujourd'hui !")
        result = validate_campaign_content(camp, ContentRules(stock_reel=3))
        codes = {i.code for i in result.issues}
        self.assertTrue({"delivery", "discount"} <= codes, codes)
        self.assertTrue(all(i.location == "légende du Reel" for i in result.issues))
        self.assertEqual(result.messages(), test_gemini.verifier_campagne(camp, stock_reel=3))
        json.dumps(result.to_dict(), ensure_ascii=False)

    def test_unsupported_claims(self):
        cases = {
            "social_proof": "Nos clientes adorent ce sac, 5 étoiles !",
            "sales_claim": "Déjà 200 sacs vendus ce mois-ci.",
            "scarcity": "Dernières pièces, stock limité !",
            "product_feature": "Un sac en cuir véritable.",
            "price_not_confirmed": "Seulement 199 MAD.",
            "technical_reference": "Référence " + "a" * 32,
        }
        for code, text in cases.items():
            with self.subTest(code=code):
                result = validate_texts([ContentText("légende", text, False)],
                                        ContentRules(stock_reel=3))
                self.assertIn(code, {i.code for i in result.issues})

    def test_unknown_and_zero_stock_refuse_availability_claims(self):
        text = [ContentText("légende", "Disponible dès maintenant en boutique en ligne.", False)]
        for stock in (None, 0):
            with self.subTest(stock=stock):
                result = validate_texts(text, ContentRules(stock_reel=stock))
                self.assertIn("availability", {i.code for i in result.issues})
        self.assertNotIn("availability",
                         {i.code for i in validate_texts(text, ContentRules(stock_reel=4)).issues})

    def test_conditions_are_admitted_in_actions_only(self):
        text = "Partager une photo d'une cliente satisfaite, si une photo authentique est disponible."
        rules = ContentRules(stock_reel=3)
        self.assertTrue(validate_texts([ContentText("jour 2", text, True)], rules).valid)
        self.assertFalse(validate_texts([ContentText("légende", text, False)], rules).valid)

    def test_confirmed_price_and_known_facts(self):
        rules = ContentRules(stock_reel=3, prix_mad=120.0, informations_connues="Sac rose")
        self.assertTrue(validate_texts([ContentText("légende", "Notre sac rose à 120 MAD.", False)],
                                       rules).valid)
        wrong = validate_texts([ContentText("légende", "Notre sac rose à 99 MAD.", False)], rules)
        self.assertEqual([i.code for i in wrong.issues], ["price_mismatch"])

    def test_empty_content(self):
        result = validate_texts([ContentText("légende", "   ", False),
                                 ContentText("story", "", False)], ContentRules())
        self.assertEqual([i.code for i in result.issues], ["empty_text", "empty_text"])
        # The historical interface keeps its behaviour: no empty-text rule.
        self.assertEqual(test_gemini.verifier_campagne(campaign(legende="  ")), [])

    def test_missing_fields(self):
        camp = types.SimpleNamespace(plan=[], legende_reel=None, texte_story="Texte")
        result = validate_campaign(camp, ContentRules(), temps_max=100, budget=0)
        self.assertEqual({(i.code, i.message) for i in result.issues},
                         {("missing_field", "champ manquant : plan"),
                          ("missing_field", "champ manquant : legende_reel")})

    def test_inconsistent_structure_uses_generer_campagne_messages(self):
        camp = campaign()
        camp.plan[1].format = "reel"  # two Reels
        camp.plan[6].format = "story"  # publication on day 7
        camp.plan[0].minutes = 500
        issues = structure_issues(camp, temps_max=100, budget=0)
        self.assertEqual([i.code for i in issues], ["formats", "day_7", "limits"])
        self.assertEqual(issues[0].message,
                         "Le plan doit contenir exactement un Reel et une Story.")
        camp = campaign()
        camp.plan[6].jour = 6
        self.assertEqual(structure_issues(camp, temps_max=100, budget=0)[0].code, "days")

    def test_boundaries(self):
        camp = campaign()
        total = sum(a.minutes for a in camp.plan)
        self.assertEqual(structure_issues(camp, temps_max=total, budget=0), [])
        self.assertEqual([i.code for i in structure_issues(camp, temps_max=total - 1, budget=0)],
                         ["limits"])
        camp.plan[2].cout_mad = 1
        self.assertEqual([i.code for i in structure_issues(camp, temps_max=total, budget=0)],
                         ["limits"])
        self.assertEqual([i.code for i in validate_campaign_content(
            campaign(actions={2: ACTIONS[1]}), ContentRules()).issues], ["repeated_actions"])

    def test_duplicates_are_removed_like_before(self):
        text = "Livraison gratuite. Livraison rapide."
        result = validate_texts([ContentText("légende", text, False)], ContentRules(stock_reel=3))
        self.assertEqual(result.messages(), ["légende : condition de livraison non confirmée"])


if __name__ == "__main__":
    unittest.main()
