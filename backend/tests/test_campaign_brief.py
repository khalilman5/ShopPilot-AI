"""CampaignBrief: built only from existing outputs, strict and serialisable."""

import dataclasses
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from strategy.brief import (
    PROHIBITED_CLAIMS,
    CampaignBrief,
    _commercial_name,
    build_campaign_brief,
    compute_brief_id,
)
from strategy.channels import select_channels
from strategy.models import BusinessProfile, ProductCandidate
from strategy.scoring import rank_products
from test_gemini import APPEL_INFO, Campagne, nom_commercial, verifier_campagne

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 22, 14, 45, tzinfo=timezone.utc)
ACTIONS = [
    ("reel", "Filmer le sac porté à l'épaule sous plusieurs angles.", 60),
    ("autre", "Publier une photo en gros plan du sac sur le fil.", 30),
    ("story", "Publier une Story avec un sondage sur le style préféré.", 45),
    ("autre", "Répondre aux commentaires reçus sous le Reel.", 30),
    ("autre", "Partager en Story une question ouverte sur les tenues.", 45),
    ("autre", "Publier un récapitulatif du produit avec son nom.", 30),
    ("autre", "Compter une seule fois chaque compte qui envoie INFO en DM.", 60),
]


def profile(**values):
    base = dict(
        business_name="Boutique Démo", objectives=("increase_sales",),
        objective_weights={"increase_sales": 5}, budget_mad=2000.0, available_minutes=450,
        city="Rabat", business_type="fashion", sector="sacs à main",
        available_channels=("instagram", "whatsapp"),
        target_customers="Jeunes femmes actives", target_customers_basis="assumption",
        has_physical_store=False, has_customer_contacts=False,
    )
    base.update(values)
    return BusinessProfile(**base)


def candidates(stock_a=12, stock_b=8, name_a="Sac à main Pink Pearle", engagement_a=10.3):
    return [
        ProductCandidate("a" * 32, name_a, 1.34, 1.0, 7.0, stock_a, engagement_a, 250.0,
                         "fashion_bags_accessories"),
        ProductCandidate("b" * 32, "Sac à main Black", 0.45, 2.0, 4.0, stock_b, None, 450.0,
                         "fashion_bags_accessories"),
    ]


def campaign(reel="Le sac du jour.\n\n" + APPEL_INFO["fr"],
             story="Comment le porteriez-vous ?\n\n" + APPEL_INFO["fr"], actions=ACTIONS):
    return Campagne.model_validate({
        "plan": [{"jour": d, "format": f, "action": a, "minutes": m, "cout_mad": 0}
                 for d, (f, a, m) in enumerate(actions, start=1)],
        "legende_reel": reel, "texte_story": story, "suivi_dm": "Compter INFO.",
    })


def build(prof=None, items=None, with_campaign=True, price_mad=250.0, language="fr", **values):
    prof = prof or profile()
    items = items or candidates()
    result = rank_products(items, prof)
    score = result.recommended_product or result.ranked_products[0]
    candidate = next(c for c in items if c.product_id == score.product_id)
    arguments = dict(
        profile=prof, strategy=result, product_score=score, candidate=candidate,
        channels=select_channels(prof), simulation_week="2018-06-16", language=language,
        price_mad=price_mad, campaign=campaign() if with_campaign else None, generated_at=NOW,
    )
    arguments.update(values)
    return build_campaign_brief(**arguments), result, candidate


