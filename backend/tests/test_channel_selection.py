"""Marketing channel selection tests. All profiles are mock data."""

import itertools
import os
import random
import subprocess
import sys
import unittest
from pathlib import Path
from dataclasses import replace

from strategy.channels import (
    CHANNEL_CATALOGUE,
    DEFAULT_CONFIG,
    LEVEL_ORDER,
    ChannelScoringConfig,
    round_half_up,
    select_channels,
)
from strategy.models import BUSINESS_TYPES, CHANNELS, OBJECTIVES, BusinessProfile

ALL = ("increase_sales", "clear_stock", "increase_engagement")


def profile(**values):
    return BusinessProfile("Mock", **values)


def by_id(result):
    return {r.channel_id: r for r in result.recommendations}


def ranking(result):
    return [r.channel_id for r in result.recommendations]


class CatalogueTests(unittest.TestCase):

    def test_every_channel_is_described_once(self):
        self.assertEqual(sorted(c.channel_id for c in CHANNEL_CATALOGUE), sorted(CHANNELS))
        for channel in CHANNEL_CATALOGUE:
            with self.subTest(channel.channel_id):
                for text in (channel.name, channel.first_action):
                    self.assertTrue(text.strip())
                for items in (channel.activities, channel.resources,
                              channel.advantages, channel.limitations):
                    self.assertTrue(items)

    def test_prerequisites_are_declared(self):
        channels = {c.channel_id: c for c in CHANNEL_CATALOGUE}
        self.assertTrue(channels["email"].requires_contact_list)
        self.assertTrue(channels["in_store"].requires_physical_store)
        self.assertEqual(
            [c.channel_id for c in CHANNEL_CATALOGUE
             if c.requires_contact_list or c.requires_physical_store],
            ["email", "in_store"])

    def test_no_invented_performance_figures(self):
        for channel in CHANNEL_CATALOGUE:
            texts = channel.advantages + channel.limitations + (channel.first_action,)
            for text in texts:
                with self.subTest(text):
                    self.assertNotIn("%", text)
                    for word in ("garanti", "conversion", "taux"):
                        self.assertNotIn(word, text.lower())

    def test_invalid_channel_definitions_are_rejected(self):
        base = CHANNEL_CATALOGUE[0]
        for values in (
            {"channel_id": "radio"},
            {"objective_support": {"increase_sales": "strong"}},
            {"objective_support": {**base.objective_support, "clear_stock": "great"}},
            {"suited_types": ("bank",)},
            {"less_suited_types": ("fashion",)},
            {"minimum_minutes": 200},
        ):
            with self.subTest(values), self.assertRaises(ValueError):
                replace(base, **values)

    def test_invalid_configurations_are_rejected(self):
        for values in (
            {"weights": {"objectives": 1, "time": 1}},
            {"weights": {"objectives": 0, "business_type": 1, "time": 1}},
            {"weights": {"objectives": 1, "business_type": -1, "time": 1}},
            {"priority_threshold": 40},
            {"max_priority_channels": 0},
        ):
            with self.subTest(values), self.assertRaises(ValueError):
                ChannelScoringConfig(**values)


