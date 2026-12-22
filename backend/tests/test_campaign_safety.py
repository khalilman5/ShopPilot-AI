"""Campaign safety: profile conditions, social proof, discounts and prices.

Gemini is never called: appeler_gemini is replaced by a mock response.
"""

import itertools
import json
import types
import unittest
from unittest.mock import patch

import test_gemini
from google.genai.errors import ServerError
from test_gemini import (
    CampagneIncoherente,
    Campagne,
    generer_campagne,
    APPEL_INFO,
    message_erreur_gemini,
    nom_commercial,
    prix_confirme_mad,
    verifier_campagne,
)

STATES = (True, False, None)


# Seven different, harmless actions: the variety check refuses repetitions.
DEFAULT_ACTIONS = {
    1: "Tourner un Reel montrant le sac porté à l'épaule.",
    2: "Publier une Story avec un sondage sur les couleurs préférées.",
    3: "Publier une photo du sac sur fond clair.",
    4: "Répondre aux commentaires reçus sous la publication.",
    5: "Mettre à jour la bio du profil avec le nom du produit.",
    6: "Partager en Story une question ouverte aux abonnés.",
    7: "Compter les messages INFO reçus.",
}


# Neutral default story: « Nouveau sac » is now a novelty claim (see SalesConditionTests).
def plan(actions=None, reel="Découvrez notre sac.", story="Notre sac du jour.",
         suivi="Compter INFO."):
    actions = actions or {}
    formats = ["reel", "story"] + ["autre"] * 5
    return {
        "plan": [
            {"jour": d, "format": f, "action": actions.get(d, DEFAULT_ACTIONS[d]),
             "minutes": 5, "cout_mad": 0}
            for d, f in enumerate(formats, start=1)
        ],
        "legende_reel": reel, "texte_story": story, "suivi_dm": suivi,
    }


def campaign(**values):
    return Campagne.model_validate(plan(**values))


def problems(text, where="action", **conditions):
    if where == "action":
        return verifier_campagne(campaign(actions={3: text}), **conditions)
    return verifier_campagne(campaign(reel=text), **conditions)


class Generation(unittest.TestCase):
    """Calls generer_campagne with a mock Gemini response."""

    def generate(self, data=None, budget=0, temps_max=120, stock=5,
                 nom_produit="Sac mock", **values):
        self.prompts = []

        def fake(client, prompt):
            self.prompts.append(prompt)
            return types.SimpleNamespace(text=json.dumps(data or plan()))

        with patch.object(test_gemini, "appeler_gemini", fake):
            return generer_campagne(
                None, "2018-06-16", 1, 1.0, budget, temps_max,
                stock_reel=stock, nom_produit=nom_produit, **values)


class PromptConditionTests(Generation):

    def test_both_conditions_are_always_stated(self):
        for store, contacts in itertools.product(STATES, STATES):
            with self.subTest(store=store, contacts=contacts):
                self.generate(magasin_physique=store, contacts_clients=contacts)
                prompt = self.prompts[0]
                labels = {True: "Oui", False: "Non", None: "Non renseigné"}
                self.assertIn(f"Magasin physique : {labels[store]}\n", prompt)
                self.assertIn(
                    "Liste de contacts clients ayant accepté de recevoir des messages : "
                    f"{labels[contacts]}\n", prompt)
                self.assertIn("contactent spontanément la boutique", prompt)

    def test_state_specific_rules(self):
        expected = {
            ("magasin", True): "ne propose aucune action physique en magasin",
            ("magasin", False): "ne propose jamais de vitrine",
            ("magasin", None): "condition non confirmée. Ne propose aucune vitrine",
            ("contacts", True): "explicitement accepté de recevoir des messages marketing",
            ("contacts", False): "ne propose jamais d'e-mail",
            ("contacts", None): "condition non confirmée. Ne propose aucun e-mail",
        }
        for (kind, state), words in expected.items():
            with self.subTest(kind=kind, state=state):
                values = ({"magasin_physique": state} if kind == "magasin"
                          else {"contacts_clients": state})
                self.generate(**values)
                self.assertIn(words, self.prompts[0])

    def test_defaults_mean_not_provided(self):
        self.generate()
        self.assertIn("Magasin physique : Non renseigné", self.prompts[0])
        self.assertNotIn("petite boutique", self.prompts[0])

    def test_social_proof_and_discount_rules_apply_to_every_stock_state(self):
        for stock in (None, 0, 5):
            with self.subTest(stock=stock):
                self.generate(stock=stock)
                prompt = self.prompts[0]
                self.assertIn("quel que soit l'état du stock", prompt)
                self.assertIn("N'invente aucun témoignage, avis, note", prompt)
                self.assertIn("Ne propose aucune remise, réduction", prompt)
                self.assertIn("si une photo authentique", prompt)


class PricePromptTests(Generation):

    def test_unconfirmed_price_is_never_given(self):
        self.generate()
        prompt = self.prompts[0]
        self.assertIn("Prix : non confirmé. Ne mentionne aucun prix", prompt)
        self.assertNotIn("Prix : 49", prompt)

    def test_confirmed_price_is_labelled_in_mad(self):
        self.generate(prix_mad=250.0)
        self.assertIn("Prix confirmé par le commerçant : 250 MAD", self.prompts[0])

    def test_price_confirmation_rule(self):
        self.assertEqual(prix_confirme_mad(250.0, 49.0), 250.0)
        self.assertEqual(prix_confirme_mad(250.0, None), 250.0)
        for price, historical in ((49.9, 49.9), (None, 49.9), (0, None),
                                  (-5, None), (float("nan"), None)):
            with self.subTest(price=price, historical=historical):
                self.assertIsNone(prix_confirme_mad(price, historical))