class BuilderTests(unittest.TestCase):

    def test_complete_brief_restates_existing_outputs(self):
        brief, result, candidate = build()
        score = result.recommended_product

        self.assertEqual(brief.status, "complete")
        self.assertEqual(brief.product.product_id, score.product_id)
        self.assertEqual(brief.product.commercial_name, "Sac à main Pink Pearle")
        self.assertEqual(brief.product.selection_reasons, score.reasons)
        self.assertEqual(brief.product.warnings, score.warnings)
        self.assertEqual(brief.product.indicators["strategic_score"].value, score.total_score)
        self.assertEqual(brief.product.indicators["demand_score"].value, score.demand_score)
        self.assertEqual(brief.product.indicators["engagement_rate"].value,
                         candidate.engagement_score)
        self.assertEqual(brief.product.indicators["projected_units_next_7d"].source,
                         "olist_simulation")
        self.assertEqual(brief.business.marketing_budget_mad, 2000.0)
        self.assertEqual(brief.constraints.campaign_budget_mad, 0.0)
        self.assertEqual(brief.business.weekly_minutes, 450)
        self.assertEqual(brief.business.channels_used, ("Instagram", "WhatsApp Business"))

    def test_schedule_and_content_come_from_the_campaign(self):
        brief, _, _ = build()
        source = campaign()

        self.assertEqual([i.action for i in brief.schedule.items], [d.action for d in source.plan])
        self.assertEqual([i.format for i in brief.schedule.items],
                         ["reel", "other", "story", "other", "other", "other", "other"])
        self.assertEqual(brief.schedule.total_minutes, 300)
        self.assertEqual(brief.schedule.max_minutes, 450)
        self.assertTrue(all(i.channel == "instagram" for i in brief.schedule.items))
        reel, story = brief.content
        self.assertEqual((reel.format, reel.day, reel.caption), ("reel", 1, source.legende_reel))
        self.assertEqual((story.format, story.day, story.caption), ("story", 3, source.texte_story))
        self.assertEqual(reel.call_to_action.keyword, "INFO")

    def test_darija_call_to_action_is_recognised(self):
        brief, _, _ = build(language="ary", campaign=campaign(
            reel="صاك ديال النهار.\n\n" + APPEL_INFO["ary"], story="شنو رأيك؟\n\n" + APPEL_INFO["ary"]))
        self.assertEqual(brief.language, "ary")
        self.assertTrue(all(c.call_to_action.keyword == "INFO" for c in brief.content))

    def test_missing_call_to_action_stays_empty(self):
        brief, _, _ = build(campaign=campaign(reel="Le sac du jour.", story="Une question ?"))
        self.assertTrue(all(c.call_to_action is None for c in brief.content))

    def test_strategy_fields_are_not_generated(self):
        brief, _, _ = build()
        self.assertEqual(brief.strategy.status, "not_generated")
        self.assertEqual(brief.strategy.primary_objective, "increase_sales")
        for field in ("positioning", "campaign_angle", "main_message", "value_proposition",
                      "tone", "rationale"):
            self.assertIsNone(getattr(brief.strategy, field))
        for item in brief.content:
            self.assertIsNone(item.hook)
            self.assertIsNone(item.visual_direction)
            self.assertIsNone(item.objective)
        self.assertTrue(all(i.objective is None for i in brief.schedule.items))

    def test_primary_objective_follows_the_merchant_weights(self):
        prof = profile(objectives=("increase_sales", "clear_stock"),
                       objective_weights={"increase_sales": 2, "clear_stock": 6})
        brief, _, _ = build(prof=prof)
        self.assertEqual(brief.strategy.primary_objective, "clear_stock")
        self.assertEqual([(o.id, o.weight) for o in brief.business.objectives],
                         [("clear_stock", 0.75), ("increase_sales", 0.25)])

    def test_strategy_only_brief_without_campaign(self):
        brief, _, _ = build(with_campaign=False)
        self.assertEqual(brief.status, "strategy_only")
        self.assertEqual(brief.content, ())
        self.assertIsNone(brief.schedule)
        self.assertIsNone(brief.validation)


