# Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
# Repris de feature/chatbot (b8861c0), chatbot/backend/tests/test_copilot.py
# Adapté à ShopPilot : le profil vient de Ma boutique (PUT /api/business/profile), l'accès
# passe par la session (SHOPPILOT_AUTH), les routes n'ont plus de profile_id et les
# erreurs suivent l'enveloppe ShopPilot. Les scénarios d'origine sont conservés.
import gc
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx2
from fastapi.testclient import TestClient

from api.main import create_app
from api.settings import Settings
from copilot.database.sqlite import connection
from copilot.schemas.shop_context import catalogue_figures_supported, catalogue_insights, catalogue_line
from copilot.services.commercial import marketing_ideas
from copilot.services.copilot import MAX_TURNS
from copilot.services.ollama import OllamaChat
from tests.test_business_api import PROFILE_BODY, product
from tests.test_strategy_service import A, B, simulate

ROOT = "/api/copilot/conversations"
SECRET = "Correct-Horse-42"
PROFILE = {**PROFILE_BODY, "business_name": "Café du Port", "city": "Casablanca",
           "description": "Fresh coffee daily.", "target_customers": "Local commuters",
           "budget_mad": 1250.99}


def answer(text):
    return httpx2.Response(200, json={
        "done": True, "message": {"role": "assistant", "content": json.dumps({"answer": text}), "thinking": "private"}
    })


class CopilotTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.settings = Settings(db_path=self.folder / "shop.db", auth_enabled=True)
        self.client = self.account("amal@example.ma")
        self.chat = self.client.post(ROOT, json={}).json()
        self.messages = f"{ROOT}/{self.chat['id']}/messages"
        self.post = self.enterContext(patch("copilot.services.ollama.httpx2.post"))
        self.post.return_value = answer("Réponse")
        self.enterContext(patch.dict(os.environ, {
            "OLLAMA_BASE_URL": "http://127.0.0.1:11434/",
            "OLLAMA_MODEL": "qwen3:4b",
            "OLLAMA_TIMEOUT_SECONDS": "120",
        }))

        def cleanup():
            gc.collect()
            shutil.rmtree(self.folder, ignore_errors=True)

        self.addCleanup(cleanup)

    def account(self, email, profile=PROFILE):
        client = self.enterContext(TestClient(create_app(self.settings), raise_server_exceptions=False))
        response = client.post("/api/auth/register", json={"name": "Test", "email": email, "password": SECRET})
        self.assertEqual(response.status_code, 201, response.text)
        if profile is not None:
            self.assertEqual(client.put("/api/business/profile", json=profile).status_code, 200)
        return client

    def send(self, content, client=None, messages=None):
        response = (client or self.client).post(messages or self.messages, json={"content": content})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def prompt(self):
        return self.post.call_args.kwargs["json"]["messages"]

    def test_ma_boutique_context_and_current_values(self):
        self.send("  Conseils ?  ")
        args = self.post.call_args
        self.assertEqual(args.args[0], "http://127.0.0.1:11434/api/chat")
        self.assertEqual(args.kwargs["json"]["model"], "qwen3:4b")
        self.assertFalse(args.kwargs["json"]["stream"])
        self.assertFalse(args.kwargs["json"]["think"])
        self.assertEqual(args.kwargs["json"]["format"]["required"], ["answer"])
        system, question = self.prompt()
        self.assertEqual(system["role"], "system")
        for value in ("Café du Port", "Casablanca", "Fresh coffee daily.", "Local commuters"):
            self.assertIn(value, system["content"])
        self.assertIn("Never invent", system["content"])
        self.assertIn("never promise", system["content"].lower())
        self.assertEqual(question, {"role": "user", "content": "Conseils ?"})
        self.client.put("/api/business/profile", json={**PROFILE, "city": "Rabat"})
        self.send("Et maintenant ?")
        system, first, reply, last = self.prompt()
        self.assertIn("Rabat", system["content"])
        self.assertNotIn("Casablanca", system["content"])
        self.assertEqual(first, question)
        self.assertEqual(reply, {"role": "assistant", "content": "Réponse"})
        self.assertEqual(last["content"], "Et maintenant ?")

    def test_budget_is_never_sent_to_ollama(self):
        self.send("Comment dépenser mon budget ?")
        system = self.prompt()[0]["content"]
        self.assertNotIn("1250", system)
        self.assertNotIn("budget_mad", system)
        self.assertNotIn("marketing_budget", system)

    def test_history_and_title_survive_restart(self):
        self.assertEqual(self.client.get(self.messages).json(), [])
        self.post.return_value = answer("  Réponse enregistrée ")
        result = self.send("Question")
        self.assertEqual(result["assistant"]["content"], "Réponse enregistrée")
        self.assertEqual(result["conversation"]["title"], "Question")
        second = self.client.post(ROOT, json={"title": "Another topic"})
        self.assertEqual(second.status_code, 201)
        with TestClient(create_app(self.settings)) as restarted:
            restarted.cookies.update(self.client.cookies)
            self.assertEqual(restarted.get(ROOT).json(), [second.json(), result["conversation"]])
            self.assertEqual(restarted.get(self.messages).json(), [result["user"], result["assistant"]])

    def test_accounts_and_conversations_are_isolated(self):
        self.send("Confidential first business question")
        other = self.account("karim@example.ma", {**PROFILE, "business_name": "Another business"})
        self.assertEqual(other.get(ROOT).json(), [])
        self.assertEqual(other.get(self.messages).status_code, 404)
        self.assertEqual(other.post(self.messages, json={"content": "Question"}).status_code, 404)
        self.assertEqual(self.post.call_count, 1)
        cid = other.post(ROOT, json={}).json()["id"]
        self.send("New question", other, f"{ROOT}/{cid}/messages")
        self.assertEqual(len(self.prompt()), 2)
        self.assertNotIn("Confidential", str(self.prompt()))
        self.assertNotIn("Café du Port", str(self.prompt()))
        self.assertIn("Another business", str(self.prompt()))
        self.assertEqual(len(self.client.get(ROOT).json()), 1)

    def test_session_and_profile_are_required(self):
        anonymous = self.enterContext(TestClient(create_app(self.settings)))
        for method, path in (("GET", ROOT), ("POST", ROOT), ("GET", self.messages), ("POST", self.messages)):
            with self.subTest(route=f"{method} {path}"):
                response = anonymous.request(method, path, json={"content": "x"})
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json()["error"]["code"], "unauthorized")
        fresh = self.account("nouveau@example.ma", profile=None)
        response = fresh.get(ROOT)
        self.assertEqual((response.status_code, response.json()["error"]["code"]), (409, "profile_missing"))
        self.post.assert_not_called()

    def test_validation_and_unknown_ids(self):
        for body in ({}, {"content": "  "}, {"content": "x" * 2001}, {"content": 1},
                     {"content": "x", "role": "system"}, {"content": "x", "profile_id": str(uuid4())}):
            with self.subTest(body=body):
                self.assertEqual(self.client.post(self.messages, json=body).status_code, 422)
        for body in ({"title": " "}, {"title": "x" * 101}, {"profile_id": str(uuid4())}):
            self.assertEqual(self.client.post(ROOT, json=body).status_code, 422)
        self.assertEqual(self.client.get(ROOT + "/bad/messages").status_code, 422)
        missing = self.client.get(f"{ROOT}/{uuid4()}/messages")
        self.assertEqual((missing.status_code, missing.json()["error"]["code"]), (404, "conversation_not_found"))
        self.post.assert_not_called()

    def test_context_bounded_but_history_complete(self):
        for i in range(MAX_TURNS + 2):
            self.send(f"Question {i}")
        messages = self.prompt()
        self.assertEqual(len(messages), MAX_TURNS * 2 + 2)
        self.assertEqual(messages[1]["content"], "Question 1")
        self.post.return_value = answer("a" * 2200)
        self.send("b" * 2000)
        self.send("c" * 2000)
        self.send("Next")
        self.assertEqual([m["role"] for m in self.prompt()], ["system", "user", "assistant", "user"])
        self.assertEqual(self.prompt()[1]["content"], "c" * 2000)
        self.assertEqual(len(self.client.get(self.messages).json()), (MAX_TURNS + 5) * 2)

    def test_ollama_failure_does_not_write_partial_turn(self):
        cases = [
            (httpx2.ConnectError("down"), 503, "reach"),
            (httpx2.ReadTimeout("slow"), 504, "timed out"),
            (httpx2.Response(404), 503, "qwen3:4b"),
            (httpx2.Response(500, text="internal details"), 502, "logs"),
            (httpx2.Response(200, text="invalid"), 502, "JSON"),
            (httpx2.Response(200, json={}), 502, "incomplete"),
            (httpx2.Response(200, json={**answer("Cut off").json(), "done_reason": "length"}), 502, "incomplete"),
            (httpx2.Response(200, json={"done": True, "message": {"role": "assistant", "content": "unstructured"}}), 502, "no usable"),
            (answer("   "), 502, "no usable"),
            (answer("<think>reasoning only"), 502, "no usable"),
        ]
        for outcome, code, detail in cases:
            with self.subTest(outcome=outcome):
                self.post.side_effect = [outcome]
                result = self.client.post(self.messages, json={"content": "Question"})
                self.assertEqual(result.status_code, code)
                self.assertEqual(result.json()["error"]["code"], "ollama_error")
                self.assertIn(detail, result.json()["error"]["message"])
        self.assertEqual(self.client.get(self.messages).json(), [])
        self.assertEqual(self.client.get(ROOT).json(), [self.chat])

    def test_configuration(self):
        with patch.dict(os.environ, {"OLLAMA_MODEL": "custom", "OLLAMA_BASE_URL": "http://localhost:2233",
                                     "OLLAMA_TIMEOUT_SECONDS": "17"}):
            self.send("Question")
            self.assertEqual(self.post.call_args.args[0], "http://localhost:2233/api/chat")
            self.assertEqual(self.post.call_args.kwargs["json"]["model"], "custom")
            self.assertEqual(self.post.call_args.kwargs["timeout"].read, 17)
        with patch.dict(os.environ, {"OLLAMA_TIMEOUT_SECONDS": "-1"}):
            result = self.client.post(self.messages, json={"content": "Question"})
            self.assertEqual(result.status_code, 503)
            self.assertEqual(self.client.get(self.messages).status_code, 200)

    def test_concurrent_turn_is_not_interleaved(self):
        def other_tab(_messages):
            # A second request commits before the first answer returns.
            with patch.object(OllamaChat, "chat", return_value="Deuxième réponse"):
                self.send("Second question")
            return "Stale response"

        with patch.object(OllamaChat, "chat", side_effect=other_tab):
            response = self.client.post(self.messages, json={"content": "First question"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "conversation_changed")
        self.assertEqual([m["content"] for m in self.client.get(self.messages).json()],
                         ["Second question", "Deuxième réponse"])

    def test_storage_failure_rolls_back_pair_and_title(self):
        user_db = next((self.folder / "users").glob("*.db"))
        with connection(user_db) as db:
            db.execute("""CREATE TRIGGER fail_answer BEFORE INSERT ON copilot_messages
                          WHEN NEW.role = 'assistant' BEGIN SELECT RAISE(ABORT, 'test'); END""")
        response = self.client.post(self.messages, json={"content": "Question"})
        # ShopPilot answers unexpected storage errors with its generic 500 (the chatbot used 503).
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()["error"]["code"], "internal_error")
        self.assertEqual(self.client.get(self.messages).json(), [])
        self.assertEqual(self.client.get(ROOT).json(), [self.chat])

    def test_ma_boutique_tables_are_untouched(self):
        user_db = next((self.folder / "users").glob("*.db"))
        with connection(user_db) as db:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertIn("business_profile", tables)
        self.assertNotIn("business_profiles", tables)  # No second profile system
        self.assertTrue({"copilot_conversations", "copilot_messages", "knowledge_documents"} <= tables)
        self.assertEqual(self.client.get("/api/business/profile").json()["profile"]["business_name"], "Café du Port")