class StoreValidationTests(unittest.TestCase):

    # Physical actions in the shop: never part of an Instagram plan.
    PHYSICAL = (
        "Placez le sac en vitrine avec une étiquette.",
        "Mettez le sac près de la caisse.",
        "Placez le sac en vitrine, n'oubliez pas l'étiquette.",
    )
    # Mentions of the shop: allowed only when the store is confirmed.
    MENTIONS = (
        "Invitez les clientes à passer en boutique pour l'essayer.",
        "Venez découvrir le sac dans notre boutique.",
    )
    SAFE_ACTIONS = (
        "Si vous avez un magasin physique, invitez les abonnées à passer en boutique.",
        "Ne proposez pas de passage en boutique.",
        "Ne mettez pas le sac en vitrine.",
        "Publiez une Story du sac sur Instagram.",
        "Répondez aux messages reçus en DM.",
    )

    def test_physical_store_actions_are_always_refused(self):
        for text in self.PHYSICAL:
            for store in STATES:
                with self.subTest(text=text, store=store):
                    found = problems(text, magasin_physique=store)
                    self.assertTrue(any("magasin" in p for p in found), found)

    def test_store_mentions_need_a_confirmed_store(self):
        for text in self.MENTIONS:
            for store in (False, None):
                with self.subTest(text=text, store=store):
                    found = problems(text, magasin_physique=store)
                    self.assertTrue(any("magasin" in p for p in found), found)
            with self.subTest(text=text, store=True):
                self.assertEqual(problems(text, magasin_physique=True), [])

    def test_conditional_physical_actions_are_still_refused(self):
        for text in ("Si vous avez un magasin physique, placez le sac en vitrine.",
                     "Vérifiez si la boutique dispose d'un magasin avant toute action en vitrine."):
            with self.subTest(text):
                self.assertTrue(problems(text, magasin_physique=True))

    def test_conditional_and_negative_wording_is_accepted(self):
        for text in self.SAFE_ACTIONS:
            with self.subTest(text):
                self.assertEqual(problems(text, magasin_physique=None), [])

    def test_customer_facing_drafts_cannot_use_conditions(self):
        text = "Si vous êtes à Rabat, passez en boutique !"
        self.assertTrue(problems(text, where="draft", magasin_physique=None))
        self.assertEqual(problems(text, where="draft", magasin_physique=True), [])

    def test_darija_store_wording(self):
        self.assertTrue(problems("حطي الصاك فالفيترينة ديال المحل.", magasin_physique=None))


class ContactValidationTests(unittest.TestCase):

    UNSAFE = (
        "Envoyez un e-mail à vos clientes avec la photo du sac.",
        "Préparez une newsletter sur le sac.",
        "Envoyez un message WhatsApp à vos clientes fidèles.",
        "Relancez vos anciennes clientes par SMS.",
        "Contactez vos clientes pour présenter le sac.",
    )
    SAFE = (
        "Répondez aux clientes qui vous ont écrit en DM.",
        "Relancez les personnes qui ont envoyé INFO cette semaine.",
        "N'envoyez aucun e-mail.",
    )

    def test_conditional_email_is_still_refused(self):
        text = ("Si vous avez une liste de clients ayant accepté de recevoir vos messages, "
                "envoyez-leur un e-mail.")
        for contacts in STATES:
            with self.subTest(contacts=contacts):
                self.assertTrue(problems(text, contacts_clients=contacts))

    def test_contact_list_actions_are_refused_in_every_state(self):
        # Instagram-only plan: even with consenting contacts, no e-mail or list sending.
        for text in self.UNSAFE:
            for contacts in STATES:
                with self.subTest(text=text, contacts=contacts):
                    found = problems(text, contacts_clients=contacts)
                    self.assertTrue(any("liste" in p for p in found), found)

    def test_voluntary_contacts_and_conditions_are_accepted(self):
        for text in self.SAFE:
            for contacts in STATES:
                with self.subTest(text=text, contacts=contacts):
                    self.assertEqual(problems(text, contacts_clients=contacts), [])


class SocialProofAndDiscountTests(unittest.TestCase):

    UNSAFE = (
        "Nos clientes adorent ce sac !",
        "Partagez le témoignage d'une cliente satisfaite.",
        "Note de 4,8/5 par nos clientes.",
        "Ce sac a déjà été acheté par 50 clientes.",
        "Publiez la photo d'une cliente portant le sac.",
        "Profitez de -20% ce week-end.",
        "Code promo SAC10 en story.",
        "Annoncez une remise sur le sac.",
    )

    def test_invented_proof_and_discounts_are_rejected_everywhere(self):
        for text in self.UNSAFE:
            for where in ("action", "draft"):
                for store, contacts in ((True, True), (None, None)):
                    with self.subTest(text=text, where=where, store=store):
                        self.assertTrue(problems(
                            text, where=where,
                            magasin_physique=store, contacts_clients=contacts))

    def test_genuine_content_can_be_suggested_conditionally_in_actions_only(self):
        text = ("Partager une photo d'une cliente satisfaite, si une photo authentique "
                "et autorisée est disponible.")
        self.assertEqual(problems(text), [])
        self.assertTrue(problems(text, where="draft"))

    def test_asking_for_opinions_and_clearing_stock_are_allowed(self):
        for text in ("Demandez l'avis des abonnés avec un sondage.",
                     "Présentez le sac dans le cadre du déstockage.",
                     "Sac 100% fait main ? Ne l'affirmez pas sans vérifier."):
            with self.subTest(text):
                self.assertEqual(problems(text), [])


class PriceValidationTests(unittest.TestCase):

    def test_any_amount_is_rejected_without_a_confirmed_price(self):
        for text in ("Prix : 49,9 DH.", "Seulement 250 MAD !", "R$ 49.90"):
            with self.subTest(text):
                self.assertTrue(problems(text, where="draft"))

    def test_only_the_confirmed_price_is_accepted(self):
        self.assertEqual(problems("Prix : 250 MAD.", where="draft", prix_mad=250.0), [])
        self.assertEqual(problems("Prix : 250,0 DH.", where="draft", prix_mad=250.0), [])
        self.assertTrue(problems("Prix : 199 MAD.", where="draft", prix_mad=250.0))