class StockAndPriceTests(unittest.TestCase):

    def test_unknown_stock_is_never_zero(self):
        brief, _, _ = build(items=candidates(stock_a=None, stock_b=None))
        self.assertEqual(brief.product.stock_state, "unknown")
        self.assertIsNone(brief.product.stock_quantity)
        self.assertIn("Stock inconnu", brief.constraints.stock_limitation)
        self.assertTrue(any("Stock du produit non renseigné" in m
                            for m in brief.constraints.missing_information))

    def test_positive_stock(self):
        brief, _, _ = build()
        self.assertEqual((brief.product.stock_state, brief.product.stock_quantity), ("in_stock", 12))

    def test_sold_out_product_is_never_recommended(self):
        brief, result, _ = build(items=candidates(stock_a=0, stock_b=8))
        self.assertEqual(brief.product.product_id, "b" * 32)
        self.assertEqual(result.recommended_product.product_id, "b" * 32)

    def test_everything_sold_out_gives_a_follow_up_brief_without_content(self):
        brief, result, _ = build(items=candidates(stock_a=0, stock_b=0))
        self.assertIsNone(result.recommended_product)
        self.assertEqual(brief.status, "follow_up_only")
        self.assertFalse(brief.product.eligible_for_promotion)
        self.assertEqual(brief.product.stock_state, "out_of_stock")
        self.assertEqual(brief.content, ())
        self.assertIsNotNone(brief.schedule)
        self.assertIn("rupture", brief.constraints.stock_limitation)

    def test_unconfirmed_price_is_absent(self):
        brief, _, _ = build(price_mad=None)
        self.assertIsNone(brief.product.price)
        self.assertTrue(any("Prix en MAD non confirmé" in m
                            for m in brief.constraints.missing_information))

    def test_confirmed_price_is_in_mad(self):
        brief, _, _ = build(price_mad=250.0)
        self.assertEqual((brief.product.price.amount, brief.product.price.currency), (250.0, "MAD"))


class OptionalDataTests(unittest.TestCase):

    def test_missing_optional_information_stays_empty(self):
        prof = profile(city=None, business_type=None, sector=None, target_customers=None,
                       available_channels=None, has_physical_store=None,
                       has_customer_contacts=None)
        items = candidates(name_a="Produit " + "a" * 32, engagement_a=None)
        brief, _, _ = build(prof=prof, items=items, price_mad=None)

        b = brief.business
        self.assertEqual((b.city, b.business_type, b.sector, b.target_audience, b.channels_used,
                          b.has_physical_store, b.has_customer_contacts), (None,) * 7)
        self.assertIsNone(brief.product.commercial_name)
        self.assertIsNone(brief.product.indicators["engagement_rate"].value)
        missing = " ".join(brief.constraints.missing_information)
        for text in ("Nom commercial non renseigné", "Statistiques Instagram",
                     "Prix en MAD non confirmé", "Profil : "):
            self.assertIn(text, missing)
        self.assertNotIn("Clientèle visée : hypothèse",
                         " ".join(brief.constraints.assumptions))

    def test_target_audience_keeps_its_reliability(self):
        brief, _, _ = build()
        self.assertEqual(brief.business.target_audience.basis, "assumption")
        self.assertIn("Clientèle visée : hypothèse du commerçant, non vérifiée.",
                      brief.constraints.assumptions)
        brief, _, _ = build(prof=profile(target_customers_basis="customer_data"))
        self.assertEqual(brief.business.target_audience.basis, "customer_data")

    def test_no_channel_used_stays_an_empty_tuple(self):
        brief, _, _ = build(prof=profile(available_channels=()))
        self.assertEqual(brief.business.channels_used, ())

    def test_commercial_name_rule_matches_the_campaign_module(self):
        reference = "a" * 32
        for name in ("Sac rose", "  Sac rose  ", "", None, f"Produit {reference}",
                     f"Sac {reference}", "Produit"):
            with self.subTest(name=name):
                self.assertEqual(_commercial_name(name, reference), nom_commercial(name, reference))


class ChannelTests(unittest.TestCase):

    def test_only_instagram_is_executed(self):
        brief, _, _ = build()
        roles = {c.channel_id: c.role for c in brief.channels}
        self.assertEqual(roles["instagram"], "executed")
        self.assertEqual(list(roles.values()).count("executed"), 1)
        self.assertEqual({c.platform for c in brief.content}, {"instagram"})

    def test_unsuitable_channels_are_marked(self):
        brief, _, _ = build()
        selection = {r.channel_id: r for r in select_channels(profile()).recommendations}
        for plan in brief.channels:
            with self.subTest(channel=plan.channel_id):
                source = selection[plan.channel_id]
                self.assertEqual(plan.suitability_score, source.suitability_score)
                self.assertEqual(plan.level, source.level)
                if plan.channel_id != "instagram":
                    expected = ("not_suitable" if source.level == "non_adapte"
                                else "recommended_not_generated")
                    self.assertEqual(plan.role, expected)
        self.assertIn("not_suitable", {c.role for c in brief.channels})  # e-mail, no contact list