class ScoringTests(unittest.TestCase):

    def test_default_weights(self):
        self.assertEqual(dict(DEFAULT_CONFIG.weights),
                         {"objectives": 0.5, "business_type": 0.25, "time": 0.25})

    def test_score_is_the_documented_weighted_average(self):
        result = by_id(select_channels(profile(business_type="fashion", available_minutes=450)))
        # Instagram: objectives (100 + 50 + 100) / 3, suited type, regular time.
        self.assertEqual(result["instagram"].suitability_score, round(0.5 * 250 / 3 + 25 + 25))
        # E-mail: (50 + 100 + 0) / 3, neutral type, regular time = 62.5, rounded half up.
        self.assertEqual(result["email"].suitability_score, 63)

    def test_business_type_changes_the_ranking(self):
        fashion = by_id(select_channels(profile(business_type="fashion")))
        food = by_id(select_channels(profile(business_type="food")))

        self.assertGreater(fashion["tiktok"].suitability_score, food["tiktok"].suitability_score)
        self.assertGreater(food["whatsapp"].suitability_score, fashion["whatsapp"].suitability_score)

    def test_objectives_change_the_ranking(self):
        engagement = by_id(select_channels(profile(objectives=("increase_engagement",))))
        clearance = by_id(select_channels(profile(objectives=("clear_stock",))))

        self.assertGreater(engagement["instagram"].suitability_score,
                           engagement["whatsapp"].suitability_score)
        self.assertGreater(clearance["whatsapp"].suitability_score,
                           clearance["instagram"].suitability_score)

    def test_objective_weights_are_respected(self):
        def score(sales, engagement):
            return by_id(select_channels(profile(
                objectives=("increase_sales", "increase_engagement"),
                objective_weights={"increase_sales": sales, "increase_engagement": engagement},
            )))["whatsapp"].suitability_score

        self.assertGreater(score(9, 1), score(1, 9))

    def test_weekly_time(self):
        def channel(minutes):
            return by_id(select_channels(profile(available_minutes=minutes)))["tiktok"]

        regular, minimal, short = channel(180), channel(90), channel(89)
        self.assertEqual(regular.criterion_scores["time"], 100)
        self.assertEqual(minimal.criterion_scores["time"], 50)
        self.assertEqual(short.criterion_scores["time"], 0)
        self.assertEqual(short.level, "secondaire")
        self.assertTrue(any("Temps insuffisant" in t for t in short.limitations))

    def test_scores_are_whole_numbers_between_0_and_100(self):
        for business_type in (None, *BUSINESS_TYPES):
            for minutes in (0, 30, 100, 1000):
                for rec in select_channels(profile(
                        business_type=business_type, available_minutes=minutes)).recommendations:
                    self.assertIsInstance(rec.suitability_score, int)
                    self.assertTrue(0 <= rec.suitability_score <= 100)


class UsageTests(unittest.TestCase):
    """Channels already used are shown but never change the score."""

    def test_usage_never_changes_scores_or_ranking(self):
        reference = select_channels(profile(business_type="beauty"))
        for channels in (None, (), ("tiktok",), ("email", "facebook"), CHANNELS):
            result = select_channels(profile(business_type="beauty", available_channels=channels))
            with self.subTest(channels):
                self.assertEqual(ranking(result), ranking(reference))
                self.assertEqual(
                    [r.suitability_score for r in result.recommendations],
                    [r.suitability_score for r in reference.recommendations])
                self.assertEqual(
                    [r.level for r in result.recommendations],
                    [r.level for r in reference.recommendations])

    def test_usage_is_described(self):
        unknown = by_id(select_channels(profile()))
        none = by_id(select_channels(profile(available_channels=())))
        some = by_id(select_channels(profile(available_channels=("instagram",))))

        self.assertEqual(unknown["instagram"].usage, "unknown")
        self.assertIn("Canaux déjà utilisés non renseignés.", unknown["instagram"].missing_information)
        self.assertEqual(none["instagram"].usage, "not_used")
        self.assertEqual(some["instagram"].usage, "used")
        self.assertEqual(some["tiktok"].usage, "not_used")
        self.assertEqual(some["instagram"].usage_label, "Déjà utilisé")

    def test_no_current_channel_still_gives_recommendations(self):
        result = select_channels(profile(available_channels=(), business_type="fashion"))
        self.assertTrue(result.by_level("prioritaire"))
        self.assertTrue(any("aucun canal" in n for n in result.notes))