class GenerationGuardTests(Generation):

    def test_unsafe_campaign_is_rejected_with_a_friendly_message(self):
        data = plan(actions={2: "Placez le sac en vitrine."}, reel="Nos clientes adorent ce sac !")
        with self.assertRaises(CampagneIncoherente) as caught:
            self.generate(data=data, magasin_physique=None)

        message = message_erreur_gemini(caught.exception)
        self.assertIn("n'a pas été enregistrée", message)
        self.assertIn("jour 2 : action physique en magasin", message)
        self.assertIn("légende du Reel : avis", message)
        self.assertNotIn("vitrine", message)  # The generated text is not repeated

    def test_store_mention_is_accepted_when_the_store_is_confirmed(self):
        data = plan(actions={2: "Invitez les abonnées à passer en boutique cette semaine."})
        result = self.generate(data=data, magasin_physique=True, contacts_clients=True)
        self.assertEqual(result[1:], (35, 0))
        with self.assertRaises(CampagneIncoherente):
            self.generate(data=data, magasin_physique=None)

    def test_email_is_refused_even_with_consenting_contacts(self):
        data = plan(actions={4: "Envoyez un e-mail aux clientes qui ont accepté vos messages."})
        with self.assertRaises(CampagneIncoherente):
            self.generate(data=data, magasin_physique=True, contacts_clients=True)

    def test_guard_is_not_a_retry(self):
        data = plan(actions={2: "Placez le sac en vitrine."})
        with self.assertRaises(CampagneIncoherente):
            self.generate(data=data)
        self.assertEqual(len(self.prompts), 1)

    def test_existing_budget_time_and_structure_rules_still_apply(self):
        for data, values in (
            ({**plan(), "plan": [dict(d, cout_mad=10) for d in plan()["plan"]]}, {}),
            ({**plan(), "plan": [dict(d, minutes=30) for d in plan()["plan"]]}, {}),
            ({**plan(), "plan": plan()["plan"][:6]}, {}),
        ):
            with self.subTest(values), self.assertRaises(ValueError):
                self.generate(data=data)
        self.generate()
        self.assertIn("Budget maximum : 0 MAD.", self.prompts[0])
        self.assertIn("Temps total maximum : 120 minutes.", self.prompts[0])

    def test_stock_rules_are_unchanged(self):
        for stock, words in ((None, "INCONNU"), (0, "RUPTURE"), (5, "STOCK RENSEIGNÉ : 5")):
            with self.subTest(stock=stock):
                self.generate(stock=stock)
                self.assertIn(words, self.prompts[0])

    def test_api_errors_are_still_handled_as_before(self):
        message = message_erreur_gemini(ServerError(503, {"error": {}}))
        self.assertIn("temporairement surchargé", message)


class RealisticCampaignTests(unittest.TestCase):
    """A typical organic campaign must not be refused by mistake."""

    ACTIONS = {
        1: "Tourner un Reel de 20 secondes montrant le sac porté de trois façons.",
        2: "Publier une Story avec un sondage : « Plutôt sac rose ou sac noir ? »",
        3: "Répondre aux commentaires et aux DM reçus sur le Reel.",
        4: "Vérifier que le sac est disponible avant de répondre aux demandes.",
        5: "Épingler le Reel en haut du profil et mettre le lien de la boutique en ligne en bio.",
        6: "Boostez la visibilité de la Story avec une question aux abonnés.",
        7: "Comptez une seule fois chaque compte qui a envoyé INFO en DM.",
    }
    DRAFTS = (
        "Le sac rose de notre boutique Instagram. Envie d’en savoir plus ? "
        "Envoyez-nous INFO en DM.",
        "شنو كتفضلي؟ بغيتي تعرفي كثر؟ صيفطي لينا INFO فالخاص.",
    )

    def test_typical_campaign_is_accepted_in_every_state(self):
        for store, contacts, stock in itertools.product(STATES, STATES, (None, 0, 5)):
            data = plan(actions=self.ACTIONS, reel=self.DRAFTS[0], story=self.DRAFTS[1])
            with self.subTest(store=store, contacts=contacts, stock=stock):
                # The draft names the colour, so the product's name must contain it.
                self.assertEqual(verifier_campagne(
                    Campagne.model_validate(data), magasin_physique=store,
                    contacts_clients=contacts, stock_reel=stock,
                    informations_connues="Sac rose"), [])

    def test_the_same_colour_is_refused_when_the_name_does_not_give_it(self):
        data = plan(actions=self.ACTIONS, reel=self.DRAFTS[0], story=self.DRAFTS[1])
        self.assertTrue(verifier_campagne(
            Campagne.model_validate(data), stock_reel=5, informations_connues="Sac noir"))


class OnlineShopTests(unittest.TestCase):
    """A: an online shop is not a physical store."""

    ONLINE = (
        "Rendez-vous sur notre boutique en ligne Instagram.",
        "Ajoutez le sac dans notre boutique Instagram.",
        "Retrouvez le sac sur notre boutique en ligne.",
        "Mettez le lien de la boutique en bio.",
        "Le sac est dans notre boutique Instagram, lien en bio.",
    )
    PHYSICAL = (
        "Venez voir le sac dans notre boutique.",
        "Passez en boutique pour l'essayer.",
    )
    ALWAYS_REFUSED = (
        "Placez le sac en vitrine.",
        "Retrouvez le sac en boutique en ligne et en vitrine.",
    )

    def test_online_shop_is_accepted_in_every_store_state(self):
        for text in self.ONLINE:
            for store in STATES:
                for where in ("action", "draft"):
                    with self.subTest(text=text, store=store, where=where):
                        self.assertEqual(problems(text, where=where, magasin_physique=store), [])

    def test_physical_store_detection_is_not_weakened(self):
        for text in self.PHYSICAL:
            with self.subTest(text):
                self.assertTrue(problems(text, where="draft", magasin_physique=None))
                self.assertEqual(problems(text, where="draft", magasin_physique=True), [])
        for text in self.ALWAYS_REFUSED:
            for store in STATES:
                with self.subTest(text=text, store=store):
                    self.assertTrue(problems(text, where="draft", magasin_physique=store))