class SerialisationTests(unittest.TestCase):

    def test_json_round_trip(self):
        brief, _, _ = build()
        text = brief.to_json()
        self.assertEqual(CampaignBrief.from_json(text), brief)
        self.assertEqual(CampaignBrief.from_dict(json.loads(text)), brief)
        data = json.loads(text)
        self.assertEqual(data["schema_version"], "1.0")
        self.assertEqual(data["generated_at"], "2026-12-22T14:45:00+00:00")

    def test_identifier_is_stable_and_content_based(self):
        first, _, _ = build()
        later, _, _ = build(generated_at=datetime(2027, 1, 1, tzinfo=timezone.utc))
        self.assertEqual(first.brief_id, later.brief_id)
        self.assertEqual(first.brief_id, compute_brief_id(first))
        for changed in (build(language="ary")[0], build(price_mad=None)[0],
                        build(items=candidates(stock_a=0))[0]):
            self.assertNotEqual(changed.brief_id, first.brief_id)

    def test_models_are_frozen(self):
        brief, _, _ = build()
        with self.assertRaises(ValidationError):
            brief.status = "strategy_only"

    def test_json_schema_is_exported_and_documented(self):
        schema = CampaignBrief.model_json_schema()
        self.assertIn("product", schema["properties"])
        documented = json.loads((ROOT / "docs" / "campaign_brief.schema.json")
                                .read_text(encoding="utf-8"))
        self.assertEqual(documented, schema, "Regenerate docs/campaign_brief.schema.json")

    def test_documented_example_is_a_valid_brief(self):
        text = (ROOT / "docs" / "campaign_brief.example.json").read_text(encoding="utf-8")
        example = CampaignBrief.from_json(text)
        self.assertEqual(example.status, "complete")


class InvalidDataTests(unittest.TestCase):

    def data(self, **changes):
        brief, _, _ = build()
        data = json.loads(brief.to_json())
        for path, value in changes.items():
            target = data
            *parents, last = path.split("__")
            for part in parents:
                target = target[int(part)] if part.isdigit() else target[part]
            target[last] = value
        return data

    def refuse(self, data, text):
        with self.assertRaises(ValidationError) as caught:
            CampaignBrief.from_dict(data)
        self.assertIn(text, str(caught.exception))

    def test_unknown_field_is_refused(self):
        self.refuse(self.data(product__colour="pink"), "Extra inputs are not permitted")

    def test_tampered_content_changes_the_identifier(self):
        self.refuse(self.data(product__stock_quantity=13), "brief_id does not match")

    def test_wrong_types_are_refused(self):
        self.refuse(self.data(product__stock_quantity="12"), "Input should be a valid integer")
        self.refuse(self.data(product__price={"amount": 250.0, "currency": "EUR"}), "MAD")

    def test_inconsistent_stock_is_refused(self):
        self.refuse(self.data(product__stock_state="unknown"), "stock_state must be")
        self.refuse(self.data(product__stock_quantity=None), "stock_state must be")

    def test_negative_or_inconsistent_schedule_is_refused(self):
        self.refuse(self.data(schedule__items__0__estimated_minutes=-1), "greater than or equal")
        self.refuse(self.data(schedule__total_minutes=299), "total_minutes must equal")
        self.refuse(self.data(schedule__max_minutes=100), "exceeds the merchant's weekly time")

    def test_cost_above_the_campaign_budget_is_refused(self):
        data = self.data(schedule__items__1__cost_mad=50.0, schedule__total_cost_mad=50.0)
        self.refuse(data, "exceeds the campaign budget")

    def test_complete_brief_needs_content(self):
        self.refuse(self.data(content=[]), "a complete brief needs content")

    def test_strategy_text_requires_generated_status(self):
        self.refuse(self.data(strategy__main_message="Inventé"), "not_generated strategy")

    def test_other_channel_cannot_be_executed(self):
        data = self.data()
        for plan in data["channels"]:
            if plan["channel_id"] == "tiktok":
                plan["role"] = "executed"
        self.refuse(data, "only one channel is executed")

    def test_builder_refuses_mismatched_products(self):
        prof = profile()
        items = candidates()
        result = rank_products(items, prof)
        with self.assertRaises(ValueError):
            build_campaign_brief(
                profile=prof, strategy=result, product_score=result.ranked_products[0],
                candidate=items[1] if result.ranked_products[0].product_id == items[0].product_id
                else items[0],
                channels=select_channels(prof), simulation_week="2018-06-16", language="fr",
                generated_at=NOW)

    def test_builder_refuses_dates_without_time_zone_or_bad_week(self):
        with self.assertRaises(ValueError):
            build(generated_at=datetime(2026, 12, 22))
        with self.assertRaises(ValueError):
            build(simulation_week="16/06/2018")