class FeasibilityTests(unittest.TestCase):

    def test_missing_prerequisite_means_not_suitable_now(self):
        result = by_id(select_channels(profile(
            has_physical_store=False, has_customer_contacts=False)))

        for channel in ("email", "in_store"):
            with self.subTest(channel):
                self.assertEqual(result[channel].feasibility, "not_feasible")
                self.assertEqual(result[channel].level_label, "Non adapté actuellement")
        self.assertIn("liste de contacts", result["email"].limitations[0])

    def test_unknown_prerequisite_means_to_verify(self):
        result = by_id(select_channels(profile()))

        for channel in ("email", "in_store"):
            with self.subTest(channel):
                self.assertEqual(result[channel].level_label, "À vérifier")
                self.assertIn("à vérifier", result[channel].missing_information[0])

    def test_available_prerequisite_is_assessed_normally(self):
        result = by_id(select_channels(profile(
            has_physical_store=True, has_customer_contacts=True, business_type="food")))

        self.assertEqual(result["in_store"].feasibility, "feasible")
        self.assertIn(result["in_store"].level, ("prioritaire", "recommande"))

    def test_feasibility_never_changes_the_suitability_score(self):
        scores = {
            answer: by_id(select_channels(profile(
                has_physical_store=answer, has_customer_contacts=answer)))
            for answer in (True, False, None)
        }
        for channel in ("email", "in_store"):
            self.assertEqual(
                {scores[a][channel].suitability_score for a in scores}, {
                    scores[True][channel].suitability_score})

    def test_other_channels_need_no_prerequisite(self):
        result = by_id(select_channels(profile(
            has_physical_store=False, has_customer_contacts=False)))
        for channel in ("instagram", "tiktok", "facebook", "whatsapp"):
            self.assertEqual(result[channel].feasibility, "feasible")


class LevelTests(unittest.TestCase):

    def test_thresholds(self):
        for rec in select_channels(profile(
                business_type="general_retail", available_minutes=1000,
                has_physical_store=True, has_customer_contacts=True)).recommendations:
            with self.subTest(rec.channel_id):
                if rec.level == "prioritaire":
                    self.assertGreaterEqual(rec.suitability_score, 70)
                elif rec.level == "recommande":
                    self.assertGreaterEqual(rec.suitability_score, 50)
                else:
                    self.assertEqual(rec.level, "secondaire")
                    self.assertLess(rec.suitability_score, 50)

    def test_weekly_time_limits_the_number_of_priority_channels(self):
        for minutes, limit in ((59, 1), (60, 2), (179, 2), (180, 3), (5000, 3)):
            result = select_channels(profile(
                available_minutes=minutes, business_type="general_retail",
                has_physical_store=True, has_customer_contacts=True))
            with self.subTest(minutes):
                self.assertEqual(result.priority_limit, limit)
                self.assertLessEqual(len(result.by_level("prioritaire")), limit)

    def test_strong_channel_beyond_the_limit_is_recommended_and_explained(self):
        result = select_channels(profile(
            available_minutes=50, business_type="food", has_physical_store=True))
        demoted = [r for r in result.by_level("recommande") if r.suitability_score >= 70]

        self.assertEqual(len(result.by_level("prioritaire")), 1)
        self.assertTrue(demoted)
        self.assertIn("Non prioritaire pour l'instant", demoted[0].limitations[0])

    def test_results_are_ordered_by_level_then_score(self):
        result = select_channels(profile(business_type="fashion"))
        keys = [(LEVEL_ORDER.index(r.level), -r.suitability_score) for r in result.recommendations]
        self.assertEqual(keys, sorted(keys))


class MissingInformationTests(unittest.TestCase):

    def test_unknown_business_type_is_excluded_not_penalised(self):
        unknown = by_id(select_channels(profile()))["instagram"]

        self.assertIsNone(unknown.criterion_scores["business_type"])
        self.assertNotIn("business_type", unknown.weights_used)
        self.assertAlmostEqual(sum(unknown.weights_used.values()), 1, places=3)
        self.assertEqual(unknown.data_coverage, 0.75)
        self.assertTrue(any("Type d'activité non renseigné" in m for m in unknown.missing_information))
        self.assertTrue(any("type d'activité" in n for n in select_channels(profile()).notes))

    def test_unknown_type_scores_between_suited_and_less_suited(self):
        unknown = by_id(select_channels(profile()))["email"].suitability_score
        less = by_id(select_channels(profile(business_type="food")))["email"].suitability_score
        neutral = by_id(select_channels(profile(business_type="fashion")))["email"].suitability_score
        self.assertGreater(unknown, less)
        self.assertGreaterEqual(unknown, neutral)

    def test_every_recommendation_is_explained(self):
        for rec in select_channels(profile()).recommendations:
            with self.subTest(rec.channel_id):
                self.assertTrue(rec.reasons or rec.limitations)
                self.assertTrue(rec.first_action)
                self.assertTrue(rec.resources)

    def test_assumptions_and_score_meaning_are_stated(self):
        notes = " ".join(select_channels(profile()).notes)
        self.assertIn("hypothèses initiales", notes)
        self.assertIn("pas une probabilité", notes)
        self.assertIn("organique", notes)