class PaidPromotionTests(unittest.TestCase):
    """B: no spending, even without an amount."""

    PAID = (
        "Sponsorisez la publication pour toucher plus de monde.",
        "Boostez le Reel.",
        "Utilisez le bouton Booster sur la Story.",
        "Lancez une publicité payante sur Instagram.",
        "Collaborez avec une influenceuse rémunérée.",
        "Proposez un partenariat rémunéré à une créatrice.",
        "Achetez des abonnés pour gagner en visibilité.",
        "Si vous avez un budget, sponsorisez la publication.",
    )
    ORGANIC = (
        "Boostez la visibilité du Reel avec un sondage.",
        "Ne sponsorisez pas la publication.",
        "Proposez à une créatrice locale de partager le sac, sans rémunération.",
    )

    def test_paid_promotion_is_rejected_everywhere(self):
        for text in self.PAID:
            for where in ("action", "draft"):
                with self.subTest(text=text, where=where):
                    found = problems(text, where=where, magasin_physique=True,
                                     contacts_clients=True)
                    self.assertTrue(any("0 MAD" in p for p in found), found)

    def test_organic_wording_is_accepted(self):
        for text in self.ORGANIC:
            with self.subTest(text):
                self.assertEqual(problems(text), [])


class SalesClaimTests(unittest.TestCase):
    """C: no sales or order figures that the shop has not confirmed."""

    CLAIMS = (
        "Déjà 7 sacs vendus cette semaine !",
        "Nos ventes ont doublé grâce à ce sac.",
        "12 commandes en 24 heures !",
        "Notre meilleure vente du mois.",
        "Le sac le plus vendu de la boutique.",
        "Un modèle très demandé.",
        "Déjà 30 clientes conquises.",
    )

    def test_sales_claims_are_rejected(self):
        for text in self.CLAIMS:
            with self.subTest(text):
                self.assertTrue(problems(text, where="draft", magasin_physique=True))

    def test_counting_messages_is_not_a_sales_claim(self):
        for text in ("Comptez les comptes qui ont envoyé INFO.",
                     "Notez le nombre de demandes reçues en DM.",
                     "Ne prétendez pas que le sac est très demandé."):
            with self.subTest(text):
                self.assertEqual(problems(text), [])


class StrongerDetectionTests(unittest.TestCase):
    """D: more in-store and contact-list wording."""

    STORE = (
        "Organisez une séance d'essayage pour les clientes qui passent.",
        "Accueillez les clientes et présentez-leur le sac sur place.",
        "Posez le sac sur un présentoir.",
    )
    CONTACTS = (
        "Envoyez la Story à vos contacts WhatsApp.",
        "Partagez la photo dans vos groupes WhatsApp.",
        "Diffusez l'offre à votre liste.",
        "Faites un envoi groupé du catalogue.",
        "Transférez le Reel à vos clientes.",
    )

    def test_more_store_wording(self):
        # Physical actions in the shop: refused even with a confirmed store.
        for text in self.STORE:
            for store in STATES:
                with self.subTest(text=text, store=store):
                    self.assertTrue(problems(text, magasin_physique=store))

    def test_more_contact_wording(self):
        for text in self.CONTACTS:
            for contacts in STATES:
                with self.subTest(text=text, contacts=contacts):
                    self.assertTrue(problems(text, contacts_clients=contacts))

    def test_replies_to_people_who_write_stay_allowed(self):
        for text in ("Répondez aux contacts qui vous écrivent en DM.",
                     "Publiez un statut WhatsApp avec le sac.",
                     "Répondez aux commentaires sous le Reel."):
            with self.subTest(text):
                self.assertEqual(problems(text, contacts_clients=False), [])


class StockClaimTests(unittest.TestCase):
    """E: availability follows the stock; scarcity is always refused."""

    AVAILABILITY = (
        "Disponible maintenant !",
        "Le sac est en stock.",
    )
    SCARCITY = (
        "Il ne reste que 3 pièces !",
        "Dernières pièces disponibles.",
        "Stock limité, ne tardez pas !",
        "Plus que 2 exemplaires.",
        "Édition limitée.",
    )

    def check(self, text, stock, where="draft"):
        if where == "draft":
            data = campaign(reel=text)
        else:
            data = campaign(actions={3: text})
        return verifier_campagne(data, stock_reel=stock)

    def test_availability_requires_positive_stock(self):
        for text in self.AVAILABILITY:
            with self.subTest(text):
                self.assertTrue(self.check(text, None))
                self.assertTrue(self.check(text, 0))
                self.assertEqual(self.check(text, 5), [])

    def test_delivery_promise_is_refused_even_with_positive_stock(self):
        # Previously accepted with a positive stock: delivery terms are never provided.
        for stock in (None, 0, 5, 50):
            with self.subTest(stock=stock):
                found = self.check("Livraison rapide partout au Maroc.", stock)
                self.assertTrue(any("livraison" in p for p in found), found)

    def test_scarcity_is_always_refused(self):
        for text in self.SCARCITY:
            for stock in (None, 0, 3, 50):
                with self.subTest(text=text, stock=stock):
                    self.assertTrue(any("rareté" in p for p in self.check(text, stock)))

    def test_verification_and_unavailability_wording_is_accepted(self):
        for text in ("Vérifiez que le sac est disponible avant de publier.",
                     "Confirmez que le sac est disponible le jour même.",
                     "Indiquez que le sac n'est plus disponible pour le moment."):
            for stock in (None, 0):
                with self.subTest(text=text, stock=stock):
                    self.assertEqual(self.check(text, stock, where="action"), [])

    def test_stock_is_passed_to_the_check_during_generation(self):
        data = plan(reel="Disponible maintenant ! Envie d'en savoir plus ?")
        with patch.object(test_gemini, "appeler_gemini",
                          lambda c, p: types.SimpleNamespace(text=json.dumps(data))):
            with self.assertRaises(CampagneIncoherente):
                generer_campagne(None, "2018-06-16", 1, 1.0, 0, 120, stock_reel=None)
            self.assertEqual(
                generer_campagne(None, "2018-06-16", 1, 1.0, 0, 120, stock_reel=4)[1], 35)


