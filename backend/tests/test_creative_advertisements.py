import gc
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.main import create_app
from api.settings import Settings
from creative.schemas.advertisements import GeneratedCopy, Variants
from creative.services.claimguard import ClaimGuardUnavailable
from creative.services.advertisements import Proofreading, repair_schema
from creative.services.ollama import OllamaError, OllamaOutputError
from tests.test_copilot import PROFILE
from tests.test_business_api import product
from tests.test_strategy_service import A, simulate

URL = "/api/business/profile"


def variant(title="Une pause qui vous ressemble", body="Retrouvez une parenthèse conviviale autour de notre café et partagez un moment agréable au rythme de votre journée.", cta="Découvrez notre sélection", angle="emotional"):
    return GeneratedCopy.model_construct(title=title, body=body, cta=cta, angle=angle)


def correction(**fields):
    return repair_schema(tuple(fields))(**fields)


class AdvertisingTests(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "test.db"
        self.addCleanup(gc.collect)  # Release SQLite handles before Windows removes the temp directory.
        self.client = self.enterContext(TestClient(create_app(Settings(db_path=path, simulate=simulate))))
        self.client.put(URL, json=PROFILE).raise_for_status()
        self.url = "/api/creative/ads/generate"
        self.brief = dict(product="Café", count=1, language="French", channel="Instagram", tone="friendly")
        self.model = self.enterContext(patch("creative.services.ollama.OllamaChat.generate"))
        self.clean = Proofreading(title="ok", body="ok", cta="ok")
        self.proof = self.enterContext(patch("creative.services.advertisements.proofread", return_value=self.clean))
        self.guard = self.enterContext(patch("creative.services.claimguard.predict", return_value="no_claim_detected"))
        self.model.return_value = Variants(ads=[variant()])

    def test_profile_context_provenance_and_claimguard(self):
        self.brief["notes"] = "Photo : lumière douce et décor beige."
        ads = self.client.post(self.url, json=self.brief).json()
        self.assertEqual(len(ads), 1)
        self.assertEqual(ads[0]["origin"], "generated")
        self.assertTrue(ads[0]["source_model"])
        self.assertFalse(ads[0]["analysis"]["human_validation_required"])
        self.assertFalse(ads[0]["reformulated"])
        self.model.assert_called_once()
        self.assertEqual(self.guard.call_count, 1)
        system = self.model.call_args.args[0][0]["content"]
        context = self.model.call_args.args[0][1]["content"]
        for required in ("Instagram", "friendly", "3-8 words", "15-30 words", "emotional", "visual-only"):
            self.assertIn(required, system)
        for required in (PROFILE["business_name"], PROFILE["target_customers"], "marketing_objective"):
            self.assertIn(required, context)
        self.assertNotIn("1250.99", context)
        self.assertIn("style_note_boundary", context)
        self.assertIn("Photo : lumière douce", context)

    def test_repairs_short_copy_then_accepts_valid_structure(self):
        corrected = variant(title="Le café invite à ralentir", body="Retrouvez une parenthèse conviviale autour de vos envies et partagez un moment agréable au rythme de votre journée.", angle="emotional")
        self.model.side_effect = [Variants(ads=[variant(title="Café sympa", body="Venez boire un café.", cta="Venez")]),
                                  correction(title=corrected.title, body=corrected.body, cta=corrected.cta)]
        result = self.client.post(self.url, json=self.brief)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()[0]["title"], corrected.title)
        self.assertEqual(self.model.call_count, 2)
        repair_messages = self.model.call_args.args[0]
        prompt = repair_messages[1]["content"]
        for expected in ("title: Has 2 words, requires 3-8", "body: Has 4 words, requires 15-30",
                         "cta: Has 1 word, requires 2-5", "Keep the emotional angle"):
            self.assertIn(expected, prompt)

    def test_incremental_repair_keeps_valid_fields_after_schema_error(self):
        original = variant(body="Une pause", cta="Découvrez")
        self.model.side_effect = [
            Variants(ads=[original]),
            correction(body=variant().body, cta="Découvrez le café de notre maison maintenant"),
            OllamaOutputError(502, "invalid correction"),
            correction(cta="Voir la carte"),
        ]
        response = self.client.post(self.url, json=self.brief)
        self.assertEqual(response.status_code, 200, response.text)
        ad, = response.json()
        self.assertEqual((ad["title"], ad["body"], ad["cta"]), (original.title, variant().body, "Voir la carte"))
        for call, keys in zip(self.model.call_args_list[1:], [{"body", "cta"}, {"cta"}, {"cta"}], strict=True):
            schema = call.args[1].model_json_schema()
            self.assertEqual(set(schema["properties"]), keys)
            self.assertFalse(schema["additionalProperties"])
        self.assertIn("cta: Has 7 words, requires 2-5", self.model.call_args.args[0][1]["content"])

    def test_rechecks_whole_ad_for_product_repetition_after_cta_edit(self):
        original = variant(cta="Découvrez")
        self.model.side_effect = [
            Variants(ads=[original]), correction(cta="Découvrez notre café"), correction(cta="Voir la carte")
        ]
        response = self.client.post(self.url, json=self.brief)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.model.call_count, 3)
        self.assertEqual(set(self.model.call_args.args[1].model_fields), {"cta"})
        self.assertEqual(response.json()[0]["body"], original.body)

    def test_quality_repairs_only_broken_fields_before_guard(self):
        broken = variant(title="Une pause qui vous ressem-", cta="Découvrez notre notre sélection")
        self.model.side_effect = [Variants(ads=[broken]), correction(title=variant().title, cta=variant().cta)]
        response = self.client.post(self.url, json=self.brief)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(set(self.model.call_args.args[1].model_fields), {"title", "cta"})
        self.assertEqual(self.proof.call_count, 2)
        self.guard.assert_called_once_with(variant().text())

    def test_inconsistent_product_rejected_after_bounded_corrections(self):
        self.proof.return_value = self.clean.model_copy(update={"body": "product"})
        self.model.side_effect = [Variants(ads=[variant()])] + [correction(body=variant().body)] * 3
        response = self.client.post(self.url, json={**self.brief, "product": "Parfum féminin floral"})
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["error"]["message"], "Ad quality: body:product")
        self.assertEqual(self.model.call_count, 4)
        self.guard.assert_not_called()

    def test_product_mismatch_preserves_on_topic_cta(self):
        wrong = variant(title="Une promenade au jardin", cta="Voir le parfum")
        body = "Explorez notre parfum floral pour choisir une fragrance en accord avec vos envies du moment."
        self.proof.side_effect = [Proofreading(title="ok", body="product", cta="product"), self.clean]
        self.model.side_effect = [Variants(ads=[wrong]), correction(body=body)]
        response = self.client.post(self.url, json={**self.brief, "product": "Parfum féminin floral"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(set(self.model.call_args.args[1].model_fields), {"body"})
        self.assertEqual(response.json()[0]["cta"], wrong.cta)

    def test_failed_proofreading_of_rewrite_keeps_original_alert(self):
        self.guard.side_effect = lambda text: "claim_detected" if "Découvrez" in text else "no_claim_detected"
        typo = self.clean.model_copy(update={"cta": "spelling"})
        self.proof.side_effect = [self.clean, typo, typo]
        self.model.side_effect = [Variants(ads=[variant()]), correction(cta="Voir la cartte"),
                                  correction(cta="Voir la cartte")]
        ad, = self.client.post(self.url, json=self.brief).json()
        self.assertEqual(ad["quality_warning"], "Ad quality: cta:spelling")
        self.assertEqual(ad["cta"], variant().cta)
        self.assertEqual(ad["analysis"]["status"], "claim_detected")
        self.assertFalse(ad["reformulated"])

    def test_retries_invalid_structured_response_with_schema_guidance(self):
        self.model.side_effect = [OllamaOutputError(502, "invalid structured answer"), Variants(ads=[variant()])]
        response = self.client.post(self.url, json=self.brief)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.model.call_count, 2)
        self.assertIn("schema_issue", self.model.call_args.args[0][-1]["content"])

    def test_rejects_bad_copy_after_limited_corrections(self):
        self.model.side_effect = [Variants(ads=[variant(title="Titre")])] + [correction(title="Titre")] * 3
        response = self.client.post(self.url, json=self.brief)
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.model.call_count, 4)
        self.guard.assert_not_called()

    def test_distinct_angles_for_multiple_drafts_and_languages(self):
        self.brief.update(count=3, language="both")
        angles = ["emotional", "customer_benefit", "lifestyle"]
        self.model.side_effect = [
            Variants(ads=[variant(angle=angles[0])]),
            Variants(ads=[variant(title="Une pause pensée pour vous", angle=angles[1])]),
            Variants(ads=[variant(title="Une pause accompagne vos envies", angle=angles[2])]),
            Variants(ads=[variant("A pause that feels like yours", "Enjoy a welcoming coffee break and share a pleasant moment that fits naturally into the rhythm of your day.", "Explore our selection", angles[0])]),
            Variants(ads=[variant("Coffee made for your routine", "Find a simple moment to reset with coffee and make space for an easy, enjoyable pause in your everyday routine.", "Find your next cup", angles[1])]),
            Variants(ads=[variant("Bring coffee into your day", "Settle into a relaxed coffee moment, connect with people around you and let the day take on a more welcoming pace.", "Discover the experience", angles[2])]),
        ]
        response = self.client.post(self.url, json=self.brief)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([ad["language"] for ad in response.json()], ["French"] * 3 + ["English"] * 3)
        self.assertEqual(self.model.call_count, 6)
        self.assertEqual(self.guard.call_count, 6)

    def test_floral_perfume_repairs_only_invalid_ad(self):
        self.brief.update(product="parfum féminin floral", tone="professional")
        first = variant("Une émotion en fleurs",
                        "Laissez le parfum féminin floral accompagner vos instants de douceur et évoquer le souvenir de vos promenades au jardin.",
                        "Découvrez la fragrance")
        second = variant("Votre rendez-vous avec les fleurs",
                         "Explorez notre parfum féminin floral pour choisir une fragrance en accord avec vos envies du moment.",
                         "Voir le parfum", "customer_benefit")
        third = variant("Un matin au jardin",
                        "Avant de partir pour votre promenade du matin, ajoutez une note de parfum féminin floral à votre rituel.",
                        "Découvrir la fragrance", "lifestyle")
        fourth = variant("La douceur des fleurs",
                         "Pour vos soirées, choisissez un parfum féminin floral qui évoque la simplicité et la douceur des fleurs.",
                         "Explorez la fragrance", "elegance")
        fifth = variant("Découvrez votre univers floral",
                        "Quelles fleurs évoquent vos plus beaux souvenirs ? Venez découvrir notre parfum féminin floral et partagez vos impressions.",
                        "Partagez vos impressions", "discovery")
        for count in range(1, 6):
            with self.subTest(count=count):
                self.model.reset_mock()
                self.guard.reset_mock()
                expected = [first, second, third, fourth, fifth][:count]
                candidates = [Variants(ads=[ad]) for ad in expected]
                index = count // 2
                candidates[index:index+1] = [
                    Variants(ads=[expected[index].model_copy(update={"cta": "Shop now"})]),
                    correction(cta=expected[index].cta),
                ]
                self.model.side_effect = candidates
                response = self.client.post(self.url, json={**self.brief, "count": count})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual([ad["title"] for ad in response.json()], [ad.title for ad in expected])
                self.assertEqual([ad["cta"] for ad in response.json()], [ad.cta for ad in expected])
                self.assertEqual(self.model.call_count, count + 1)
                self.assertEqual(self.guard.call_count, count)
                prompt = self.model.call_args_list[index + 1].args[0][1]["content"]
                repair = json.loads(prompt.splitlines()[0])
                self.assertIn("cta: Has 2 words, requires 2-5 words. Write in French.", prompt)
                self.assertEqual(repair["earlier_drafts"], [ad.model_dump() for ad in expected[:index]])

    def test_language_checked_per_field_and_shared_repair_limit(self):
        self.model.side_effect = [
            OllamaOutputError(502, "invalid structured answer"),
            Variants(ads=[variant(title="Find your next coffee", cta="Shop now",
                                  body="Enjoy a welcoming coffee break and share a pleasant moment that fits naturally into the rhythm of your day.")]),
            correction(title=variant().title, body=variant().body, cta="Shop now"),
            correction(cta="Shop now"),
        ]
        response = self.client.post(self.url, json=self.brief)
        self.assertEqual(response.status_code, 502, response.text)
        self.assertEqual(self.model.call_count, 4)
        self.assertIn("cta", response.json()["error"]["message"])
        self.guard.assert_not_called()

    def test_service_errors_are_not_copy_corrections(self):
        for status in (502, 503, 504):
            with self.subTest(status=status):
                self.model.reset_mock()
                self.model.side_effect = OllamaError(status, "service error")
                self.assertEqual(self.client.post(self.url, json=self.brief).status_code, status)
                self.model.assert_called_once()
                self.guard.assert_not_called()

    def test_unverified_claims_trigger_correction_before_guard(self):
        unsafe = variant(body="Savourez un café artisanal et biologique, préparé avec des ingrédients frais pour une pause unique à partager chaque jour.")
        self.model.side_effect = [Variants(ads=[unsafe]), correction(body=variant().body)]
        response = self.client.post(self.url, json=self.brief)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.model.call_count, 2)
        self.guard.assert_called_once()
        self.assertNotIn("biologique", self.guard.call_args.args[0])

    def test_unconfirmed_quality_word_triggers_correction(self):
        unsafe = variant(body="Retrouvez une expérience unique autour de votre café et partagez un moment agréable au rythme de votre journée.")
        self.model.side_effect = [Variants(ads=[unsafe]), correction(body=variant().body)]
        response = self.client.post(self.url, json=self.brief)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.model.call_count, 2)
        self.assertNotIn("unique", response.json()[0]["body"].casefold())

    def test_unconfirmed_handmade_origin_triggers_correction(self):
        unsafe = variant(body="Notre café fait main à Rabat apporte une touche de douceur dans votre journée. Prenez le temps de savourer chaque instant.")
        self.model.side_effect = [Variants(ads=[unsafe]), correction(body=variant().body)]
        response = self.client.post(self.url, json=self.brief)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.model.call_count, 2)
        self.assertNotIn("fait main", response.json()[0]["body"].casefold())

    def test_flagged_body_only_is_rewritten_and_reanalyzed(self):
        original = variant()
        updated = "Prenez le temps de découvrir notre café et partagez une pause avec vos proches au fil de la journée."
        self.guard.side_effect = lambda text: "claim_detected" if original.body in text else "no_claim_detected"
        self.model.side_effect = [Variants(ads=[original]), correction(body=updated)]
        ad, = self.client.post(self.url, json=self.brief).json()
        self.assertTrue(ad["reformulated"])
        self.assertEqual((ad["title"], ad["body"], ad["cta"]), (original.title, updated, original.cta))
        self.assertEqual(set(self.model.call_args.args[1].model_fields), {"body"})
        self.assertIn("emotional", self.model.call_args.args[0][0]["content"])
        self.guard.assert_called_with(variant(body=updated).text())
        self.assertEqual(ad["analysis"]["status"], "no_claim_detected")
        self.assertNotIn("approval_token", ad)

    def test_persistent_claim_keeps_final_alert_after_two_rewrites(self):
        self.guard.side_effect = lambda text: "claim_detected" if "pause" in text else "no_claim_detected"
        self.model.side_effect = [Variants(ads=[variant()]), correction(title="La pause du matin"),
                                  correction(title="Une pause entre amis")]
        ad, = self.client.post(self.url, json=self.brief).json()
        self.assertEqual(self.model.call_count, 3)
        self.assertEqual(ad["title"], "Une pause entre amis")
        self.assertTrue(ad["analysis"]["human_validation_required"])
        self.assertEqual(ad["analysis"]["status"], "claim_detected")
        self.guard.assert_called_with(variant(title=ad["title"]).text())

    def test_bad_rewrites_never_replace_flagged_draft(self):
        self.guard.side_effect = lambda text: "uncertain" if "Découvrez" in text else "no_claim_detected"
        self.model.side_effect = [Variants(ads=[variant()]), correction(cta="Voir"), correction(cta="Shop now")]
        ad, = self.client.post(self.url, json=self.brief).json()
        self.assertEqual(self.model.call_count, 3)
        self.assertFalse(ad["reformulated"])
        self.assertEqual(ad["cta"], variant().cta)
        self.assertEqual(ad["analysis"]["status"], "uncertain")

    def test_rewrite_cannot_duplicate_another_draft(self):
        second = variant(title="Une pause pour chacun", angle="customer_benefit")
        self.guard.side_effect = lambda text: "claim_detected" if second.title in text else "no_claim_detected"
        self.model.side_effect = [Variants(ads=[variant()]), Variants(ads=[second]),
                                  correction(title=variant().title), correction(title="La pause du matin")]
        ads = self.client.post(self.url, json={**self.brief, "count": 2}).json()
        self.assertEqual([ad["title"] for ad in ads], [variant().title, "La pause du matin"])
        self.assertEqual(self.model.call_count, 4)

    def test_reanalysis_failure_retains_prior_alert(self):
        self.guard.side_effect = ["claim_detected", "no_claim_detected", "no_claim_detected",
                                  "claim_detected", RuntimeError("offline")]
        self.model.side_effect = [Variants(ads=[variant()]), correction(cta="Voir la carte")]
        ad, = self.client.post(self.url, json=self.brief).json()
        self.assertEqual(ad["cta"], variant().cta)
        self.assertTrue(ad["analysis"]["human_validation_required"])
        self.assertFalse(ad["reformulated"])

    def test_unsupported_promotion_and_model_failure_preserve_warning(self):
        self.guard.side_effect = lambda text: "claim_detected" if "Découvrez" in text else "no_claim_detected"
        self.model.side_effect = [Variants(ads=[variant()]), correction(cta="Découvrez nos promotions"),
                                  OllamaError(504, "timeout")]
        ad, = self.client.post(self.url, json=self.brief).json()
        self.assertEqual(self.model.call_count, 3)
        self.assertEqual(ad["cta"], variant().cta)
        self.assertTrue(ad["analysis"]["human_validation_required"])
        self.assertFalse(ad["reformulated"])

    def test_unavailable_claimguard_never_approved(self):
        with patch("creative.services.advertisements.analyze_text", side_effect=ClaimGuardUnavailable):
            ads = self.client.post(self.url, json=self.brief).json()
        self.assertIsNone(ads[0]["analysis"])

    def test_product_is_not_a_price_list_and_invalid_input(self):
        for product in ("Pizza 50 MAD", "Free pizza", "Pizza -20%", "Pizza offerte"):
            self.assertEqual(self.client.post(self.url, json={**self.brief, "product": product}).status_code, 422)
        self.model.assert_not_called()
        for invalid in (dict(product=" "), dict(count=6), dict(language="xx")):
            self.assertEqual(self.client.post(self.url, json={**self.brief, **invalid}).status_code, 422)

    def test_missing_profile(self):
        with tempfile.TemporaryDirectory() as folder, TestClient(
                create_app(Settings(db_path=Path(folder) / "empty.db"))) as client:
            self.assertEqual(client.post(self.url, json=self.brief).status_code, 409)
        self.model.assert_not_called()

    def test_saved_product_uses_shop_spelling_without_price_or_stock(self):
        self.client.put("/api/business/catalogue", json={"rows": [product(A, "Café Azur")]}).raise_for_status()
        self.client.post(self.url, json={**self.brief, "product": "café azur"}).raise_for_status()
        prompt = self.model.call_args.args[0][1]["content"]
        self.assertIn("Café Azur", prompt)
        self.assertNotIn("180 MAD", prompt)


class OllamaAdSchemaTests(unittest.TestCase):
    @patch("copilot.services.ollama.httpx2.post")
    def test_single_ad_schema_rejects_extra_drafts(self, post):
        from creative.services.ollama import OllamaChat, OllamaSettings

        client = OllamaChat(OllamaSettings.from_environment())
        response = post.return_value
        response.status_code = 200
        response.is_success = True
        for count in (0, 3):
            content = json.dumps({"ads": [variant().model_dump()] * count})
            response.json.return_value = {"done": True, "message": {"role": "assistant", "content": content}}
            with self.assertRaises(OllamaOutputError):
                client.generate([], Variants)
            schema = post.call_args.kwargs["json"]["format"]["properties"]["ads"]
            self.assertEqual((schema["minItems"], schema["maxItems"]), (1, 1))


if __name__ == "__main__":
    unittest.main()
