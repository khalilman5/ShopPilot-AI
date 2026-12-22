"""Streamlit page tests with a mock model and an in-memory catalogue.

The real model, Gemini and data/shoppilot.db are never used.
"""

import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import test_gemini
from google.genai.errors import ClientError, ServerError
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def mock_predict_week(date):
    return pd.DataFrame(
        {
            "predicted_units_sold_next_7_days": [8.0, 2.0],
            "units_sold_last_7_days": [5, 5],
            "units_sold_last_30_days": [20, 20],
            "price": [100.0, 200.0],
            "product_category_name": ["fashion_bags_accessories"] * 2,
        },
        index=["A", "B"],
    )


def saved(product_id, stock, metrics=(None, None, None, None)):
    views, likes, comments, shares = metrics
    return {
        "product_id": product_id, "name": f"Mock {product_id}",
        "stock_quantity": stock, "price": 100.0,
        "category": "fashion_bags_accessories",
        "instagram_views": views, "instagram_likes": likes,
        "instagram_comments": comments, "instagram_shares": shares,
    }


class AppRegressionTests(unittest.TestCase):

    def setUp(self):
        self.store = {}
        self.saves = []
        self.campaign_calls = []
        self.stored_profile = None
        self.profile_saves = []
        self.db_paths = []  # every database path given to strategy.storage

        def save(rows, db_path):
            self.db_paths.append(Path(db_path))
            self.saves.append(rows)

        def load_profile(db_path):
            self.db_paths.append(Path(db_path))
            return self.stored_profile

        def save_profile(data, db_path):
            self.db_paths.append(Path(db_path))
            self.profile_saves.append(data)

        def load_inventory(ids, db_path):
            self.db_paths.append(Path(db_path))
            return {i: self.store[i] for i in ids if i in self.store}

        def campaign(*args, **kwargs):
            self.campaign_calls.append(kwargs)
            days = [
                types.SimpleNamespace(jour=d, format=f, action="Action mock", minutes=5)
                for d, f in enumerate(["reel", "story"] + ["autre"] * 5, start=1)
            ]
            return types.SimpleNamespace(
                plan=days, legende_reel="Reel mock", texte_story="Story mock"), 35, 0

        path = list(sys.path)
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), path))
        for patcher in (
            patch.dict(sys.modules, {
                "test_inference": types.SimpleNamespace(predict_week=mock_predict_week),
            }),
            patch.object(test_gemini, "generer_campagne", campaign),
            patch.dict("os.environ", {"GEMINI_API_KEY": "mock-key"}),
            patch("dotenv.load_dotenv"),
            patch("google.genai.Client"),
            patch("strategy.storage.init_db",
                  side_effect=lambda db: self.db_paths.append(Path(db))),
            patch("strategy.storage.load_profile", load_profile),
            patch("strategy.storage.save_profile", save_profile),
            patch("strategy.storage.save_inventory", save),
            patch("strategy.storage.load_inventory", load_inventory),
            # Strategy Lab: the real database is never read by these tests.
            patch("business_data.read_business_snapshot", side_effect=FileNotFoundError),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        # Demo mode is never inherited from the machine running the tests.
        for name in ("SHOPPILOT_DEMO", "SHOPPILOT_DEMO_DB"):
            os.environ.pop(name, None)

    def click(self, at, label):
        next(b for b in at.button if b.label == label).click()
        at.run()
        self.assertFalse(at.exception)
        return at

    def analyse(self):
        at = AppTest.from_file(APP, default_timeout=60).run()
        self.assertFalse(at.exception)
        return self.click(at, "Analyser les produits")

    def ranking(self, at):
        return [m.value for m in at.markdown if m.value.startswith("**#")]

    def test_saved_stock_is_used_by_the_first_ranking(self):
        self.store = {"A": saved("A", 12), "B": saved("B", 30)}
        at = self.analyse()

        self.assertFalse(any("Stock inconnu" in w.value for w in at.warning))
        self.assertEqual(self.saves, [])

    def test_changing_objective_refreshes_the_ranking(self):
        self.store = {"A": saved("A", 10), "B": saved("B", 30)}
        at = self.analyse()

        at.multiselect[0].set_value(["Augmenter les ventes"]).run()
        self.assertIn("Mock A", self.ranking(at)[0])
        at.multiselect[0].set_value(["Déstocker"]).run()
        self.assertIn("Mock B", self.ranking(at)[0])

    def test_weights_are_equal_by_default_and_adjustable(self):
        self.store = {"A": saved("A", 10), "B": saved("B", 30)}
        at = self.analyse()
        at.multiselect[0].set_value(["Augmenter les ventes", "Déstocker"]).run()
        self.assertTrue(any("ventes 50%" in c.value for c in at.caption))

        at.slider(key="importance_increase_sales").set_value(10).run()
        at.slider(key="importance_clear_stock").set_value(1).run()
        self.assertIn("Mock A", self.ranking(at)[0])

        at.slider(key="importance_increase_sales").set_value(1).run()
        at.slider(key="importance_clear_stock").set_value(10).run()
        self.assertIn("Mock B", self.ranking(at)[0])

    def test_changing_weights_discards_the_old_campaign(self):
        self.store = {"A": saved("A", 10), "B": saved("B", 30)}
        at = self.click(self.analyse(), "Générer la campagne")
        self.assertIn("campagne", at.session_state)

        at.run()
        self.assertIn("campagne", at.session_state)
        at.multiselect[0].set_value(["Déstocker"]).run()
        self.assertNotIn("campagne", at.session_state)

    def test_all_out_of_stock_gives_no_recommendation_but_keeps_follow_up(self):
        self.store = {"A": saved("A", 0), "B": saved("B", 0)}
        at = self.analyse()
        self.assertTrue(any("Aucun produit à promouvoir" in e.value for e in at.error))

        at = self.click(at, "Générer la campagne")
        self.assertIn("non recommandé", self.campaign_calls[0]["contexte_strategique"])
        self.assertEqual([t.label for t in at.tabs], ["Calendrier", "Suivi des DM"])

    def test_in_stock_campaign_still_shows_drafts(self):
        self.store = {"A": saved("A", 10), "B": saved("B", 30)}
        at = self.click(self.analyse(), "Générer la campagne")

        self.assertEqual(
            [t.label for t in at.tabs],
            ["Calendrier", "Brouillons Instagram", "Suivi des DM"])

    def failing(self, error):
        return patch.object(
            test_gemini, "generer_campagne", side_effect=error)

    def test_failed_first_attempt_shows_a_clear_message(self):
        at = self.analyse()
        with self.failing(ServerError(503, {"error": {"status": "UNAVAILABLE"}})):
            self.click(at, "Générer la campagne")

        self.assertTrue(any("temporairement surchargé" in e.value for e in at.error))
        self.assertNotIn("campagne", at.session_state)
        self.assertEqual(len(self.ranking(at)), 2)
        self.assertFalse(at.button(key="bouton_campagne").disabled)

    def test_failed_regeneration_keeps_and_labels_the_previous_campaign(self):
        at = self.click(self.analyse(), "Générer la campagne")
        previous = at.session_state["campagne"]
        with self.failing(ClientError(429, {"error": {}})):
            self.click(at, "Régénérer la campagne")

        self.assertIs(at.session_state["campagne"], previous)
        self.assertTrue(any("la nouvelle génération a échoué" in w.value for w in at.warning))

        self.click(at, "Régénérer la campagne")
        self.assertFalse(any("Campagne précédente" in w.value for w in at.warning))
        self.assertEqual(len(at.error), 0)

    def test_one_click_makes_one_call_and_reruns_make_none(self):
        at = self.click(self.analyse(), "Générer la campagne")
        at.run()
        at.run()

        self.assertEqual(len(self.campaign_calls), 1)
        self.assertIn("Régénérer la campagne", [b.label for b in at.button])

    def test_button_is_disabled_while_generating(self):
        states = []
        original = test_gemini.generer_campagne
        import streamlit as st
        real_button = st.button

        def button(*args, **kwargs):
            if kwargs.get("key") == "bouton_campagne":
                states.append(kwargs["disabled"])
            return real_button(*args, **kwargs)

        def generate(*args, **kwargs):
            states.append("call")
            return original(*args, **kwargs)

        at = self.analyse()
        with patch("streamlit.button", button), \
                patch.object(test_gemini, "generer_campagne", generate):
            self.click(at, "Générer la campagne")

        self.assertEqual(states, [True, "call", False])

    def test_campaign_is_labelled_when_the_city_changes(self):
        at = self.click(self.analyse(), "Générer la campagne")
        at.text_input[1].set_value("Fès").run()

        self.assertTrue(any("les informations ont changé" in w.value for w in at.warning))
        self.assertIn("Générer la campagne", [b.label for b in at.button])

    def test_unexpected_error_does_not_reveal_its_content(self):
        at = self.analyse()
        with self.failing(RuntimeError("header x-goog-api-key: SECRET")):
            self.click(at, "Générer la campagne")

        self.assertTrue(at.error)
        self.assertFalse(any("SECRET" in e.value for e in at.error))

    def test_missing_key_is_reported_without_calling_gemini(self):
        at = self.analyse()
        with patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
            self.click(at, "Générer la campagne")

        self.assertTrue(any("GEMINI_API_KEY" in e.value for e in at.error))
        self.assertEqual(self.campaign_calls, [])

    def test_invalid_metrics_are_rejected_before_saving(self):
        at = self.analyse()
        at.session_state["inventory_data"] = [
            saved("A", 5, (100, 90, 20, 0)), saved("B", 5)]
        self.click(at, "Enregistrer le stock et actualiser le classement")

        self.assertEqual(self.saves, [])
        self.assertTrue(any("dépasse" in e.value for e in at.error))

    def test_valid_catalogue_is_saved_and_reranked(self):
        at = self.analyse()
        at.session_state["inventory_data"] = [
            saved("A", 0), saved("B", 5, (100, 5, 1, 0))]
        self.click(at, "Enregistrer le stock et actualiser le classement")

        self.assertEqual(len(self.saves), 1)
        self.assertIn("Mock B", self.ranking(at)[0])
        self.assertTrue(any("Stock enregistré" in s.value for s in at.success))

    def test_invalid_saved_data_is_reported_without_crashing(self):
        self.store = {"A": saved("A", 5, (10, 50, 0, 0)), "B": saved("B", 5)}
        at = self.analyse()

        self.assertTrue(any("Données enregistrées ignorées" in w.value for w in at.warning))

    # Business profile

    def text(self, at):
        return [c.value for c in at.caption]

    def test_opening_the_page_never_saves_a_profile(self):
        self.analyse()
        self.assertEqual(self.profile_saves, [])

    def test_empty_shop_name_shows_a_message_instead_of_crashing(self):
        at = self.analyse()
        at.text_input(key="profil_nom").set_value("  ").run()

        self.assertFalse(at.exception)
        self.assertTrue(any("nom de la boutique est obligatoire" in e.value for e in at.error))

    def test_profile_is_saved_and_restored(self):
        at = self.analyse()
        at.text_input(key="profil_nom").set_value("Dar Mock")
        at.text_input(key="profil_ville").set_value("Oujda")
        at.selectbox(key="profil_type").set_value("beauty")
        at.number_input(key="profil_budget").set_value(1500.0)
        at.number_input(key="profil_temps").set_value(240)
        at.multiselect(key="profil_canaux").set_value(["instagram", "whatsapp"])
        at.text_area(key="profil_clientele").set_value("Étudiantes")
        at.slider(key="importance_clear_stock").set_value(1)
        at.selectbox(key="profil_magasin").set_value(False)
        at.selectbox(key="profil_contacts").set_value(True)
        self.click(at, "Enregistrer le profil")

        self.assertEqual(len(self.profile_saves), 1)
        self.stored_profile = json.loads(json.dumps(self.profile_saves[0]))
        again = AppTest.from_file(APP, default_timeout=60).run()

        self.assertFalse(again.exception)
        self.assertEqual(again.text_input(key="profil_nom").value, "Dar Mock")
        self.assertEqual(again.text_input(key="profil_ville").value, "Oujda")
        self.assertEqual(again.selectbox(key="profil_type").value, "beauty")
        self.assertEqual(again.number_input(key="profil_budget").value, 1500)
        self.assertEqual(again.number_input(key="profil_temps").value, 240)
        self.assertEqual(
            again.multiselect(key="profil_canaux").value, ["instagram", "whatsapp"])
        self.assertEqual(again.slider(key="importance_clear_stock").value, 1)
        self.assertEqual(again.slider(key="importance_increase_sales").value, 5)
        self.assertIs(again.selectbox(key="profil_magasin").value, False)
        self.assertIs(again.selectbox(key="profil_contacts").value, True)

    def test_prerequisites_are_not_provided_by_default(self):
        at = self.analyse()
        self.assertIsNone(at.selectbox(key="profil_magasin").value)
        self.click(at, "Enregistrer le profil")
        self.assertIsNone(self.profile_saves[0]["has_physical_store"])
        self.assertIsNone(self.profile_saves[0]["has_customer_contacts"])

    def test_damaged_profile_is_reported_and_defaults_are_used(self):
        for damaged in ({"version": 99}, ["bad"], {"version": 1, "business_name": 5}):
            with self.subTest(damaged):
                self.stored_profile = damaged
                at = self.analyse()
                self.assertTrue(any("illisible" in w.value for w in at.warning))
                self.assertEqual(
                    at.text_input(key="profil_nom").value, "ShopPilot Boutique")

    def test_campaign_uses_profile_time_but_never_the_merchant_budget(self):
        at = self.analyse()
        at.number_input(key="profil_budget").set_value(98765.0)
        at.number_input(key="profil_temps").set_value(75).run()
        self.click(at, "Générer la campagne")
        call = self.campaign_calls[0]

        self.assertEqual(call["budget"], 0)
        self.assertEqual(call["temps_max"], 75)
        self.assertNotIn("98765", str(call))

    def test_changing_the_budget_does_not_outdate_an_organic_campaign(self):
        at = self.click(self.analyse(), "Générer la campagne")
        at.number_input(key="profil_budget").set_value(500.0).run()
        self.assertFalse(any("Campagne précédente" in w.value for w in at.warning))

    def test_changing_the_time_labels_the_campaign_and_keeps_its_own_limit(self):
        at = self.click(self.analyse(), "Générer la campagne")
        at.number_input(key="profil_temps").set_value(30).run()

        self.assertTrue(any("les informations ont changé" in w.value for w in at.warning))
        self.assertTrue(any("35/120 min" in c for c in self.text(at)))

    def test_zero_time_disables_the_campaign(self):
        at = self.analyse()
        at.number_input(key="profil_temps").set_value(0).run()

        self.assertTrue(at.button(key="bouton_campagne").disabled)
        self.assertTrue(any("supérieur à 0 minute" in w.value for w in at.warning))

    def test_profile_language_is_the_default_and_can_be_overridden(self):
        at = self.analyse()
        at.selectbox(key="profil_langue").set_value("ary").run()
        self.assertEqual(at.selectbox(key="campagne_langue").value, "الدارجة المغربية")

        at.selectbox(key="campagne_langue").set_value("Français").run()
        self.assertEqual(at.selectbox(key="profil_langue").value, "ary")
        self.click(at, "Générer la campagne")
        self.assertEqual(self.campaign_calls[0]["langue"], "français")

    def test_target_customers_are_labelled_as_an_assumption(self):
        at = self.analyse()
        at.text_area(key="profil_clientele").set_value("Jeunes femmes").run()
        self.assertTrue(any("hypothèse, non vérifiée" in c for c in self.text(at)))
        self.click(at, "Générer la campagne")
        self.assertIn("hypothèse", str(self.campaign_calls[0]["profil_boutique"]))

        at.checkbox(key="profil_clientele_reelle").check().run()
        self.assertFalse(any("hypothèse, non vérifiée" in c for c in self.text(at)))

    def test_no_channel_is_different_from_not_provided(self):
        at = self.analyse()
        self.click(at, "Enregistrer le profil")
        at.checkbox(key="profil_aucun_canal").check().run()
        self.click(at, "Enregistrer le profil")

        self.assertIsNone(self.profile_saves[0]["available_channels"])
        self.assertEqual(self.profile_saves[1]["available_channels"], [])

    def test_other_business_types_are_told_about_the_demo_catalogue(self):
        at = self.analyse()
        self.assertFalse(any("démonstration" in i.value for i in at.info))
        at.selectbox(key="profil_type").set_value("electronics").run()
        self.assertTrue(any("démonstration" in i.value for i in at.info))

    # Marketing channels

    def channels(self, at):
        return [m.value for m in at.markdown if " · " in m.value and m.value.startswith("**")
                and not m.value.startswith("**#")]

    def test_channels_are_shown_right_after_the_profile(self):
        at = AppTest.from_file(APP, default_timeout=60).run()

        self.assertFalse(at.exception)
        self.assertEqual(len(self.channels(at)), 6)
        self.assertEqual(len(at.metric), 0)
        self.assertTrue(any("pas une probabilité" in c.value for c in at.caption))
        self.assertTrue(any("hypothèses initiales" in c.value for c in at.caption))

    def test_channels_follow_the_profile(self):
        at = AppTest.from_file(APP, default_timeout=60).run()
        at.selectbox(key="profil_type").set_value("fashion").run()
        self.assertEqual(self.channels(at)[0], "**Instagram** · Prioritaire")

        at.selectbox(key="profil_contacts").set_value(False).run()
        self.assertIn("**E-mail** · Non adapté actuellement", self.channels(at))
        self.assertIn("**Promotion en boutique** · À vérifier", self.channels(at))

    def progress_texts(self, at):
        return [p.proto.text for p in at.get("progress")]

    def test_every_channel_card_shows_its_feasibility(self):
        at = AppTest.from_file(APP, default_timeout=60).run()
        feasibility = [m.value for m in at.markdown if m.value.startswith("Faisabilité :")]

        self.assertEqual(len(feasibility), 6)
        self.assertTrue(any("Condition à vérifier" in f for f in feasibility))
        self.assertFalse(any("confirmé" in f for f in feasibility))
        self.assertEqual(
            sum("si la condition est remplie" in t for t in self.progress_texts(at)), 2)

    def test_unknown_conditions_are_shown_in_their_own_group(self):
        at = AppTest.from_file(APP, default_timeout=60).run()
        texts = [m.value for m in at.markdown]
        group = next(i for i, t in enumerate(texts) if t.startswith("**Canaux à vérifier"))

        self.assertTrue(all("À vérifier" not in t for t in texts[:group] if t.startswith("**")))
        self.assertFalse(any("clients inscrits" in t for t in texts))
        self.assertFalse(any("vitrine" in t for t in texts))

    def test_confirmed_conditions_show_the_plain_score(self):
        at = AppTest.from_file(APP, default_timeout=60).run()
        at.selectbox(key="profil_magasin").set_value(True)
        at.selectbox(key="profil_contacts").set_value(True).run()

        self.assertFalse(any("si la condition" in t for t in self.progress_texts(at)))
        self.assertTrue(any("Magasin physique confirmé" in m.value for m in at.markdown))
        self.assertFalse(any(m.value.startswith("**Canaux à vérifier") for m in at.markdown))

    def test_missing_condition_shows_a_preparation_action(self):
        at = AppTest.from_file(APP, default_timeout=60).run()
        at.selectbox(key="profil_contacts").set_value(False).run()

        self.assertTrue(any("Condition non remplie" in m.value for m in at.markdown))
        self.assertTrue(any("Commencer à collecter" in m.value for m in at.markdown))

    # Campaign safety

    def recommended_campaign_call(self, at):
        self.click(at, "Générer la campagne")
        return self.campaign_calls[-1]

    def test_campaign_receives_store_and_contact_conditions(self):
        for store, contacts in ((None, None), (False, False), (True, True)):
            with self.subTest(store=store, contacts=contacts):
                at = self.analyse()
                at.selectbox(key="profil_magasin").set_value(store)
                at.selectbox(key="profil_contacts").set_value(contacts).run()
                call = self.recommended_campaign_call(at)
                self.assertIs(call["magasin_physique"], store)
                self.assertIs(call["contacts_clients"], contacts)

    def test_historical_price_is_never_sent_as_a_mad_price(self):
        # Saved price equal to the Olist price (200): not confirmed by the merchant.
        self.store = {"A": saved("A", 0), "B": dict(saved("B", 9), price=200.0)}
        call = self.recommended_campaign_call(self.analyse())

        self.assertIsNone(call["prix_mad"])
        self.assertNotIn("Prix :", call["contexte_strategique"])

    def test_price_entered_by_the_merchant_is_sent_in_mad(self):
        self.store = {"A": saved("A", 0), "B": dict(saved("B", 9), price=450.0)}
        self.assertEqual(self.recommended_campaign_call(self.analyse())["prix_mad"], 450.0)

    def test_unknown_price_without_saved_data_is_not_confirmed(self):
        self.assertIsNone(self.recommended_campaign_call(self.analyse())["prix_mad"])

    def test_changing_a_condition_outdates_the_campaign(self):
        at = self.click(self.analyse(), "Générer la campagne")
        at.selectbox(key="profil_magasin").set_value(True).run()
        self.assertTrue(any("les informations ont changé" in w.value for w in at.warning))

    def test_inconsistent_campaign_is_refused_and_the_previous_one_kept(self):
        at = self.click(self.analyse(), "Générer la campagne")
        previous = at.session_state["campagne"]
        error = test_gemini.CampagneIncoherente(
            ["jour 2 : action en magasin alors que le magasin physique n'est pas confirmé"])
        with self.failing(error):
            self.click(at, "Régénérer la campagne")

        self.assertIs(at.session_state["campagne"], previous)
        self.assertTrue(any("n'a pas été enregistrée" in e.value for e in at.error))
        self.assertTrue(any("la nouvelle génération a échoué" in w.value for w in at.warning))

    def test_day_7_is_labelled_as_the_message_review(self):
        at = self.click(self.analyse(), "Générer la campagne")
        titles = [m.value for m in at.markdown if m.value.startswith("**Jour")]
        self.assertEqual(titles[6], "**Jour 7 · 5 min · Bilan des DM**")
        self.assertTrue(all("Bilan" not in t for t in titles[:6]))

    def test_technical_product_name_is_never_sent_to_gemini(self):
        self.store = {"A": dict(saved("A", 0), name="Produit A"),
                      "B": dict(saved("B", 9), name="Produit B")}
        call = self.recommended_campaign_call(self.analyse())

        self.assertIsNone(call["nom_produit"])
        self.assertNotIn("Produit B", call["contexte_strategique"])
        self.assertNotIn("Référence produit", call["contexte_strategique"])

    def test_commercial_product_name_is_sent(self):
        self.store = {"A": saved("A", 0), "B": dict(saved("B", 9), name="Sac rose")}
        call = self.recommended_campaign_call(self.analyse())
        self.assertEqual(call["nom_produit"], "Sac rose")

    def test_context_has_no_scores_or_forecasts(self):
        self.store = {"A": saved("A", 0), "B": saved("B", 9, (1000, 85, 10, 8))}
        context = self.recommended_campaign_call(self.analyse())["contexte_strategique"]

        for word in ("Score", "Prévision", "LightGBM", "/100", "increase_", "Poids"):
            self.assertNotIn(word, context)
        self.assertIn("Stock réel : 9", context)
        self.assertIn("10.30 % (statistiques saisies par le commerçant)", context)

    def test_objectives_are_sent_in_french_by_importance(self):
        at = self.analyse()
        at.slider(key="importance_clear_stock").set_value(9)
        at.slider(key="importance_increase_sales").set_value(1).run()
        context = self.recommended_campaign_call(at)["contexte_strategique"]

        self.assertIn(
            "Objectifs commerciaux, par ordre d'importance : Déstocker (60%), "
            "Améliorer l'engagement Instagram (33%), Augmenter les ventes (7%)", context)

    def test_page_says_the_plan_is_instagram_only(self):
        at = self.analyse()
        self.assertTrue(any(
            "uniquement Instagram" in c.value and "ni e-mail, ni action physique en magasin"
            in c.value for c in at.caption))

    def test_fingerprint_contains_the_product_reference_but_gemini_does_not(self):
        # Two products without a commercial name and identical stock.
        self.store = {"A": dict(saved("A", 0), name="Produit A"),
                      "B": dict(saved("B", 5), name="Produit B")}
        at = self.click(self.analyse(), "Générer la campagne")
        call = self.campaign_calls[0]

        self.assertEqual(at.session_state["campagne_empreinte"][1], "B")
        self.assertIsNone(call["nom_produit"])
        self.assertNotIn("Produit B", str(call))
        self.assertNotIn("Référence", str(call))

    def test_inconsistent_first_campaign_is_not_displayed(self):
        at = self.analyse()
        with self.failing(test_gemini.CampagneIncoherente(["légende du Reel : avis"])):
            self.click(at, "Générer la campagne")

        self.assertNotIn("campagne", at.session_state)
        self.assertEqual(len(at.tabs), 0)

    def test_campaign_receives_no_channel_recommendation(self):
        self.click(self.analyse(), "Générer la campagne")
        call = str(self.campaign_calls[0])

        for word in ("Prioritaire", "Recommandé", "Adéquation", "Faisabilité"):
            self.assertNotIn(word, call)

    def test_used_channels_are_labelled_without_changing_the_order(self):
        at = AppTest.from_file(APP, default_timeout=60).run()
        before = self.channels(at)
        at.multiselect(key="profil_canaux").set_value(["tiktok"]).run()

        self.assertEqual(self.channels(at), before)
        self.assertTrue(any(c.value.startswith("Déjà utilisé") for c in at.caption))

    def test_channel_section_does_not_save_or_call_gemini(self):
        at = self.analyse()
        at.selectbox(key="profil_type").set_value("beauty").run()

        self.assertEqual(self.profile_saves, [])
        self.assertEqual(self.campaign_calls, [])
        self.assertEqual(len(self.ranking(at)), 2)

    def test_campaign_still_works_with_the_channel_section(self):
        at = self.click(self.analyse(), "Générer la campagne")

        self.assertEqual(len(self.campaign_calls), 1)
        self.assertEqual(self.campaign_calls[0]["budget"], 0)
        self.assertEqual(
            [t.label for t in at.tabs],
            ["Calendrier", "Brouillons Instagram", "Suivi des DM"])

    def test_profile_context_does_not_change_the_ranking(self):
        self.store = {"A": saved("A", 10), "B": saved("B", 30)}
        at = self.analyse()
        before = [(m.label, m.value) for m in at.metric]
        at.selectbox(key="profil_type").set_value("food")
        at.text_input(key="profil_ville").set_value("Fès")
        at.number_input(key="profil_budget").set_value(3000.0)
        at.multiselect(key="profil_canaux").set_value(["tiktok"]).run()

        self.assertEqual([(m.label, m.value) for m in at.metric], before)


    # P1-2: catalogue products without a positive Olist forecast this week.

    def use_predictions(self, units):
        ids = list(units)
        frame = pd.DataFrame(
            {
                "predicted_units_sold_next_7_days": [units[i] for i in ids],
                "units_sold_last_7_days": [5] * len(ids),
                "units_sold_last_30_days": [20] * len(ids),
                "price": [100.0] * len(ids),
                "product_category_name": ["fashion_bags_accessories"] * len(ids),
            },
            index=ids,
        )
        sys.modules["test_inference"] = types.SimpleNamespace(predict_week=lambda d: frame)

    def test_saved_products_without_forecast_are_listed_but_not_ranked(self):
        self.use_predictions({"A": 8.0, "B": 2.0, "C": 0.0, "D": 0.0, "E": 0.0})
        self.store = {
            "A": saved("A", 10), "B": saved("B", 30),
            "C": dict(saved("C", 30), name="Sac noir"),
            "D": dict(saved("D", 0), name="Sac rose"),
        }
        at = self.analyse()

        notice = next(w.value for w in at.warning if "non classés cette semaine" in w.value)
        self.assertIn("Sac noir (stock : 30)", notice)
        self.assertIn("Sac rose (en rupture)", notice)
        self.assertIn("restent enregistrés", notice)
        self.assertNotIn("Mock E", notice)  # E is not in the saved catalogue
        self.assertNotIn("supprimé", notice)
        ranking = " ".join(self.ranking(at))
        self.assertNotIn("Sac noir", ranking)
        self.assertNotIn("Sac rose", ranking)
        self.assertEqual(len(self.ranking(at)), 2)
        self.assertEqual(self.saves, [])

    def test_excluded_products_never_change_the_recommendation(self):
        self.store = {"A": saved("A", 10), "B": saved("B", 30)}
        before = self.analyse()
        ranking_before = self.ranking(before)
        metrics_before = [(m.label, m.value) for m in before.metric]

        self.use_predictions({"A": 8.0, "B": 2.0, "C": 0.0})
        self.store["C"] = dict(saved("C", 50), name="Sac noir")
        after = self.analyse()

        self.assertEqual(self.ranking(after), ranking_before)
        self.assertEqual([(m.label, m.value) for m in after.metric], metrics_before)
        self.assertFalse(any(m.value.startswith("**Sac noir") for m in after.markdown))

    def test_the_ranking_rule_is_always_explained(self):
        at = self.analyse()
        self.assertTrue(any("strictement supérieure à zéro" in i.value for i in at.info))
        self.assertTrue(any("ni supprimé ni modifié" in i.value for i in at.info))
        self.assertFalse(any("non classés cette semaine" in w.value for w in at.warning))

    def test_a_week_without_any_forecast_explains_that_nothing_is_deleted(self):
        self.use_predictions({"A": 0.0, "B": 0.0})
        self.store = {"A": saved("A", 10)}
        at = self.click(AppTest.from_file(APP, default_timeout=60).run(),
                        "Analyser les produits")

        self.assertTrue(any("ni supprimés ni modifiés" in w.value for w in at.warning))
        self.assertEqual(self.ranking(at), [])
        self.assertEqual(self.saves, [])


    # P1-3: the analysis is labelled as a historical Olist simulation.

    def test_week_is_labelled_as_an_olist_simulation_without_changing_its_value(self):
        at = self.analyse()
        week = next(b for b in at.selectbox if b.label == "Semaine de simulation Olist")
        self.assertEqual(week.value, "2018-06-16")
        self.assertIn("Simulation Olist — semaine du 16/06/2018", week.options)
        self.assertTrue(any("ni une prévision pour votre boutique" in c.value
                            for c in at.caption))

    def test_recommended_product_metrics_are_labelled_as_olist_data(self):
        self.use_predictions({"A": 8.0})
        self.store = {"A": saved("A", 10)}
        at = self.analyse()
        labels = {m.label: m.value for m in at.metric}

        self.assertFalse(any("Prévision · 7 prochains jours" in label for label in labels))
        self.assertFalse(any(label == "Unités commandées · 7 jours" for label in labels))
        self.assertEqual(labels[
            "Unités commandées dans les données Olist · 7 jours avant le 16/06/2018"], "5")
        self.assertEqual(labels[
            "Projection simulée sur les données Olist · 7 jours après le 16/06/2018"], "8.00")

    def test_technical_reference_is_only_in_the_technical_details(self):
        reference = "87283a98b24f9f1ac3a31b631073cf47"
        self.use_predictions({reference: 4.0, "B": 2.0})
        at = self.analyse()

        visible = [c.value for c in at.main.caption] + [m.value for m in at.markdown]
        details = next(e for e in at.expander if e.label == "Détails techniques")
        self.assertFalse(any(reference in text for text in visible
                             if text not in [c.value for c in details.caption]))
        self.assertTrue(any(reference in c.value for c in details.caption))
        self.assertIn("**#1 · Produit sans nom commercial · réf. 87283a98**",
                      self.ranking(at))
        self.assertFalse(any(c.value.startswith("Référence :") for c in at.caption))

    def test_ranking_lines_name_the_olist_source(self):
        at = self.analyse()
        lines = [m.value for m in at.markdown if "Potentiel de demande" in m.value]
        self.assertTrue(lines)
        self.assertTrue(all("(simulation Olist)" in line for line in lines))


    # Display fixes: filter wording, no duplicated lines, one decimal, trend explanation.

    def record_rankings(self):
        import strategy.scoring as scoring
        real, calls = scoring.rank_products, []

        def recording(candidates, profile, *args, **kwargs):
            result = real(candidates, profile, *args, **kwargs)
            calls.append((list(candidates), result))
            return result

        patcher = patch.object(scoring, "rank_products", recording)
        patcher.start()
        self.addCleanup(patcher.stop)
        return calls

    def test_filter_wording_says_strictly_positive_projection(self):
        at = self.analyse()
        text = " ".join(i.value for i in at.info)
        self.assertIn("projection simulée Olist est strictement supérieure à zéro", text)
        self.assertNotIn("prévoit au moins une vente", text)

    def test_tiny_positive_projection_stays_eligible_and_unrounded(self):
        self.use_predictions({"A": 8.0, "B": 0.004, "C": 0.0})
        self.store = {"A": saved("A", 10), "B": saved("B", 10),
                      "C": dict(saved("C", 10), name="Sac vert")}
        calls = self.record_rankings()
        at = self.analyse()

        ranking = self.ranking(at)
        self.assertIn("**#2 · Mock B**", ranking)
        self.assertFalse(any("Sac vert" in line for line in ranking))
        candidates, _ = calls[-1]
        projections = {c.product_id: c.predicted_units_7d for c in candidates}
        self.assertEqual(projections, {"A": 8.0, "B": 0.004})  # raw, not rounded
        notice = " ".join(w.value for w in at.warning)
        self.assertNotIn("Mock B (", notice)
        self.assertIn("Sac vert (stock : 10)", notice)

    def test_demand_and_trend_are_shown_once_per_product(self):
        self.store = {"A": saved("A", 10, (1000, 50, 5, 5)), "B": saved("B", 30, (500, 10, 1, 1))}
        at = self.analyse()
        texts = [m.value for m in at.markdown] + [s.value for s in at.success]
        for label in ("Potentiel de demande", "Tendance récente"):
            with self.subTest(label=label):
                lines = [t for t in texts if t.startswith(label)]
                self.assertEqual(len(lines), 2)  # one per ranked product
                self.assertTrue(all("Olist)" in t for t in lines), lines)
        # Other scoring explanations are still shown.
        self.assertEqual(sum(s.value.startswith("Engagement Instagram") for s in at.success), 2)

    def test_scores_use_one_decimal_everywhere(self):
        self.use_predictions({"A": 8.0, "B": 2.6})
        self.store = {"A": saved("A", 10), "B": saved("B", 30)}
        calls = self.record_rankings()
        at = self.analyse()
        _, result = calls[-1]
        best = result.recommended_product

        scores = [m.value for m in at.metric if m.label == "Score stratégique"]
        self.assertEqual(len(scores), 3)  # two cards and the recommended product
        self.assertTrue(all(re.fullmatch(r"\d+\.\d/100", v) for v in scores), scores)
        self.assertEqual(scores[-1], f"{best.total_score:.1f}/100")
        self.assertIn(f"{best.total_score:.1f}/100", scores[:2])
        lines = [m.value for m in at.markdown
                 if m.value.startswith(("Potentiel de demande", "Tendance récente"))]
        self.assertTrue(lines)
        self.assertTrue(all(re.search(r": \d+\.\d/100$", line) for line in lines), lines)

    def test_display_changes_keep_ranking_and_recommendation(self):
        self.use_predictions({"A": 8.0, "B": 2.6, "C": 0.004})
        self.store = {"A": saved("A", 10), "B": saved("B", 30), "C": saved("C", 0)}
        calls = self.record_rankings()
        at = self.analyse()
        _, result = calls[-1]

        expected = [f"**#{i} · Mock {p.product_id}**"
                    for i, p in enumerate(result.ranked_products[:5], start=1)]
        self.assertEqual(self.ranking(at), expected)
        self.assertNotEqual(result.recommended_product.product_id, "C")  # sold out
        self.assertTrue(any(m.value == f"**Mock {result.recommended_product.product_id}**"
                            for m in at.markdown))

    def test_trend_is_explained_as_a_relative_score(self):
        at = self.analyse()
        caption = next(c.value for c in at.caption if "tendance récente compare" in c.value)
        self.assertIn("pendant la semaine de simulation Olist", caption)
        self.assertIn("ne signifie pas forcément beaucoup de ventes", caption)
        self.assertIn("ni une forte croissance", caption)


    # R3: explicit demo database, shown in the page, never a silent fallback.

    def isolated_app(self, with_demo_db=False):
        """Copy of app.py in a temporary project: its data/ and backups/ are fake."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        shutil.copy(APP, root / "app.py")
        (root / "data").mkdir()
        (root / "backups").mkdir()
        if with_demo_db:
            self.make_db(root / "data" / "shoppilot_demo.db")
        return root

    def make_db(self, path, tables=("product_inventory", "business_profile")):
        connection = sqlite3.connect(path)
        try:
            for table in tables:
                connection.execute(f"CREATE TABLE {table} (id TEXT)")
            connection.commit()
        finally:
            connection.close()
        return path

    def start(self, app_file, **environment):
        for name, value in environment.items():
            os.environ[name] = value
        at = AppTest.from_file(str(app_file), default_timeout=60).run()
        self.assertFalse(at.exception)
        return at

    def stopped_with_error(self, at, text):
        self.assertTrue(any(text in e.value for e in at.error), [e.value for e in at.error])
        self.assertEqual(self.db_paths, [])  # no database read, written or created
        self.assertEqual(at.button, [])      # the page stopped before the profile

    def test_main_database_is_used_and_shown_by_default(self):
        root = self.isolated_app(with_demo_db=True)
        at = self.start(root / "app.py")

        self.assertIn("Base utilisée : data/shoppilot.db", [c.value for c in at.caption])
        self.assertFalse(any("Mode démonstration" in i.value for i in at.info))
        self.assertEqual(set(self.db_paths), {root / "data" / "shoppilot.db"})

    def test_demo_mode_uses_only_the_demo_database(self):
        root = self.isolated_app(with_demo_db=True)
        demo = root / "data" / "shoppilot_demo.db"
        before = demo.read_bytes()
        at = self.start(root / "app.py", SHOPPILOT_DEMO="1")
        self.click(at, "Enregistrer le profil")
        self.click(at, "Analyser les produits")
        at.session_state["inventory_data"] = [saved("A", 4), saved("B", 5)]
        self.click(at, "Enregistrer le stock et actualiser le classement")

        self.assertTrue(any("Mode démonstration · base utilisée : data/shoppilot_demo.db"
                            in i.value for i in at.info))
        self.assertTrue(self.db_paths)
        self.assertEqual({p.resolve() for p in self.db_paths}, {demo.resolve()})
        self.assertEqual(len(self.profile_saves), 1)
        self.assertEqual(len(self.saves), 1)
        self.assertFalse((root / "data" / "shoppilot.db").exists())
        self.assertEqual(demo.read_bytes(), before)  # checked, never initialised

    def test_missing_demo_database_stops_without_creating_anything(self):
        root = self.isolated_app()
        at = self.start(root / "app.py", SHOPPILOT_DEMO="1")

        self.stopped_with_error(at, "base de démonstration introuvable")
        self.assertEqual(sorted(p.name for p in (root / "data").iterdir()), [])

    def test_incorrect_demo_path_never_falls_back_to_the_main_database(self):
        root = self.isolated_app()
        self.make_db(root / "data" / "shoppilot.db")
        main_before = (root / "data" / "shoppilot.db").read_bytes()
        at = self.start(root / "app.py", SHOPPILOT_DEMO="1",
                        SHOPPILOT_DEMO_DB=str(root / "data" / "absente.db"))

        self.stopped_with_error(at, "introuvable")
        self.assertFalse((root / "data" / "absente.db").exists())
        self.assertEqual((root / "data" / "shoppilot.db").read_bytes(), main_before)
        self.assertFalse(any("Base utilisée" in c.value for c in at.caption))

    def test_relative_demo_path_is_resolved_from_the_project(self):
        root = self.isolated_app()
        demo = self.make_db(root / "data" / "autre_demo.db")
        at = self.start(root / "app.py", SHOPPILOT_DEMO="1",
                        SHOPPILOT_DEMO_DB="data/autre_demo.db")

        self.assertTrue(any("data/autre_demo.db" in i.value for i in at.info))
        self.assertEqual({p.resolve() for p in self.db_paths}, {demo.resolve()})

    def test_demo_path_cannot_be_the_main_database_or_a_backup(self):
        root = self.isolated_app()
        main = self.make_db(root / "data" / "shoppilot.db")
        backup = self.make_db(root / "backups" / "shoppilot_backup.db")
        for path, message in ((main, "ne peut pas être la base principale"),
                              (backup, "ne peut pas être une sauvegarde")):
            with self.subTest(path=path.name):
                self.db_paths.clear()
                at = self.start(root / "app.py", SHOPPILOT_DEMO="1",
                                SHOPPILOT_DEMO_DB=str(path))
                self.stopped_with_error(at, message)

    def test_invalid_demo_files_are_refused_and_left_unchanged(self):
        root = self.isolated_app()
        text = root / "data" / "texte.db"
        text.write_text("pas une base", encoding="utf-8")
        other = self.make_db(root / "data" / "incomplete.db", tables=("product_inventory",))
        for path, message in ((text, "n'est pas une base SQLite"),
                              (other, "tables absentes de incomplete.db : business_profile")):
            with self.subTest(path=path.name):
                before = path.read_bytes()
                self.db_paths.clear()
                at = self.start(root / "app.py", SHOPPILOT_DEMO="1",
                                SHOPPILOT_DEMO_DB=str(path))
                self.stopped_with_error(at, message)
                self.assertEqual(path.read_bytes(), before)

    def test_unclear_configuration_stops_the_application(self):
        root = self.isolated_app(with_demo_db=True)
        for environment, message in (
            ({"SHOPPILOT_DEMO": "oui"}, "valeur de SHOPPILOT_DEMO non reconnue"),
            ({"SHOPPILOT_DEMO": "true"}, "valeur de SHOPPILOT_DEMO non reconnue"),
            ({"SHOPPILOT_DEMO_DB": str(root / "data" / "shoppilot_demo.db")},
             "le mode démonstration n'est pas activé"),
        ):
            with self.subTest(environment=environment):
                for name in ("SHOPPILOT_DEMO", "SHOPPILOT_DEMO_DB"):
                    os.environ.pop(name, None)
                self.db_paths.clear()
                at = self.start(root / "app.py", **environment)
                self.stopped_with_error(at, message)

    def test_demo_disabled_with_zero_uses_the_main_database(self):
        root = self.isolated_app(with_demo_db=True)
        at = self.start(root / "app.py", SHOPPILOT_DEMO="0")
        self.assertIn("Base utilisée : data/shoppilot.db", [c.value for c in at.caption])
        self.assertEqual(set(self.db_paths), {root / "data" / "shoppilot.db"})

    def test_database_cannot_change_during_a_session(self):
        root = self.isolated_app(with_demo_db=True)
        at = self.start(root / "app.py", SHOPPILOT_DEMO="1")
        demo_calls = len(self.db_paths)
        os.environ.pop("SHOPPILOT_DEMO")
        at.run()

        self.assertTrue(any("a changé pendant la session" in e.value for e in at.error))
        self.assertEqual(len(self.db_paths), demo_calls)  # main database never used
        self.assertEqual(at.button, [])

    # R4: the Olist price (Brazilian reais) never fills the MAD price column.

    def test_unsaved_products_have_an_empty_mad_price(self):
        self.store = {"B": dict(saved("B", 9), price=450.0)}
        at = self.analyse()
        prices = {row["product_id"]: row["price"] for row in at.session_state["inventory_data"]}

        self.assertIsNone(prices["A"])        # Olist price 100.0 is not shown as MAD
        self.assertEqual(prices["B"], 450.0)  # merchant's saved price is kept

    def test_saving_does_not_store_the_olist_price_as_mad(self):
        at = self.analyse()
        self.click(at, "Enregistrer le stock et actualiser le classement")

        self.assertEqual(len(self.saves), 1)
        self.assertTrue(all(row["price"] is None for row in self.saves[0]), self.saves[0])
        self.assertTrue(self.ranking(at))


if __name__ == "__main__":
    unittest.main()