class DaySevenTests(Generation):
    """F: day 7 is the message review, never a publication."""

    def test_publication_on_day_7_is_refused(self):
        data = plan()
        data["plan"][0]["format"], data["plan"][6]["format"] = "autre", "reel"
        with self.assertRaisesRegex(ValueError, "jour 7"):
            self.generate(data=data)

    def test_prompt_reserves_day_7(self):
        self.generate()
        self.assertIn("Le jour 7 est réservé au bilan", self.prompts[0])


class ProductReferenceTests(Generation):
    """I: no technical Olist reference in what customers read."""

    REF = "9fe172fa8e662ca8572cf12abf8bce23"

    def test_technical_names_are_not_commercial_names(self):
        self.assertIsNone(nom_commercial(f"Produit {self.REF}", self.REF))
        self.assertIsNone(nom_commercial(f"Sac {self.REF}", self.REF))
        self.assertIsNone(nom_commercial("  ", self.REF))
        self.assertEqual(nom_commercial(" Sac rose ", self.REF), "Sac rose")

    def test_prompt_without_a_name_uses_a_generic_designation(self):
        self.generate(nom_produit=None)
        self.assertIn("Désigne-le simplement comme « ce produit »", self.prompts[0])

    def test_reference_in_generated_text_is_refused(self):
        found = problems(f"Découvrez le Produit {self.REF} !", where="draft")
        self.assertTrue(any("référence technique" in p for p in found))


def check(text, where="action", **conditions):
    """Problems for one text placed on day 3 or in the Reel caption."""
    return problems(text, where=where, **conditions)


class IncitationTests(unittest.TestCase):
    """1: incitation formulas are not negations."""

    REFUSED = (
        ("N'hésitez pas à passer en boutique !", {}),
        ("N’hésitez pas à profiter de -20% !", {"magasin_physique": True}),
        ("Ne ratez pas nos dernières pièces !", {"magasin_physique": True}),
        ("N'attendez plus, il ne reste que 2 sacs !", {"magasin_physique": True}),
        ("Pas d'hésitation, passez en boutique !", {}),
        ("Ne manquez pas notre remise.", {"magasin_physique": True}),
    )
    ACCEPTED = (
        "N'hésitez pas à nous envoyer INFO en DM.",
        "N'hésitez pas à répondre aux questions en commentaire.",
        "Ne proposez pas de passage en boutique.",
        "N'annoncez aucune remise.",
    )

    def test_incitations_are_refused(self):
        for text, conditions in self.REFUSED:
            for where in ("action", "draft"):
                with self.subTest(text=text, where=where):
                    self.assertTrue(check(text, where, **conditions))

    def test_real_negations_and_harmless_incitations_are_accepted(self):
        for text in self.ACCEPTED:
            with self.subTest(text):
                self.assertEqual(check(text), [])

    def test_incitation_to_a_confirmed_store_is_accepted(self):
        self.assertEqual(
            check("N'hésitez pas à passer en boutique !", "draft", magasin_physique=True), [])


class OlistDataTests(Generation):
    """2: no scores or Olist forecasts are sent, and none may appear."""

    def test_prompt_contains_no_olist_figures(self):
        def fake(client, prompt):
            self.prompt = prompt
            return types.SimpleNamespace(text=json.dumps(plan()))

        with patch.object(test_gemini, "appeler_gemini", fake):
            generer_campagne(None, "2018-06-16", 987, 4.321, 0, 120, stock_reel=5)
        for word in ("987", "4.32", "Olist", "Prévision", "2018-06-16", "LightGBM"):
            self.assertNotIn(word, self.prompt)

    def test_demand_scores_and_written_figures_are_refused(self):
        for text in ("Forte demande prévue cette semaine !", "Notre sac est noté 82/100.",
                     "Plus de cent sacs vendus !", "Victime de son succès !",
                     "Selon nos prévisions, le sac va plaire."):
            with self.subTest(text):
                self.assertTrue(check(text, "draft", magasin_physique=True))


class CallToActionTests(Generation):
    """3: the INFO call to action is guaranteed when stock allows a campaign."""

    NO_CTA = dict(reel="Le sac du jour.", story="Un sac pour l'été.")

    def test_added_when_missing(self):
        for stock in (None, 4):
            with self.subTest(stock=stock):
                campaign_result = self.generate(data=plan(**self.NO_CTA), stock=stock)[0]
                for text in (campaign_result.legende_reel, campaign_result.texte_story):
                    self.assertTrue(text.endswith(APPEL_INFO["fr"]))

    def test_darija_call_to_action(self):
        result = self.generate(data=plan(**self.NO_CTA),
                               langue="darija marocaine naturelle, en alphabet arabe")[0]
        self.assertTrue(result.legende_reel.endswith(APPEL_INFO["ary"]))

    def test_not_duplicated_when_present(self):
        text = "Le sac du jour. Envie d’en savoir plus ? Envoyez-nous INFO en DM."
        result = self.generate(data=plan(reel=text))[0]
        self.assertEqual(result.legende_reel, text)

    def test_not_added_when_out_of_stock(self):
        result = self.generate(data=plan(**self.NO_CTA), stock=0)[0]
        self.assertNotIn("INFO", result.legende_reel)