class ProhibitedClaimsTests(unittest.TestCase):
    """Each listed category is refused by verifier_campagne today."""

    SAMPLES = {
        "physical_store_action": ("action", "Installer le sac en vitrine du magasin.",
                                  dict(magasin_physique=True)),
        "store_mention_without_store": ("draft", "Passez nous voir en boutique.", {}),
        "email_or_list_messaging": ("action", "Envoyer un e-mail à la liste de clientes.",
                                    dict(contacts_clients=True)),
        "unsolicited_messages": ("action", "Envoyer un message privé à tous les abonnés.", {}),
        "other_platforms": ("action", "Publier la vidéo sur TikTok.", {}),
        "paid_promotion": ("action", "Sponsoriser le Reel pour toucher plus de monde.", {}),
        "sales_figures_and_forecasts": ("draft", "Déjà 50 ventes cette semaine !", {}),
        "availability_without_stock": ("draft", "Disponible maintenant !", {}),
        "scarcity_and_urgency": ("draft", "Dernières pièces !", dict(stock_reel=12)),
        "delivery_terms": ("draft", "Livraison gratuite partout au Maroc.", {}),
        "payment_terms": ("draft", "Paiement à la livraison.", {}),
        "returns_and_refunds": ("draft", "Échange possible sous 7 jours.", {}),
        "invented_social_proof": ("draft", "Nos clientes adorent ce sac : 5 étoiles !", {}),
        "discounts": ("draft", "-20 % sur le sac aujourd'hui.", {}),
        "unconfirmed_price": ("draft", "Le sac à 199 MAD.", dict(prix_mad=250.0)),
        "unconfirmed_product_features": ("draft", "Un sac en cuir véritable.", {}),
        "technical_references": ("draft", "Réf. " + "d017a2151d543a9885604dc62a3d9dcc", {}),
    }

    def test_every_category_has_a_sample(self):
        self.assertEqual(set(self.SAMPLES), {claim_id for claim_id, _ in PROHIBITED_CLAIMS})

    def test_every_category_is_refused_by_the_validator(self):
        for claim_id, (where, text, conditions) in self.SAMPLES.items():
            with self.subTest(claim=claim_id):
                actions = list(ACTIONS)
                if where == "action":
                    actions[2] = ("story", text, 45)
                    found = verifier_campagne(campaign(actions=actions), **conditions)
                else:
                    found = verifier_campagne(campaign(reel=text), **conditions)
                self.assertTrue(found, f"{claim_id}: {text}")

    def test_brief_lists_every_category(self):
        brief, _, _ = build()
        self.assertEqual([c.id for c in brief.constraints.prohibited_claims],
                         [claim_id for claim_id, _ in PROHIBITED_CLAIMS])
        self.assertEqual(brief.constraints.allowed_feature_source, "product_name_only")


if __name__ == "__main__":
    unittest.main()