class CatalogueTests(unittest.TestCase):
    """Le catalogue enregistré dans Ma boutique (product_inventory) alimente le Copilot.
    Fausse simulation Olist (tests.test_strategy_service.simulate) : prix Olist 100 et 200."""

    STRATEGY = "Propose une stratégie marketing basée sur mes produits"

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.settings = Settings(db_path=self.folder / "shop.db", auth_enabled=True, simulate=simulate)
        self.post = self.enterContext(patch("copilot.services.ollama.httpx2.post"))
        self.post.return_value = answer("Mettez le Sac noir en avant sur Instagram.")

        def cleanup():
            gc.collect()
            shutil.rmtree(self.folder, ignore_errors=True)

        self.addCleanup(cleanup)

    def account(self, email, rows=()):
        client = self.enterContext(TestClient(create_app(self.settings), raise_server_exceptions=False))
        self.assertEqual(client.post("/api/auth/register", json={
            "name": "Test", "email": email, "password": SECRET}).status_code, 201)
        self.assertEqual(client.put("/api/business/profile", json=PROFILE).status_code, 200)
        if rows:
            saved = client.put("/api/business/catalogue", json={"rows": list(rows)})
            self.assertEqual(saved.status_code, 200, saved.text)
        chat = client.post(ROOT, json={}).json()["id"]
        return client, f"{ROOT}/{chat}/messages"

    def ask(self, client, url, content):
        self.post.reset_mock()
        response = client.post(url, json={"content": content, "response_language": "French"})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["assistant"]["content"]

    def system(self):
        return self.post.call_args.kwargs["json"]["messages"][0]["content"]

    def shop(self, email="amal@example.ma"):
        return self.account(email, [product(A, "Sac rose", 0, 150.0),
                                    product(B, "Sac noir", 9, 250.0, views=120, likes=9, comments=2, shares=1)])

    def test_prompt_contains_saved_products_only(self):
        client, url = self.shop()
        self.ask(client, url, self.STRATEGY)
        self.assertTrue(self.post.called)
        system = self.system()
        facts = json.loads(system.split("(JSON):\n", 1)[1].split("\n", 1)[0])
        self.assertEqual(facts["catalogue"], [
            "Sac noir : prix 250 MAD, stock 9, Instagram : 120 vues, 9 j'aime, 2 commentaires, 1 partages",
            "Sac rose : prix 150 MAD, stock 0",
        ])
        self.assertIn("saved by the merchant", system)
        # Neither the Olist simulation (price 100/200, category, product id) nor the budget.
        for forbidden in (A, B, "fashion_bags", "200", "100", "1250", "budget_mad", "predicted"):
            self.assertNotIn(forbidden, system)

    def test_product_question_reaches_the_model_with_a_catalogue(self):
        client, url = self.shop()
        reply = self.ask(client, url, self.STRATEGY)
        self.assertEqual(reply, "Mettez le Sac noir en avant sur Instagram.")
        self.assertTrue(self.post.called)
        self.ask(client, url, "Quels produits de ma boutique dois-je mettre en avant ?")
        self.assertTrue(self.post.called)

    def test_without_catalogue_the_original_answer_is_kept(self):
        client, url = self.account("vide@example.ma")
        # Question factuelle sur les produits : réponse prudente d'origine, sans modèle.
        reply = self.ask(client, url, "Quels produits sont disponibles dans ma boutique ?")
        self.assertEqual(reply, "Je ne peux pas confirmer cette offre. Pouvez-vous ajouter un catalogue ou une liste de services ?")
        self.post.assert_not_called()
        # Une demande de stratégie est un conseil : elle va au modèle, même sans catalogue.
        self.ask(client, url, self.STRATEGY)
        self.assertTrue(self.post.called)
        system_free = self.ask(client, url, "Comment promouvoir ma boutique sur Instagram ?")
        self.assertTrue(system_free)
        self.assertNotIn("saved by the merchant", self.system())

    def test_prices_are_quoted_from_the_catalogue_or_stay_unknown(self):
        client, url = self.shop()
        self.assertEqual(self.ask(client, url, "Quel est le prix du Sac noir ?"),
                         "Sac noir : prix 250 MAD, stock 9, Instagram : 120 vues, 9 j'aime, 2 commentaires, 1 partages")
        self.post.assert_not_called()
        self.assertEqual(self.ask(client, url, "Quel est le prix du Sac vert ?"),
                         "Je ne connais pas ce prix. Ajoutez un tarif ou un catalogue qui précise le produit et son prix.")
        self.post.assert_not_called()

    def test_unlisted_features_are_still_refused(self):
        client, url = self.shop()
        self.post.return_value = answer("Le Sac noir est en cuir véritable.")
        reply = self.ask(client, url, "Comment promouvoir le Sac noir ?")
        self.assertEqual(reply, "Je ne peux pas confirmer ces caractéristiques. Ajoutez une fiche produit pour les vérifier.")

    def test_each_account_sends_only_its_own_catalogue(self):
        first, first_url = self.shop()
        other, other_url = self.account("karim@example.ma", [product(A, "Babouches jaunes", 3, 90.0)])
        self.ask(other, other_url, self.STRATEGY)
        system = self.system()
        self.assertIn("Babouches jaunes : prix 90 MAD, stock 3", system)
        self.assertNotIn("Sac noir", system)
        self.assertNotIn("Sac rose", system)
        self.ask(first, first_url, self.STRATEGY)
        self.assertNotIn("Babouches", self.system())

    def test_reading_the_catalogue_writes_nothing(self):
        client, url = self.shop()
        user_db = next((self.folder / "users").glob("*.db"))
        with connection(user_db) as db:
            before = [tuple(r) for r in db.execute("SELECT * FROM product_inventory ORDER BY product_id")]
        self.ask(client, url, self.STRATEGY)
        with connection(user_db) as db:
            after = [tuple(r) for r in db.execute("SELECT * FROM product_inventory ORDER BY product_id")]
        self.assertEqual(before, after)


    # ---------- demandes de liste complète ----------

    FULL = ("Donne-moi les noms exacts de tous les produits de mon catalogue, avec leurs prix "
            "et leurs stocks. N'invente aucune information.")
    LISTING = ("Voici les 2 produits enregistrés dans votre catalogue Ma boutique :\n"
               "- Sac noir : prix 250 MAD, stock 9, Instagram : 120 vues, 9 j'aime, 2 commentaires, 1 partages\n"
               "- Sac rose : prix 150 MAD, stock 0")

    def test_full_catalogue_requests_list_the_saved_lines_without_the_model(self):
        client, url = self.shop()
        for question in (self.FULL, "Liste les produits de mon catalogue", "Quels sont tous mes produits ?",
                         "Quels sont les prix de tous mes produits ?"):
            with self.subTest(question=question):
                self.assertEqual(self.ask(client, url, question), self.LISTING)
                self.post.assert_not_called()  # Recopié du catalogue : rien ne peut être inventé
        self.assertEqual(client.get(url).json()[-1]["content"], self.LISTING)  # Enregistré dans l'historique

    def test_advice_about_all_products_still_goes_to_the_model(self):
        client, url = self.shop()
        self.ask(client, url, "Propose une stratégie marketing pour tous mes produits")
        self.assertTrue(self.post.called)
        self.assertIn("Sac noir : prix 250 MAD", self.system())

    def test_missing_values_are_explicit_and_never_quoted_as_prices(self):
        client, url = self.account("partiel@example.ma", [product(A, "Sac rose", None, None)])
        self.assertEqual(self.ask(client, url, self.FULL),
                         "Voici le produit enregistré dans votre catalogue Ma boutique :\n"
                         "- Sac rose : prix non renseigné, stock non renseigné")
        self.assertEqual(self.ask(client, url, "Quel est le prix du Sac rose ?"),
                         "Je ne connais pas ce prix. Ajoutez un tarif ou un catalogue qui précise le produit et son prix.")
        self.post.assert_not_called()

    def test_full_catalogue_request_without_catalogue_stays_explicit(self):
        client, url = self.account("vide2@example.ma")
        self.assertEqual(self.ask(client, url, self.FULL),
                         "Je ne connais pas ce prix. Ajoutez un tarif ou un catalogue qui précise le produit et son prix.")
        self.assertEqual(self.ask(client, url, "Liste les produits de mon catalogue"),
                         "Je ne peux pas confirmer cette offre. Pouvez-vous ajouter un catalogue ou une liste de services ?")
        self.post.assert_not_called()

    def test_full_catalogue_lists_only_this_accounts_products(self):
        self.shop()
        other, url = self.account("karim2@example.ma", [product(A, "Babouches jaunes", 3, 90.0)])
        self.assertEqual(self.ask(other, url, self.FULL),
                         "Voici le produit enregistré dans votre catalogue Ma boutique :\n"
                         "- Babouches jaunes : prix 90 MAD, stock 3")

    # ---------- demandes de conseil qui citent prix, stocks ou catalogue ----------

    ADVICE = ("En tenant compte des produits de mon catalogue, de leurs prix, de leurs stocks et de leurs "
              "performances Instagram, propose-moi une stratégie marketing adaptée pour augmenter mes ventes.")

    def test_strategy_request_citing_prices_goes_to_the_model_with_the_catalogue(self):
        client, url = self.shop()
        reply = self.ask(client, url, self.ADVICE)
        self.assertEqual(reply, "Mettez le Sac noir en avant sur Instagram.")
        self.assertTrue(self.post.called)
        system = self.system()
        self.assertIn("Sac noir : prix 250 MAD, stock 9, Instagram : 120 vues, 9 j'aime, 2 commentaires, 1 partages", system)
        self.assertIn("Sac rose : prix 150 MAD, stock 0", system)
        self.assertIn("Café du Port", system)  # Profil de Ma boutique (PROFILE de ce fichier)
        self.assertEqual(self.post.call_args.kwargs["json"]["messages"][-1]["content"], self.ADVICE)

    def test_other_advice_wordings_reach_the_model(self):
        client, url = self.shop()
        for question in ("Recommande-moi un plan d'action pour écouler mes stocks",
                         "Analyse mes prix et dis-moi quoi améliorer",
                         "Quels conseils pour vendre plus avec mon catalogue ?"):
            with self.subTest(question=question):
                self.ask(client, url, question)
                self.assertTrue(self.post.called)
                self.assertIn("Sac noir : prix 250 MAD", self.system())

    def test_advice_keeps_the_feature_guard(self):
        client, url = self.shop()
        self.post.return_value = answer("Le Sac noir est en cuir véritable, mettez-le en avant.")
        self.assertEqual(self.ask(client, url, self.ADVICE),
                         "Je ne peux pas confirmer ces caractéristiques. Ajoutez une fiche produit pour les vérifier.")

    def test_advice_without_catalogue_reaches_the_model_without_products(self):
        client, url = self.account("conseil@example.ma")
        self.ask(client, url, self.ADVICE)
        self.assertTrue(self.post.called)
        self.assertNotIn("saved by the merchant", self.system())
        self.assertIn('"catalogue": []', self.system())

    def test_direct_fact_questions_keep_exact_or_prudent_answers(self):
        client, url = self.shop()
        cases = {
            "Quel est le prix du Sac noir ?":
                "Sac noir : prix 250 MAD, stock 9, Instagram : 120 vues, 9 j'aime, 2 commentaires, 1 partages",
            "Combien coûte le Sac rose ?": "Sac rose : prix 150 MAD, stock 0",
            "Quel est le prix du produit mis en avant ?":
                "Je ne connais pas ce prix. Ajoutez un tarif ou un catalogue qui précise le produit et son prix.",
            "Quel est le prix du Sac vert ?":
                "Je ne connais pas ce prix. Ajoutez un tarif ou un catalogue qui précise le produit et son prix.",
            self.FULL: self.LISTING,
        }
        for question, expected in cases.items():
            with self.subTest(question=question):
                self.assertEqual(self.ask(client, url, question), expected)
                self.post.assert_not_called()

    # ---------- stratégie fondée sur les données du catalogue ----------

    def cosmetics(self, email="beaute@example.ma"):
        return self.account(email, [
            product(A, "lip gloss", 166, 96.0, views=300, likes=55, comments=20, shares=15),
            product(B, "Produit concealer", 200, 100.0, views=60, likes=10, comments=3, shares=0)])

    DATA_REPLY = ("1. Mettez en avant le lip gloss (96 MAD) : 300 vues, 55 j'aime, 20 commentaires et 15 partages, "
                  "le meilleur engagement de votre catalogue.\n"
                  "2. Donnez plus de visibilité au Produit concealer : 60 vues et 0 partages pour un stock : 200.\n"
                  "3. Les vues et les j'aime ne sont pas des ventes : notez vos ventes par produit pour comparer.")

    def test_prompt_asks_for_a_product_by_product_analysis(self):
        client, url = self.cosmetics()
        self.ask(client, url, self.ADVICE)
        system = self.system()
        self.assertIn('"catalogue": ["lip gloss : prix 96 MAD, stock 166, Instagram : 300 vues, 55 j\'aime, '
                      '20 commentaires, 15 partages", "Produit concealer : prix 100 MAD, stock 200, Instagram : '
                      '60 vues, 10 j\'aime, 3 commentaires, 0 partages"]', system)
        for rule in ("work product by product", "compare their Instagram views, likes, comments and shares",
                     "which deserve more visibility", "take each stock into account",
                     "Quote figures exactly as listed, naming the product on the same line",
                     "no percentage, rate, ratio, frequency, target, sales, conversion, revenue or profit",
                     "Views and likes are not sales", "say which data is missing"):
            self.assertIn(rule, system)

    def test_data_driven_strategy_with_catalogue_figures_is_kept(self):
        client, url = self.cosmetics()
        self.post.return_value = answer(self.DATA_REPLY)
        self.assertEqual(self.ask(client, url, self.ADVICE), self.DATA_REPLY)

    def test_invented_or_misused_figures_still_fall_back(self):
        client, url = self.cosmetics()
        # Refus : comparaison tirée des seules données enregistrées (plus les idées génériques).
        fallback = catalogue_insights((
            "lip gloss : prix 96 MAD, stock 166, Instagram : 300 vues, 55 j'aime, 20 commentaires, 15 partages",
            "Produit concealer : prix 100 MAD, stock 200, Instagram : 60 vues, 10 j'aime, 3 commentaires, 0 partages"))
        self.assertIn("le plus vu est lip gloss (300 vues)", fallback)
        self.assertIn("le plus grand stock est Produit concealer (stock : 200)", fallback)
        for invented in (
            "Publiez le lip gloss 3 fois par semaine.",                      # Fréquence inventée
            "Le lip gloss a un taux d'engagement de 25 %.",                  # Indicateur calculé
            "Le lip gloss a généré 55 ventes.",                              # J'aime présentés comme ventes
            "Le Produit concealer a 200 vues.",                              # 200 est son stock
            "Le lip gloss à 100 MAD est votre meilleur produit.",            # Prix d'un autre produit
            "Mettez en avant un nouveau mascara à 80 MAD.",                  # Produit inventé
            "Offrez une remise sur le lip gloss (96 MAD).",                  # Offre
        ):
            with self.subTest(reply=invented):
                self.post.return_value = answer(invented)
                self.assertEqual(self.ask(client, url, self.ADVICE), fallback)

    def test_figures_stay_refused_without_catalogue_or_when_numbers_are_forbidden(self):
        client, url = self.account("sanscat@example.ma")
        self.post.return_value = answer("Mettez en avant le lip gloss (96 MAD) : 300 vues.")
        self.assertEqual(self.ask(client, url, self.ADVICE), marketing_ideas("French", self.ADVICE))
        shop, shop_url = self.cosmetics("sanschiffres@example.ma")
        question = "Propose une stratégie marketing pour mes produits sans aucun chiffre."
        self.assertEqual(self.ask(shop, shop_url, question), marketing_ideas("French", question))

    def test_figure_check_on_the_four_product_catalogue(self):
        rows = [("blush pink", 50.0, 150, 100, 20, 5, 2), ("lip gloss", 96.0, 166, 300, 55, 20, 15),
                ("liquid blush", 150.0, 300, 200, 60, 15, 10), ("Produit concealer", 100.0, 200, 60, 10, 3, 0)]
        catalogue = tuple(sorted(catalogue_line(dict(zip(
            ("name", "price", "stock_quantity", "instagram_views", "instagram_likes",
             "instagram_comments", "instagram_shares"), row))) for row in rows))
        accepted = ["1. Mettez en avant le lip gloss (96 MAD) : 300 vues, 55 j'aime, 15 partages.",
                    "- Le liquid blush a 60 j'aime et un stock : 300.",
                    "Le blush pink a 20 likes et 2 partages."]
        refused = ["Le liquid blush a 300 vues.", "Le lip gloss a 20 partages.",
                   "Le lip gloss à 50 MAD est votre meilleur produit.", "Publiez 3 fois par semaine le blush pink.",
                   "Le lip gloss a 55 clients fidèles.", "Le lip gloss coûte 96 MAD et 10 % de plus ailleurs."]
        for text in accepted:
            self.assertTrue(catalogue_figures_supported(text, catalogue), text)
        for text in refused:
            self.assertFalse(catalogue_figures_supported(text, catalogue), text)
        self.assertFalse(catalogue_figures_supported("Le lip gloss a 300 vues.", ()))

    def test_guard_log_names_the_reason_without_content(self):
        client, url = self.cosmetics()
        self.post.return_value = answer("Publiez le lip gloss 3 fois par semaine.")
        with self.assertLogs("shoppilot.copilot", level="WARNING") as logs:
            self.ask(client, url, self.ADVICE)
        self.assertEqual(logs.output, ["WARNING:shoppilot.copilot:Copilot : réponse du modèle remplacée par "
                                       "unsupported_advice (nombre absent du catalogue du produit nommé sur la ligne)"])
        for private in ("lip gloss", "Publiez", "96", "Café du Port"):
            self.assertNotIn(private, logs.output[0])
        self.post.return_value = answer(self.DATA_REPLY)
        with self.assertNoLogs("shoppilot.copilot", level="WARNING"):
            self.ask(client, url, self.ADVICE)


