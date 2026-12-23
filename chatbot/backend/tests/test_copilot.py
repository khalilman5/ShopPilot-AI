import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx2
from fastapi.testclient import TestClient

from app.database.sqlite import connection
from app.main import create_app
from app.services.copilot import MAX_TURNS
from app.services.ollama import OllamaChat
from test_profiles import PROFILE, URL


def conversations(profile_id):
    return f"/api/copilot/profiles/{profile_id}/conversations"


def answer(text):
    return httpx2.Response(200, json={
        "done": True, "message": {"role": "assistant", "content": json.dumps({"answer": text}), "thinking": "private"}
    })


class CopilotTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder) / "test.sqlite3"
        self.client = self.enterContext(TestClient(create_app(self.path)))
        self.profile = self.client.post(URL, json=PROFILE).json()
        self.root = conversations(self.profile["id"])
        self.chat = self.client.post(self.root, json={}).json()
        self.messages = self.root + "/" + self.chat["id"] + "/messages"
        self.post = self.enterContext(patch("app.services.ollama.httpx2.post"))
        self.post.return_value = answer("Réponse")
        self.enterContext(patch.dict(os.environ, {
            "OLLAMA_BASE_URL": "http://127.0.0.1:11434/",
            "OLLAMA_MODEL": "qwen3:4b",
            "OLLAMA_TIMEOUT_SECONDS": "120",
        }))

    def send(self, content):
        response = self.client.post(self.messages, json={"content": content})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def prompt(self):
        return self.post.call_args.kwargs["json"]["messages"]

    def test_real_profile_context_and_current_values(self):
        self.send("  Conseils ?  ")
        args = self.post.call_args
        self.assertEqual(args.args[0], "http://127.0.0.1:11434/api/chat")
        self.assertEqual(args.kwargs["json"]["model"], "qwen3:4b")
        self.assertFalse(args.kwargs["json"]["stream"])
        self.assertFalse(args.kwargs["json"]["think"])
        self.assertEqual(args.kwargs["json"]["format"]["required"], ["answer"])
        system, question = self.prompt()
        self.assertEqual(system["role"], "system")
        for value in PROFILE.values():
            self.assertIn(str(value), system["content"])
        self.assertNotIn(self.profile["id"], system["content"])
        self.assertIn("Never invent", system["content"])
        self.assertIn("never promise", system["content"].lower())
        self.assertEqual(question, {"role": "user", "content": "Conseils ?"})
        updated = {**PROFILE, "location": "Rabat", "marketing_budget": 0, "currency": "EUR"}
        self.client.put(URL + "/" + self.profile["id"], json=updated)
        self.send("Et maintenant ?")
        system, first, reply, last = self.prompt()
        self.assertIn("Rabat", system["content"])
        self.assertIn("EUR", system["content"])
        self.assertNotIn("Casablanca", system["content"])
        self.assertNotIn("1250.99", system["content"])
        self.assertEqual(first, question)
        self.assertEqual(reply, {"role": "assistant", "content": "Réponse"})
        self.assertEqual(last["content"], "Et maintenant ?")

    def test_history_and_title_survive_restart(self):
        self.assertEqual(self.client.get(self.messages).json(), [])
        self.post.return_value = answer("  Réponse enregistrée ")
        result = self.send("Question")
        self.assertEqual(result["assistant"]["content"], "Réponse enregistrée")
        self.assertEqual(result["conversation"]["title"], "Question")
        second = self.client.post(self.root, json={"title": "Another topic"})
        self.assertEqual(second.status_code, 201)
        with TestClient(create_app(self.path)) as restarted:
            chats = restarted.get(self.root).json()
            self.assertEqual(chats, [second.json(), result["conversation"]])
            self.assertEqual(restarted.get(self.messages).json(), [result["user"], result["assistant"]])
            self.assertEqual(restarted.get(URL + "/" + self.profile["id"]).json(), self.profile)

    def test_business_and_conversation_isolation(self):
        self.send("Confidential first business question")
        other = self.client.post(URL, json={**PROFILE, "business_name": "Another business"}).json()
        root = conversations(other["id"])
        self.assertEqual(self.client.get(root).json(), [])
        wrong = root + "/" + self.chat["id"] + "/messages"
        self.assertEqual(self.client.get(wrong).status_code, 404)
        self.assertEqual(self.client.post(wrong, json={"content": "Question"}).status_code, 404)
        self.assertEqual(self.post.call_count, 1)
        for target in (root, self.root):
            cid = self.client.post(target, json={}).json()["id"]
            self.messages = f"{target}/{cid}/messages"
            self.send("New question")
            self.assertEqual(len(self.prompt()), 2)
            self.assertNotIn("Confidential", str(self.prompt()))
            if target == root:
                self.assertNotIn(PROFILE["business_name"], str(self.prompt()))
                self.assertIn("Another business", str(self.prompt()))

    def test_validation_and_unknown_ids(self):
        for body in ({}, {"content": "  "}, {"content": "x" * 2001}, {"content": 1},
                     {"content": "x", "role": "system"}, {"content": "x", "profile_id": str(uuid4())}):
            with self.subTest(body=body):
                self.assertEqual(self.client.post(self.messages, json=body).status_code, 422)
        for body in ({"title": " "}, {"title": "x" * 101}, {"profile_id": str(uuid4())}):
            self.assertEqual(self.client.post(self.root, json=body).status_code, 422)
        self.assertEqual(self.client.get(conversations("bad")).status_code, 422)
        self.assertEqual(self.client.post(conversations(uuid4()), json={}).status_code, 404)
        self.assertEqual(self.client.get(self.root + "/bad/messages").status_code, 422)
        self.assertEqual(self.client.get(f"{self.root}/{uuid4()}/messages").status_code, 404)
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
                self.assertIn(detail, result.json()["detail"])
        self.assertEqual(self.client.get(self.messages).json(), [])
        self.assertEqual(self.client.get(self.root).json(), [self.chat])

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
        self.assertEqual([m["content"] for m in self.client.get(self.messages).json()],
                         ["Second question", "Deuxième réponse"])

    def test_storage_failure_rolls_back_pair_and_title(self):
        with connection(self.path) as db:
            db.execute("""CREATE TRIGGER fail_answer BEFORE INSERT ON copilot_messages
                          WHEN NEW.role = 'assistant' BEGIN SELECT RAISE(ABORT, 'test'); END""")
        response = self.client.post(self.messages, json={"content": "Question"})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.client.get(self.messages).json(), [])
        self.assertEqual(self.client.get(self.root).json(), [self.chat])