class IndependenceTests(unittest.TestCase):

    def test_free_text_and_customer_description_are_never_used(self):
        reference = select_channels(profile(business_type="beauty"))
        variant = select_channels(profile(
            business_type="beauty", city="Fès", sector="Parfums",
            description="Clientes jeunes, très actives sur TikTok",
            target_customers="Adolescentes", target_customers_basis="customer_data",
            preferred_language="ary", budget_mad=50000,
        ))
        self.assertEqual(variant, reference)

    def test_results_are_stable_and_reproducible(self):
        rng = random.Random(7)
        subsets = [c for n in (1, 2, 3) for c in itertools.combinations(ALL, n)]
        for _ in range(300):
            values = {
                "objectives": rng.choice(subsets),
                "objective_weights": {o: rng.randint(1, 10) for o in OBJECTIVES},
                "business_type": rng.choice((None, *BUSINESS_TYPES)),
                "available_minutes": rng.choice((0, 20, 45, 60, 100, 180, 400)),
                "has_physical_store": rng.choice((None, True, False)),
                "has_customer_contacts": rng.choice((None, True, False)),
            }
            first = select_channels(profile(**values))
            self.assertEqual(select_channels(profile(**values)), first)
            self.assertEqual(sorted(ranking(first)), sorted(CHANNELS))
            self.assertLessEqual(len(first.by_level("prioritaire")), first.priority_limit)

    def test_profile_is_not_modified(self):
        original = profile(business_type="food", available_channels=("email",))
        copy = replace(original)
        select_channels(original)
        self.assertEqual(original, copy)


def random_profiles(count, seed):
    rng = random.Random(seed)
    subsets = [c for n in (1, 2, 3) for c in itertools.combinations(ALL, n)]
    for _ in range(count):
        yield profile(
            objectives=rng.choice(subsets),
            objective_weights={o: rng.randint(1, 10) for o in OBJECTIVES},
            business_type=rng.choice((None, *BUSINESS_TYPES)),
            available_minutes=rng.choice((0, 20, 30, 45, 60, 90, 100, 180, 400)),
            has_physical_store=rng.choice((None, True, False)),
            has_customer_contacts=rng.choice((None, True, False)),
        )


class RoundingTests(unittest.TestCase):
    """The displayed score and its level always agree."""

    def test_half_up_rounding(self):
        cases = {62.5: 63, 63.5: 64, 69.5: 70, 49.5: 50, 69.49: 69,
                 49.4999: 49, 0: 0, 100: 100, 0.5: 1, 69.49999999999999: 70}
        for value, expected in cases.items():
            with self.subTest(value):
                self.assertEqual(round_half_up(value), expected)

    def test_boundary_69_5_is_displayed_70_and_prioritaire(self):
        # Instagram: objectives (7 x 100 + 18 x 50) / 25 = 64, neutral type, regular time:
        # 0.5 x 64 + 0.25 x 50 + 0.25 x 100 = 69.5.
        result = by_id(select_channels(profile(
            objectives=("increase_sales", "clear_stock"),
            objective_weights={"increase_sales": 7, "clear_stock": 18},
            business_type="electronics", available_minutes=500,
        )))["instagram"]

        self.assertEqual(result.criterion_scores["objectives"], 64)
        self.assertEqual(result.suitability_score, 70)
        self.assertEqual(result.level, "prioritaire")

    def test_level_never_contradicts_the_displayed_score(self):
        for item in random_profiles(3000, seed=11):
            result = select_channels(item)
            for rec in result.recommendations:
                score, level = rec.suitability_score, rec.level
                time_short = any("Temps insuffisant" in t for t in rec.limitations)
                demoted = any("Non prioritaire" in t for t in rec.limitations)
                if level == "prioritaire":
                    self.assertGreaterEqual(score, 70)
                elif level == "recommande":
                    self.assertGreaterEqual(score, 50)
                    self.assertTrue(score < 70 or demoted)
                elif level == "secondaire":
                    self.assertTrue(score < 50 or time_short)

    def test_rounding_does_not_change_the_order_of_channels(self):
        for item in random_profiles(500, seed=3):
            scores = [r.suitability_score for r in select_channels(item).recommendations
                      if r.level in ("prioritaire", "recommande")]
            self.assertEqual(scores, sorted(scores, reverse=True))


