import json
import unittest
from unittest.mock import patch

import httpx2

from creative.services.comfyui import BASE_URL, PNG, WORKFLOW, ComfyUIClient, ComfyUIError, build_workflow


JOB = "96fce620-22cb-4aa5-aadf-a0f08fea498e"
IMAGE = {"filename": "pizza_00001_.png", "subfolder": "ads", "type": "output"}


def history(image=IMAGE):
    return {JOB: {"status": {"status_str": "success", "completed": True},
                  "outputs": {"7": {"images": [image]}}}}


class WorkflowTests(unittest.TestCase):
    def test_three_overrides_only(self):
        before = WORKFLOW.read_bytes()
        expected = json.loads(before)
        expected["2"]["inputs"]["text"] = "Pizza à Oujda"
        expected["5"]["inputs"]["seed"] = 0
        expected["7"]["inputs"]["filename_prefix"] = "pizza"
        self.assertEqual(build_workflow(" Pizza à Oujda ", 0, "pizza"), expected)
        self.assertEqual(WORKFLOW.read_bytes(), before)

    def test_separate_requests(self):
        with patch("creative.services.comfyui.secrets.randbits", side_effect=[12, 34]):
            a, b = build_workflow("one"), build_workflow("two")
        self.assertEqual(a["2"]["inputs"]["text"], "one")
        self.assertEqual([g["5"]["inputs"]["seed"] for g in (a, b)], [12, 34])
        self.assertNotEqual(a["7"]["inputs"], b["7"]["inputs"])

    def test_invalid_arguments(self):
        for args in [(" ",), ("x", -1), ("x", True), ("x", 2**64), ("x", 9, "../image")]:
            with self.assertRaises(ValueError):
                build_workflow(*args)

    def test_bad_workflow(self):
        for value in ("not json", "{}", "null"):
            with patch("creative.services.comfyui.WORKFLOW") as workflow:
                workflow.read_text.return_value = value
                with self.assertRaises(ComfyUIError) as caught:
                    build_workflow("pizza")
                self.assertEqual(caught.exception.status, 500)


class ClientTests(unittest.IsolatedAsyncioTestCase):
    def client(self, *responses, timeout=2):
        self.calls = []
        queue = iter(responses)

        def handle(request):
            self.calls.append(request)
            self.assertTrue(str(request.url).startswith(BASE_URL + "/"))
            item = next(queue)
            if isinstance(item, Exception):
                raise item
            if isinstance(item, httpx2.Response):
                return item
            return httpx2.Response(200, json=item)

        return ComfyUIClient(transport=httpx2.MockTransport(handle), timeout=timeout,
                             poll_interval=0.001)

    async def test_queue_poll_download(self):
        client = self.client({"prompt_id": JOB}, {}, {"other": {}}, history(),
                             httpx2.Response(200, content=PNG + b"fixture"))
        result = await client.generate("Pizza", seed=42, prefix="pizza")
        self.assertEqual([(r.method, r.url.path) for r in self.calls],
                         [("POST", "/prompt")] + [("GET", f"/history/{JOB}")] * 3 + [("GET", "/view")])
        self.assertEqual(json.loads(self.calls[0].content), {"prompt": build_workflow("Pizza", 42, "pizza")})
        self.assertEqual(dict(self.calls[-1].url.params), IMAGE)
        self.assertEqual((result.prompt_id, result.seed, result.filename, result.content),
                         (JOB, 42, IMAGE["filename"], PNG + b"fixture"))

    async def test_rejections(self):
        for item in (httpx2.Response(400), httpx2.Response(200, content=b"oops"), [],
                     {"prompt_id": "../view"}, {"prompt_id": JOB, "node_errors": {"5": "invalid"}}):
            with self.assertRaises(ComfyUIError) as caught:
                await self.client(item).generate("Pizza")
            self.assertEqual(caught.exception.status, 502)
            self.assertEqual(len(self.calls), 1)

    async def test_invalid_history(self):
        for item in ({JOB: {"status": {"status_str": "error"}}}, {JOB: {}},
                     history(dict(IMAGE, filename="../private.png")),
                     history(dict(IMAGE, subfolder="../secret")), history(dict(IMAGE, type="input"))):
            with self.assertRaises(ComfyUIError) as caught:
                await self.client({"prompt_id": JOB}, item).generate("Pizza")
            self.assertEqual(caught.exception.status, 502)
            self.assertEqual(len(self.calls), 2)

    async def test_invalid_download(self):
        for response in (httpx2.Response(404), httpx2.Response(200, content=b"not a PNG")):
            with self.assertRaises(ComfyUIError) as caught:
                await self.client({"prompt_id": JOB}, history(), response).generate("Pizza")
            self.assertEqual(caught.exception.status, 502)

    async def test_connection_and_timeout(self):
        for error, status in [(httpx2.ConnectError("offline"), 503), (httpx2.ReadTimeout("slow"), 504)]:
            with self.assertRaises(ComfyUIError) as caught:
                await self.client(error).generate("Pizza")
            self.assertEqual(caught.exception.status, status)
            self.assertEqual(len(self.calls), 1)

    async def test_deadline_while_pending(self):
        client = self.client({"prompt_id": JOB}, {}, timeout=0.05)
        client.poll_interval = 1
        with self.assertRaises(ComfyUIError) as caught:
            await client.generate("Pizza")
        self.assertEqual(caught.exception.status, 504)
        self.assertEqual(len(self.calls), 2)