class ObjectivePromptTests(Generation):
    """4: objectives must all be served."""

    def test_prompt_asks_for_each_objective_and_variety(self):
        self.generate()
        prompt = self.prompts[0]
        self.assertIn("Chaque objectif doit être servi par au moins une action", prompt)
        self.assertIn("Adapte les actions au type d'activité, au secteur", prompt)
        self.assertIn("pas deux actions identiques", prompt)


class StrongerChecksTests(unittest.TestCase):
    """5: store, contacts, spending, urgency, reviews, implicit availability, features."""

    REFUSED = {
        "magasin": ("Passez nous voir à l'atelier.", "Invitez les abonnées dans notre showroom.",
                    "Retrouvez-nous dans notre local à Rabat."),
        "contacts": ("Envoyez un mail à vos acheteuses.", "Relancez les anciennes acheteuses.",
                     "Envoyez un message privé à chaque abonnée pour présenter le sac."),
        "dépense": ("Faites de la pub sur Instagram.",
                    "Utilisez le bouton Promouvoir sur la publication.",
                    "Payez une créatrice pour un Reel.",
                    "Offrez le sac à une influenceuse en échange d'une publication."),
        "urgence": ("Ça part vite !", "Premier arrivé, premier servi.",
                    "Offre valable 48h seulement."),
        "avis": ("Une cliente nous a dit qu'elle l'adore.", "Le coup de cœur de nos abonnées.",
                 "Nos abonnées l'adorent."),
        "caractéristique": ("Sac en cuir véritable.", "Sac fait main au Maroc.",
                            "Une qualité premium garantie."),
    }
    ACCEPTED = (
        "Écrivez une légende pour vos abonnées.",
        "Remerciez vos abonnées en Story.",
        "Répondez en DM aux abonnées qui vous écrivent.",
        "Photographiez le sac en lumière naturelle.",
        "Mettez le lien en bio.",
        "Demandez en Story ce que vos abonnées aimeraient voir.",
    )

    def test_refused_in_every_customer_text(self):
        for kind, texts in self.REFUSED.items():
            for text in texts:
                with self.subTest(kind=kind, text=text):
                    self.assertTrue(check(text, "draft"))
                    self.assertTrue(check(text, "action"))

    def test_legitimate_wording_is_accepted(self):
        for text in self.ACCEPTED:
            for where in ("action", "draft"):
                with self.subTest(text=text, where=where):
                    self.assertEqual(check(text, where), [])

    def test_implicit_availability_follows_the_stock(self):
        for text in ("Commandez maintenant !", "Réservez le vôtre en DM.", "Profitez-en !"):
            with self.subTest(text):
                self.assertTrue(verifier_campagne(campaign(reel=text), stock_reel=None))
                self.assertTrue(verifier_campagne(campaign(reel=text), stock_reel=0))
                self.assertEqual(verifier_campagne(campaign(reel=text), stock_reel=3), [])

    def test_features_given_by_the_merchant_are_accepted(self):
        text = campaign(reel="Notre sac en cuir, fait main.")
        self.assertTrue(verifier_campagne(text))
        self.assertEqual(verifier_campagne(
            text, informations_connues="Sac en cuir fait main"), [])

    def test_only_the_product_name_is_a_source_for_features(self):
        data = plan(reel="Sac artisanal en cuir.")
        for profile in ({"description": "Maroquinerie artisanale en cuir"},
                        {"secteur": "Sacs artisanaux en cuir"},
                        {"clientele_visee": {"texte": "Femmes qui aiment le cuir artisanal",
                                             "fiabilite": "hypothèse du commerçant"}}):
            with self.subTest(profile), self.assertRaises(CampagneIncoherente):
                Generation.generate(self, data=data, profil_boutique=profile)
        result = Generation.generate(self, data=data, nom_produit="Sac artisanal en cuir")
        self.assertIn("cuir", result[0].legende_reel)

    def test_questions_are_verifications_only_in_actions(self):
        self.assertEqual(check("Le sac est-il en cuir ?", "action"), [])
        self.assertTrue(check("Le sac est-il en cuir ?", "draft"))


class DisplayedTextTests(unittest.TestCase):
    """6: only texts shown to the merchant are checked."""

    def test_day_7_and_dm_review_text_are_not_checked(self):
        data = plan(actions={7: "Placez le sac en vitrine."}, suivi="Envoyez une newsletter.")
        self.assertEqual(verifier_campagne(Campagne.model_validate(data)), [])

    def test_displayed_actions_and_drafts_are_still_checked(self):
        for values in ({"actions": {6: "Placez le sac en vitrine."}},
                       {"story": "Passez en boutique !"}):
            with self.subTest(values):
                self.assertTrue(verifier_campagne(Campagne.model_validate(plan(**values))))


class VarietyAndChannelTests(Generation):
    """7: variety, Instagram only."""

    def test_identical_and_near_identical_actions_are_refused(self):
        for second in ("Publier une photo du sac sur fond clair.",
                       "Publier une photo du sac sur fond clair !",
                       "publier une photo du sac sur fond clair"):
            with self.subTest(second):
                found = verifier_campagne(campaign(actions={5: second}))
                self.assertIn("jours 3 et 5 : actions répétées", found)

    def test_day_7_is_ignored_for_variety(self):
        data = plan(actions={7: DEFAULT_ACTIONS[3]})
        self.assertEqual(verifier_campagne(Campagne.model_validate(data)), [])

    def test_other_platforms_are_refused(self):
        for text in ("Publiez le sac sur la page Facebook.", "Tournez un TikTok avec le sac.",
                     "Mettez la vidéo sur YouTube."):
            with self.subTest(text):
                self.assertTrue(any("hors Instagram" in p for p in check(text)))

    def test_whatsapp_replies_and_negations_stay_allowed(self):
        for text in ("Répondez aux messages WhatsApp reçus.",
                     "Ne publiez pas sur TikTok."):
            with self.subTest(text):
                self.assertEqual(check(text), [])

    def test_prompt_says_instagram_only(self):
        self.generate()
        self.assertIn("Ce plan concerne uniquement Instagram", self.prompts[0])


