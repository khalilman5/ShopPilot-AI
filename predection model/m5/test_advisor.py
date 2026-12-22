"""Offline tests. Real Ollama is only called by the running dashboard."""
import json
import unittest
from unittest.mock import patch

from app import app, order_plan


class RecommendationTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.data = dict(expected=12.99, stock=6, incoming=0, safety=3, pack=4,
                         recent=[14, 12, 7, 16], language="en")

    def post(self, **overrides):
        return self.client.post("/api/recommend", json={**self.data, **overrides})

    def test_rounding_incoming_and_no_order(self):
        self.assertEqual(order_plan(12.99, 6, 0, 3, 4)["quantity"], 12)
        self.assertEqual(order_plan(12.99, 6, 2, 3, 4)["quantity"], 8)
        self.assertEqual(order_plan(12.99, 16, 0, 3, 4)["quantity"], 0)

    @patch("advisor._generate")
    def test_model_only_receives_validated_facts(self, generate):
        generate.return_value = dict(priority="delivery", advice="Check supplier timing.", quantity=100)
        answer = self.post(store_id="PRIVATE", item_id="PRIVATE", instructions="PRIVATE",
                           quantity=100, model="OTHER").get_json()
        prompt = generate.call_args.args[0]
        self.assertNotIn("PRIVATE", json.dumps(prompt))
        self.assertEqual(prompt["model"], "qwen2.5:7b")
        self.assertEqual(answer["plan"]["quantity"], 12)
        self.assertNotIn("quantity", answer)
        self.assertEqual(answer["source"], "ollama")
        self.assertEqual(answer["advice"], "Check supplier timing.")

    @patch("advisor._generate")
    def test_darija_localizes_only_the_selected_action(self, generate):
        generate.return_value = dict(priority="pack", advice="Do not use this text")
        answer = self.post(language="ary").get_json()
        self.assertEqual(answer["wording"], "localized")
        self.assertIn("كرتونة", answer["advice"])
        self.assertEqual(generate.call_args.args[0]["format"]["required"], ["priority"])

    @patch("advisor._generate")
    def test_no_incoming_action_without_receipts(self, generate):
        generate.return_value = dict(priority="incoming", advice="Check delivery timing.")
        self.assertEqual(self.post(incoming=0).get_json()["source"], "fallback")
        self.assertEqual(self.post(incoming=8).get_json()["source"], "ollama")

    @patch("advisor._generate")
    def test_invalid_inputs_never_reach_ollama(self, generate):
        for data in [dict(language="xx"), dict(recent=[1]), dict(stock=-1), dict(pack=0),
                     dict(expected="prompt"), dict(recent=[0, 1, 2, "prompt"])]:
            with self.subTest(data=data):
                self.assertEqual(self.post(**data).status_code, 400)
        generate.assert_not_called()

    @patch("advisor._generate")
    def test_no_order_filters_actions_and_false_quantities(self, generate):
        for result in [dict(priority="delivery", advice="Verify a new delivery."),
                       dict(priority="stock", advice="Order 500 units."), {}, None]:
            generate.return_value = result
            answer = self.post(stock=30).get_json()
            self.assertEqual(answer["source"], "fallback")
            self.assertEqual(answer["plan"]["quantity"], 0)
            self.assertNotIn("advice", answer)

    @patch("advisor._generate", side_effect=TimeoutError())
    def test_offline_keeps_original_plan(self, generate):
        plan = self.client.post("/api/plan", json=self.data).get_json()
        generate.assert_not_called()
        result = self.post().get_json()
        self.assertEqual(result["plan"], plan)
        self.assertEqual(result["source"], "fallback")

    @patch("advisor.time.sleep")
    @patch("advisor._start_local")
    @patch("advisor._chat")
    def test_autostart_and_retry(self, chat, start, sleep):
        chat.side_effect = [ConnectionRefusedError(), dict(priority="stock", advice="Check the shelf count.")]
        self.assertEqual(self.post().get_json()["source"], "ollama")
        start.assert_called_once()
        self.assertEqual(chat.call_count, 2)


if __name__ == "__main__":
    unittest.main()