class SharedModeCatalogueTests(unittest.TestCase):
    """Mode sans comptes (démo) : base partagée, catalogue de 4 produits enregistré dans
    product_inventory (base temporaire, jamais data/shoppilot.db)."""

    ROWS = [("blush pink", 50.0, 150, 100, 20, 5, 2), ("lip gloss", 96.0, 166, 300, 55, 20, 15),
            ("liquid blush", 150.0, 300, 200, 60, 15, 10), ("Produit concealer", 100.0, 200, 60, 10, 3, 0)]
    LISTING = ("Voici les 4 produits enregistrés dans votre catalogue Ma boutique :\n"
               "- blush pink : prix 50 MAD, stock 150, Instagram : 100 vues, 20 j'aime, 5 commentaires, 2 partages\n"
               "- lip gloss : prix 96 MAD, stock 166, Instagram : 300 vues, 55 j'aime, 20 commentaires, 15 partages\n"
               "- liquid blush : prix 150 MAD, stock 300, Instagram : 200 vues, 60 j'aime, 15 commentaires, 10 partages\n"
               "- Produit concealer : prix 100 MAD, stock 200, Instagram : 60 vues, 10 j'aime, 3 commentaires, 0 partages")
    COMPARE = ("Compare mes produits à partir de leurs prix, stocks et statistiques Instagram. "
               "Quel produit devrais-je promouvoir en priorité et pourquoi ?")
    # Demande de conseil (stratégie) : traitée par le modèle, avec les garde-fous.
    ADVICE_Q = ("Propose une stratégie marketing pour mes produits à partir de leurs prix, stocks et "
                "statistiques Instagram. Lequel devrais-je mettre en avant en priorité ?")
    # Réponse affichée quand la réponse du modèle est refusée : uniquement les données enregistrées.
    INSIGHTS = ("Voici ce que montrent les données enregistrées dans Ma boutique :\n"
                "- Visibilité (vues) : le plus vu est lip gloss (300 vues), le moins vu est Produit concealer (60 vues).\n"
                "- Engagement : le plus de j'aime : liquid blush (60) ; le plus de commentaires : lip gloss (20) ; "
                "le plus de partages : lip gloss (15).\n"
                "- Stock actuel : le plus grand stock est liquid blush (stock : 300), le plus petit est blush pink "
                "(stock : 150). Le stock indique ce qui reste à vendre, pas ce qui s'est vendu.\n"
                "- Prix : le moins cher est blush pink (50 MAD), le plus cher est liquid blush (150 MAD).\n"
                "Aucun produit n'est en tête sur tous les critères : le choix dépend de votre objectif. Par exemple, "
                "pour la visibilité, appuyez-vous sur lip gloss, déjà le plus vu ; pour l'engagement, sur liquid blush, "
                "qui recueille le plus de j'aime ; pour déstocker, mettez en avant liquid blush, qui a le plus grand "
                "stock ; pour faire découvrir un produit peu vu, donnez plus de visibilité à Produit concealer.\n"
                "Les vues et les j'aime ne sont pas des ventes : notez vos ventes par produit pour comparer réellement.")

    def setUp(self):
        from strategy import storage

        self.folder = Path(tempfile.mkdtemp())
        db = self.folder / "shoppilot.db"
        storage.init_db(db)
        storage.save_inventory([
            {"product_id": f"p{i}", "name": name, "price": price, "stock_quantity": stock, "category": "beaute",
             "instagram_views": views, "instagram_likes": likes, "instagram_comments": comments,
             "instagram_shares": shares}
            for i, (name, price, stock, views, likes, comments, shares) in enumerate(self.ROWS)], db)
        self.client = self.enterContext(TestClient(create_app(Settings(db_path=db))))  # SHOPPILOT_AUTH off
        self.assertEqual(self.client.put("/api/business/profile", json=PROFILE).status_code, 200)
        self.url = f"{ROOT}/{self.client.post(ROOT, json={}).json()['id']}/messages"
        self.post = self.enterContext(patch("copilot.services.ollama.httpx2.post"))
        self.post.return_value = answer("Réponse du modèle")

        def cleanup():
            gc.collect()
            shutil.rmtree(self.folder, ignore_errors=True)

        self.addCleanup(cleanup)

    def ask(self, content):
        self.post.reset_mock()
        response = self.client.post(self.url, json={"content": content, "response_language": "French"})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["assistant"]["content"]

    def test_catalogue_questions_list_the_four_saved_products(self):
        for question in ("Quels produits sont actuellement dans mon catalogue ? Donne-moi leurs prix et leurs stocks.",
                         "Quels sont les prix de mes produits ?",
                         "Donne-moi les noms exacts de tous les produits de mon catalogue, avec leurs prix et "
                         "leurs stocks. N'invente aucune information."):
            with self.subTest(question=question):
                self.assertEqual(self.ask(question), self.LISTING)
                self.post.assert_not_called()

    def test_advice_goes_to_the_model_with_the_whole_catalogue(self):
        self.assertEqual(self.ask(self.ADVICE_Q), "Réponse du modèle")
        self.assertTrue(self.post.called)
        system = self.post.call_args.kwargs["json"]["messages"][0]["content"]
        for line in self.LISTING.splitlines()[1:]:
            self.assertIn(line[2:], system)
        self.assertIn("work product by product", system)

    def test_advice_keeps_real_figures_and_refuses_invented_ones(self):
        real = ("1. Promouvez en priorité le lip gloss : 300 vues, 55 j'aime, 20 commentaires et 15 partages.\n"
                "2. Le liquid blush (150 MAD) a 60 j'aime et un stock : 300, à mettre davantage en avant.\n"
                "3. Le Produit concealer a 60 vues et 0 partages : testez un nouveau visuel.")
        self.post.return_value = answer(real)
        self.assertEqual(self.ask(self.ADVICE_Q), real)
        self.post.return_value = answer("Le lip gloss a généré 55 ventes cette semaine.")
        self.assertEqual(self.ask(self.ADVICE_Q), self.INSIGHTS)

    def test_single_product_facts_stay_exact_or_prudent(self):
        self.assertEqual(self.ask("Quel est le prix du lip gloss ?"),
                         "lip gloss : prix 96 MAD, stock 166, Instagram : 300 vues, 55 j'aime, 20 commentaires, 15 partages")
        self.assertEqual(self.ask("Quel est le prix du mascara ?"),
                         "Je ne connais pas ce prix. Ajoutez un tarif ou un catalogue qui précise le produit et son prix.")
        self.post.assert_not_called()

    def test_channel_name_and_short_product_names_are_not_false_refusals(self):
        # Réponse réelle de qwen3:4b (23/12), sans ses offres : le canal « Promotion en boutique »
        # de Ma boutique et le nom court « concealer » ne sont ni une offre ni un chiffre inventé.
        real = ("- Priorise le lip gloss (55 j'aime, 20 commentaires, 15 partages) pour une promotion en "
                "boutique et via WhatsApp Business.\n"
                "- Réduis le stock du concealer (0 partages) avec une campagne Instagram limitée.")
        self.post.return_value = answer(real)
        self.assertEqual(self.ask(self.ADVICE_Q), real)
        for refused in ("Priorise le lip gloss avec un code promo.",                 # offre
                        "Offrez une réduction sur le Produit concealer (100 MAD).",   # offre
                        "Le blush a 100 vues.",                                       # nom ambigu
                        "Le liquid blush a 20 % de conversion (200 vues, 60 j'aime)."):  # indicateur inventé
            with self.subTest(reply=refused):
                self.post.return_value = answer(refused)
                self.assertEqual(self.ask(self.ADVICE_Q), self.INSIGHTS)

    def test_prompt_forbids_offers_ratios_and_roi(self):
        self.ask(self.ADVICE_Q)
        system = self.post.call_args.kwargs["json"]["messages"][0]["content"]
        for rule in ("no percentage, rate, ratio", "do not mention ROI or ROAS",
                     "Use each product's exact catalogue name",
                     "Never suggest a discount, promo code, reduction, free gift or special offer"):
            self.assertIn(rule, system)

    def test_real_qwen_answers_are_checked_against_the_catalogue(self):
        # Vraies réponses de qwen3:4b (23/12) sur ce catalogue : la 1re suggère des « offres en boutique »
        # et dit à tort que le lip gloss a « le plus de stock (166) » ; la 2e dit à tort « le plus de
        # j'aime (55) » (le liquid blush en a 60). Les deux sont refusées, la comparaison des données reste.
        for wrong in ("Utilise le liquid blush : il a le plus de j'aime (60). Cible-le via des offres en boutique.",
                      "Le lip gloss a le plus de stock (166) et le plus de vues (300).",
                      "Le lip gloss.\n- Il a le plus de vues (300) et de j'aime (55) sur Instagram."):
            with self.subTest(reply=wrong):
                self.post.return_value = answer(wrong)
                self.assertEqual(self.ask(self.ADVICE_Q), self.INSIGHTS)
        right = ("Produit à mettre en avant en priorité : le lip gloss.\n"
                 "- Il a le plus de vues (300), de commentaires (20) et de partages (15).\n"
                 "- Le liquid blush a le plus de j'aime (60) et le plus grand stock : 300.\n"
                 "- Le Produit concealer a le moins de vues (60) : donnez-lui plus de visibilité.")
        self.post.return_value = answer(right)
        self.assertEqual(self.ask(self.ADVICE_Q), right)

    def test_without_catalogue_the_generic_ideas_stay(self):
        from strategy import storage  # noqa: F401  (base partagée vide de produits)

        empty = self.folder / "vide.db"
        client = self.enterContext(TestClient(create_app(Settings(db_path=empty))))
        self.assertEqual(client.put("/api/business/profile", json=PROFILE).status_code, 200)
        url = f"{ROOT}/{client.post(ROOT, json={}).json()['id']}/messages"
        self.post.return_value = answer("Mettez en avant le lip gloss : 300 vues.")
        reply = client.post(url, json={"content": self.ADVICE_Q}).json()["assistant"]["content"]
        self.assertEqual(reply, marketing_ideas("French", self.ADVICE_Q))

    # ---------- affirmations comparatives (réponse réelle de qwen3:4b du 23/12 : « le plus vendu ») ----------

    def test_sales_profit_and_conversion_claims_are_refused(self):
        for wrong in ("Le lip gloss est le produit le plus vendu (stock : 166).",
                      "Le lip gloss est votre best-seller : 300 vues.",
                      "Le liquid blush se vend le mieux avec un stock de 300.",
                      "Le lip gloss est le produit le plus rentable.",
                      "Le lip gloss a le meilleur taux de conversion.",
                      "Le lip gloss est votre meilleur produit."):
            with self.subTest(reply=wrong):
                self.post.return_value = answer(wrong)
                self.assertEqual(self.ask(self.ADVICE_Q), self.INSIGHTS)

    def test_superlatives_without_figures_are_checked_against_all_products(self):
        for wrong in ("Le lip gloss a le plus de j'aime.",           # liquid blush : 60
                      "Le lip gloss a le plus grand stock.",          # liquid blush : 300
                      "Le blush pink est le produit le plus cher.",   # c'est le moins cher
                      "Le liquid blush est le moins cher.",
                      "Le blush pink est le moins vu."):              # Produit concealer : 60 vues
            with self.subTest(reply=wrong):
                self.post.return_value = answer(wrong)
                self.assertEqual(self.ask(self.ADVICE_Q), self.INSIGHTS)

    def test_a_correct_trade_off_comparison_is_kept(self):
        right = ("Visibilité : le lip gloss a le plus de vues (300) et le plus de partages (15).\n"
                 "Engagement : le liquid blush a le plus de j'aime (60) ; il a aussi le plus grand stock : 300.\n"
                 "Prix : le blush pink est le moins cher (50 MAD), le liquid blush le plus cher.\n"
                 "Le Produit concealer est le moins vu (60 vues).\n"
                 "Aucun produit n'est en tête partout : pour la visibilité, mettez en avant le lip gloss ; pour "
                 "déstocker, le liquid blush.")
        self.post.return_value = answer(right)
        self.assertEqual(self.ask(self.ADVICE_Q), right)

    def test_prompt_separates_the_four_dimensions(self):
        self.ask(self.ADVICE_Q)
        system = self.post.call_args.kwargs["json"]["messages"][0]["content"]
        for rule in ("visibility (views), engagement (likes, comments, shares), current inventory (stock) and price",
                     "when the question mentions prices, compare the prices too",
                     "Stock is what is left to sell, never sales", "never call a product best-selling",
                     "explain the trade-off and recommend by objective"):
            self.assertIn(rule, system)

    def test_listing_still_bypasses_the_model(self):
        self.assertEqual(self.ask("Quels produits sont actuellement dans mon catalogue ? Donne-moi leurs prix et "
                                  "leurs stocks."), self.LISTING)
        self.post.assert_not_called()

    def test_prompt_gives_the_verified_comparisons(self):
        self.ask(self.ADVICE_Q)
        system = self.post.call_args.kwargs["json"]["messages"][0]["content"]
        self.assertIn("Verified comparisons across all products (reuse them, never recompute or contradict them):", system)
        for line in self.INSIGHTS.splitlines()[1:5]:
            self.assertIn(line, system)

    def test_an_exact_and_named_interactions_total_is_allowed(self):
        right = ("Engagement : le lip gloss a 55 j'aime + 20 commentaires + 15 partages = 90 interactions.\n"
                 "Le liquid blush a le plus de j'aime (60).")
        self.post.return_value = answer(right)
        self.assertEqual(self.ask(self.ADVICE_Q), right)
        self.post.return_value = answer("Le blush pink a 90 interactions.")  # Total d'un autre produit
        self.assertEqual(self.ask(self.ADVICE_Q), self.INSIGHTS)

    def test_comparison_is_answered_from_the_data_by_dimension(self):
        # « Compare… » : comparaison factuelle, vérifiée sur tous les produits, sans le modèle (réponse réelle
        # de qwen3:4b du 23/12 : « lip gloss, le produit le plus vendu » à cause de son stock de 166).
        self.assertEqual(self.ask(self.COMPARE), self.INSIGHTS)
        self.post.assert_not_called()
        for expected in ("le plus vu est lip gloss (300 vues)", "le plus de partages : lip gloss (15)",
                         "le plus de j'aime : liquid blush (60)", "le plus grand stock est liquid blush (stock : 300)",
                         "le moins cher est blush pink (50 MAD)", "le moins vu est Produit concealer (60 vues)",
                         "Le stock indique ce qui reste à vendre, pas ce qui s'est vendu",
                         "le choix dépend de votre objectif"):
            self.assertIn(expected, self.INSIGHTS)
        self.assertNotRegex(self.INSIGHTS, r"(?i)plus vendu|best-seller|rentab|conversion|chiffre d.affaires")

    def test_other_comparison_wordings(self):
        for question in ("Compare les prix et les stocks de mes produits.",
                         "Fais un classement de mes produits selon leurs statistiques Instagram."):
            with self.subTest(question=question):
                self.assertEqual(self.ask(question), self.INSIGHTS)
                self.post.assert_not_called()

    def test_exclusivity_claims_are_checked_against_all_products(self):
        # Réponse réelle de qwen3:4b (23/12) : « Il est le seul produit à avoir des partages (15) » (faux).
        self.post.return_value = answer("Mettez en avant le lip gloss.\n- Il est le seul produit à avoir des partages (15).")
        self.assertEqual(self.ask(self.ADVICE_Q), self.INSIGHTS)
        right = ("Le Produit concealer est le seul sans partages : donnez-lui plus de visibilité.\n"
                 "Le lip gloss est le seul produit avec 300 vues.")
        self.post.return_value = answer(right)
        self.assertEqual(self.ask(self.ADVICE_Q), right)

if __name__ == "__main__":
    unittest.main()