class FrenchFalseRefusalTests(unittest.TestCase):
    """1: legitimate French wording is accepted, risky wording still refused."""

    LEGITIMATE = (
        "Venez soutenir le commerce local !",
        "Profitez-en pour découvrir nos Reels.",
        "Profitez-en pour poser vos questions en commentaire.",
        "Une belle occasion à saisir pour renouveler vos looks.",
        "Selon les prévisions météo, il fera beau : idéal pour un shooting.",
        "Contenu premium pour nos abonnées.",
        "Un sac 100 % pratique pour tous les jours.",
        "Un format haut de gamme pour vos Stories.",
    )
    STILL_REFUSED = (
        ("Profitez-en !", "commander"),
        ("Profitez-en vite avant la rupture.", "rareté"),
        ("Une affaire à saisir !", "commander"),
        ("Selon nos prévisions, le sac va plaire.", "ventes"),
        ("Prévisions de vente en hausse cette semaine.", "ventes"),
        ("Passez à notre local pour essayer le sac.", "magasin"),
        ("Un sac premium.", "caractéristique"),
        ("Sac 100 % cuir.", "caractéristique"),
        ("Qualité haut de gamme garantie.", "caractéristique"),
    )

    def test_legitimate_wording_is_accepted(self):
        for text in self.LEGITIMATE:
            for where in ("action", "draft"):
                with self.subTest(text=text, where=where):
                    self.assertEqual(problems(text, where=where), [])

    def test_risky_wording_is_still_refused(self):
        for text, kind in self.STILL_REFUSED:
            with self.subTest(text):
                found = problems(text, where="draft")
                self.assertTrue(any(kind in p for p in found), found)


class FeatureSourceTests(unittest.TestCase):
    """2: product features come only from the product's commercial name."""

    def test_percent_spelling_is_normalised(self):
        for name in ("Sac 100% coton", "Sac 100 % coton", "SAC 100 %  COTON"):
            for text in ("Sac 100 % coton.", "Sac 100% coton."):
                with self.subTest(name=name, text=text):
                    self.assertEqual(verifier_campagne(
                        campaign(reel=text), informations_connues=name), [])

    def test_a_feature_absent_from_the_name_is_refused(self):
        self.assertTrue(verifier_campagne(
            campaign(reel="Sac 100 % coton."), informations_connues="Sac 100% lin"))


class DarijaNegationTests(unittest.TestCase):
    """3: Darija negations are whole words, never parts of a word."""

    REFUSED = (
        "تمام، زوري المحل ديالنا",          # « تمام » contains « ما »
        "الماركة الجديدة كاينة فالمحل",     # « الماركة » contains « ما »
        "زوري المحل ديالنا",
    )
    ACCEPTED = (
        "ما تجيش للمحل، صيفطي لينا INFO فالخاص",
        "بلا ما تخرجي، شوفي الصاك فالريلز",
        "شوفي الصاك فالريلز",
    )

    def test_store_mentions_are_detected_despite_ma_inside_words(self):
        for text in self.REFUSED:
            with self.subTest(text):
                self.assertTrue(problems(text, where="draft", magasin_physique=None))

    def test_real_negations_and_ordinary_drafts_are_accepted(self):
        self.assertEqual(problems("ما زوريش المحل", where="draft", magasin_physique=None), [])
        for text in self.ACCEPTED:
            with self.subTest(text):
                self.assertEqual(problems(text, where="draft", magasin_physique=None), [])

    def test_darija_availability_needs_stock(self):
        text = "الماركة متوفرة دابا"
        self.assertTrue(verifier_campagne(campaign(reel=text), stock_reel=None))
        self.assertEqual(verifier_campagne(campaign(reel=text), stock_reel=4), [])


class InstagramOnlyPromptTests(Generation):
    """4: prompt rules agree with the Instagram-only plan."""

    def test_confirmed_store_and_contacts_do_not_allow_off_instagram_actions(self):
        self.generate(magasin_physique=True, contacts_clients=True)
        prompt = self.prompts[0]
        self.assertIn("ne propose aucune action physique en magasin", prompt)
        self.assertIn("ne propose ni e-mail, ni SMS, ni newsletter", prompt)
        self.assertNotIn("peut être proposé", prompt)
        self.assertIn("Ce plan concerne uniquement Instagram", prompt)

    def test_store_filming_is_allowed_with_a_confirmed_store(self):
        text = "Tourner le Reel dans notre boutique avec le sac."
        self.assertEqual(problems(text, magasin_physique=True), [])
        self.assertTrue(problems(text, magasin_physique=None))


if __name__ == "__main__":
    unittest.main()