class FeasibilityActionTests(unittest.TestCase):

    def first_actions(self, **values):
        return {r.channel_id: r.first_action for r in select_channels(profile(**values)).recommendations}

    def test_email_action_never_assumes_a_contact_list(self):
        catalogue = next(c for c in CHANNEL_CATALOGUE if c.channel_id == "email").first_action
        for answer in (None, False):
            with self.subTest(answer):
                action = self.first_actions(has_customer_contacts=answer)["email"]
                self.assertNotEqual(action, catalogue)
                self.assertNotIn("clients inscrits", action)
        self.assertIn("Vérifier", self.first_actions()["email"])
        self.assertIn("collecter", self.first_actions(has_customer_contacts=False)["email"])
        self.assertEqual(self.first_actions(has_customer_contacts=True)["email"], catalogue)

    def test_in_store_action_requires_a_confirmed_store(self):
        catalogue = next(c for c in CHANNEL_CATALOGUE if c.channel_id == "in_store").first_action
        for answer in (None, False):
            with self.subTest(answer):
                action = self.first_actions(has_physical_store=answer)["in_store"]
                self.assertNotIn("vitrine", action)
        self.assertEqual(self.first_actions(has_physical_store=True)["in_store"], catalogue)

    def test_feasibility_detail(self):
        unknown = by_id(select_channels(profile()))
        confirmed = by_id(select_channels(profile(has_physical_store=True, has_customer_contacts=True)))

        self.assertEqual(unknown["email"].feasibility_label, "Condition à vérifier")
        self.assertNotIn("confirm", unknown["email"].feasibility_detail)
        self.assertEqual(unknown["email"].score_label, "Adéquation si la condition est remplie")
        self.assertEqual(confirmed["in_store"].feasibility_detail, "Magasin physique confirmé.")
        self.assertEqual(confirmed["in_store"].score_label, "Adéquation")
        self.assertEqual(unknown["instagram"].feasibility_detail, "Aucune condition particulière.")
        self.assertEqual(unknown["instagram"].score_label, "Adéquation")

    def test_unconfirmed_conditions_are_never_presented_as_available(self):
        for item in random_profiles(1000, seed=5):
            for rec in select_channels(item).recommendations:
                if rec.feasibility != "feasible":
                    self.assertNotIn("confirmé", rec.feasibility_detail)
                    self.assertNotIn(rec.level, ("prioritaire", "recommande", "secondaire"))
                    self.assertNotEqual(rec.score_label, "Adéquation")