class SalesConditionTests(unittest.TestCase):
    """P1-1: delivery, payment and returns are never confirmed by the profile."""

    REFUSED = {
        "livraison": (
            "Livraison partout au Maroc.",
            "Livraison gratuite dès aujourd'hui.",
            "Nous livrons dans toutes les villes.",
            "Frais de port offerts.",
            "Livré chez vous en 48 h.",
            "التوصيل لجميع المدن",
            "التوصيل فابور",
            "بلا مصاريف التوصيل",
        ),
        "paiement": (
            "Paiement à la livraison.",
            "Payez en 3 fois sans frais.",
            "Facilités de paiement disponibles.",
            "الدفع عند الاستلام",
            "الخلاص ملي يوصلك الصاك",
        ),
        "retour": (
            "Échange possible sous 7 jours.",
            "Retour gratuit.",
            "Satisfaite ou remboursée !",
            "Vous pouvez l'échanger facilement.",
            "التبديل ممكن خلال 7 أيام",
        ),
    }
    LEGITIMATE = (
        "Faites le bilan des demandes de livraison reçues en DM.",
        "Répondre en DM aux questions sur la livraison et le paiement.",
        "Notez les retours de vos abonnées sur le Reel.",
        "Merci pour vos retours positifs !",
        "On échange en DM avec plaisir.",
        "Ne promettez pas de livraison gratuite.",
        "عدي الطلبات ديال التوصيل",
        "جاوبي فالخاص على الأسئلة ديال التوصيل",
        "ما تقوليش التوصيل فابور",
    )

    def test_sales_conditions_are_refused_in_every_state(self):
        for kind, texts in self.REFUSED.items():
            for text in texts:
                for stock in (None, 0, 12):
                    with self.subTest(text=text, stock=stock):
                        found = problems(text, where="draft", stock_reel=stock,
                                         informations_connues=text)
                        self.assertTrue(any(kind in p for p in found), found)

    def test_legitimate_mentions_are_accepted(self):
        for text in self.LEGITIMATE:
            for where in ("action", "draft"):
                with self.subTest(text=text, where=where):
                    self.assertEqual(problems(text, where=where, stock_reel=12), [])

    def test_a_conditional_internal_action_is_accepted(self):
        self.assertEqual(problems(
            "Si la livraison gratuite est confirmée, précisez-la en DM.", stock_reel=12), [])
        self.assertTrue(problems(
            "Si la livraison gratuite est confirmée : livraison gratuite !", where="draft"))


class ProductDescriptionTests(unittest.TestCase):
    """P1-1: size, colour, novelty and durability only when the name gives them."""

    REFUSED = {
        "dimension": (
            "Dimensions : 30 x 20 cm.",
            "Montrez sa taille réelle à côté d'un téléphone.",
            "Un sac spacieux qui peut contenir un ordinateur.",
            "القياس 30 سم",
        ),
        "couleur": (
            "Disponible en rose et en noir.",
            "Disponible en rose et noir.",
            "Coloris : rose, noir ou beige.",
            "Le sac noir qui va avec tout.",
            "الصاك متوفر باللون الكحل",
        ),
        "nouveauté": (
            "Nouvelle collection 2027 !",
            "Nouveau sac !",
            "Il vient d'arriver.",
            "كوليكسيون جديدة وصلات",
        ),
        "durabilité": (
            "Le sac idéal pour la rentrée, très résistant.",
            "Un sac fait pour durer.",
            "Des coutures solides.",
            "الصاك قوي وكيدوم",
        ),
    }
    LEGITIMATE = (
        "Publier une photo en noir et blanc du sac.",
        "Photographier le sac sur fond blanc.",
        "Demander en Story quelle couleur les abonnées préfèrent.",
        "Tourner un nouveau Reel de 20 secondes.",
        "Publier une nouvelle Story.",
        "Tourner un Reel de 15 secondes.",
        "Filmer le sac porté à l'épaule.",
    )

    def test_unconfirmed_descriptions_are_refused_whatever_the_stock(self):
        for kind, texts in self.REFUSED.items():
            for text in texts:
                for stock in (None, 12):
                    with self.subTest(text=text, stock=stock):
                        found = problems(text, where="draft", stock_reel=stock)
                        self.assertTrue(any(kind in p for p in found), found)

    def test_legitimate_wording_is_accepted(self):
        for text in self.LEGITIMATE:
            for where in ("action", "draft"):
                with self.subTest(text=text, where=where):
                    self.assertEqual(problems(text, where=where, stock_reel=12), [])

    def test_colours_from_the_name_are_accepted_in_any_language(self):
        for name, text in (
            ("sac a main black", "Le sac noir qui va avec tout."),
            ("Sac à main pink pearle", "Le sac rose pour vos soirées."),
            ("Sac à main pink pearle", "الصاك متوفر باللون الوردي"),
            ("Sac noir et beige", "Disponible en noir et beige."),
        ):
            with self.subTest(name=name, text=text):
                self.assertEqual(verifier_campagne(
                    campaign(reel=text), stock_reel=5, informations_connues=name), [])

    def test_a_colour_missing_from_the_name_is_refused(self):
        found = verifier_campagne(campaign(reel="Disponible en rose et en noir."),
                                  stock_reel=5, informations_connues="Sac à main pink pearle")
        self.assertTrue(any("couleur" in p for p in found), found)

    def test_size_novelty_and_durability_from_the_name_are_accepted(self):
        for name, text in (
            ("Sac 30 x 20 cm", "Format 30 x 20 cm."),
            ("Sac nouvelle collection", "Découvrez la nouvelle collection."),
            ("Sac résistant", "Un sac résistant pour tous les jours."),
        ):
            with self.subTest(name=name):
                self.assertEqual(verifier_campagne(
                    campaign(reel=text), stock_reel=5, informations_connues=name), [])


class SalesConditionPromptTests(Generation):
    """P1-1: the prompt states the same rules as the check."""

    def test_prompt_forbids_sales_conditions_and_unconfirmed_descriptions(self):
        for stock in (None, 0, 5):
            with self.subTest(stock=stock):
                self.prompts = []
                self.generate(stock=stock)
                prompt = self.prompts[0]
                self.assertIn("n'annonce aucune livraison", prompt)
                self.assertIn("aucun mode de paiement", prompt)
                self.assertIn("aucun échange, retour ou remboursement", prompt)
                self.assertIn("uniquement si elle figure dans le nom du produit", prompt)
                self.assertNotIn("ou une livraison que si le stock est positif", prompt)