class ExplanationCategoryTests(unittest.TestCase):

    FAVOURABLE = ("Soutien fort", "Adapté au type", "usage régulier")
    NEUTRAL = ("Soutien partiel", "neutre (aucune hypothèse)", "usage minimal")
    LIMITING = ("Soutien faible", "Moins adapté", "Temps insuffisant")

    def test_each_point_is_in_its_own_category(self):
        for item in random_profiles(1000, seed=9):
            for rec in select_channels(item).recommendations:
                for text in rec.reasons:
                    self.assertTrue(any(w in text for w in self.FAVOURABLE), text)
                for text in rec.neutral_points:
                    self.assertTrue(any(w in text for w in self.NEUTRAL), text)
                for text in rec.reasons + rec.neutral_points:
                    self.assertFalse(any(w in text for w in self.LIMITING), text)

    def test_points_match_the_criterion_scores(self):
        rec = by_id(select_channels(profile(business_type="fashion", available_minutes=60)))["email"]
        # Partial objective support, neutral type, minimal time: nothing is favourable.
        self.assertEqual(rec.criterion_scores["business_type"], 50)
        self.assertEqual(rec.criterion_scores["time"], 50)
        self.assertTrue(any("neutre (aucune hypothèse)" in t for t in rec.neutral_points))
        self.assertTrue(any("usage minimal" in t for t in rec.neutral_points))
        self.assertTrue(all("Soutien fort" in t for t in rec.reasons))

    def test_old_neutral_wording_is_gone(self):
        for business_type in BUSINESS_TYPES:
            for rec in select_channels(profile(business_type=business_type)).recommendations:
                for text in rec.reasons + rec.neutral_points + rec.limitations:
                    self.assertNotIn("Ni particulièrement", text)


class ScorePreservationTests(unittest.TestCase):
    """Only the rounding changed: criteria, weights and order are as before."""

    # Channel order and displayed scores from commit 8010105, before the fix.
    PREVIOUS = [
        (dict(business_type="fashion", available_minutes=450),
         [("instagram", 92), ("whatsapp", 71), ("tiktok", 67), ("facebook", 62),
          ("in_store", 71), ("email", 62)]),
        (dict(),
         [("instagram", 89), ("whatsapp", 78), ("facebook", 67), ("in_store", 78),
          ("email", 67), ("tiktok", 39)]),
        (dict(business_type="food", available_minutes=40,
              has_physical_store=True, has_customer_contacts=False),
         [("whatsapp", 71), ("in_store", 71), ("instagram", 67), ("facebook", 38),
          ("tiktok", 29), ("email", 25)]),
        (dict(objectives=("clear_stock",), business_type="general_retail",
              available_minutes=100, has_physical_store=True, has_customer_contacts=True),
         [("whatsapp", 100), ("in_store", 100), ("email", 88), ("facebook", 75),
          ("instagram", 50), ("tiktok", 25)]),
        (dict(objectives=("increase_sales", "increase_engagement"),
              objective_weights={"increase_sales": 3, "increase_engagement": 8},
              business_type="beauty", available_minutes=60),
         [("instagram", 88), ("whatsapp", 51), ("facebook", 50), ("in_store", 51),
          ("email", 32), ("tiktok", 50)]),
    ]

    def test_order_is_unchanged_and_scores_move_only_on_exact_halves(self):
        for values, previous in self.PREVIOUS:
            with self.subTest(values):
                result = select_channels(profile(**values)).recommendations
                self.assertEqual([r.channel_id for r in result], [c for c, _ in previous])
                for rec, (_, old) in zip(result, previous):
                    self.assertIn(rec.suitability_score, (old, old + 1))

    def test_known_half_values_now_round_up(self):
        result = by_id(select_channels(profile(business_type="fashion", available_minutes=450)))
        self.assertEqual(result["email"].suitability_score, 63)  # 62.5
        self.assertEqual(result["facebook"].suitability_score, 63)  # 62.5


class ProcessDeterminismTests(unittest.TestCase):

    def test_identical_results_in_separate_processes(self):
        code = (
            "from tests.test_channel_selection import random_profiles\n"
            "from strategy.channels import select_channels\n"
            "print(repr([select_channels(p) for p in random_profiles(50, seed=1)]))\n"
        )
        root = Path(__file__).resolve().parents[1]
        outputs = set()
        for seed in ("0", "1", "12345"):
            env = {**os.environ, "PYTHONHASHSEED": seed}
            outputs.add(subprocess.run(
                [sys.executable, "-c", code], cwd=root, env=env,
                capture_output=True, text=True, check=True,
            ).stdout)
        self.assertEqual(len(outputs), 1)


if __name__ == "__main__":
    unittest.main()
