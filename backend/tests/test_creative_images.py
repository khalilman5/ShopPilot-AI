import gc
import asyncio
from concurrent.futures import ThreadPoolExecutor
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from api.main import create_app
from api.settings import Settings
from creative.schemas.advertisements import GeneratedCopy, Variants
from creative.services.claimguard import ClaimGuardUnavailable
from creative.services.advertisements import Proofreading, repair_schema
from creative.services.comfyui import ComfyUIError, GeneratedImage, PNG
from tests.test_copilot import PROFILE
from tests.test_business_api import product
from tests.test_strategy_service import A, simulate

URL = "/api/business/profile"


class ImageTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.generate = self.enterContext(patch("creative.services.image_jobs.ComfyUIClient.generate"))
        self.generate.return_value = GeneratedImage("internal", 0, "private.png", PNG + b"fixture")
        self.addCleanup(gc.collect)  # Release SQLite handles before Windows removes the temp directory.
        self.client = self.enterContext(TestClient(create_app(Settings(db_path=Path(folder) / "test.db", simulate=simulate))))
        self.jobs = self.client.app.state.image_jobs
        self.client.put(URL, json=PROFILE).raise_for_status()
        self.root = "/api/creative/images"

        self.ads = "/api/creative/ads"
        self.guard = self.enterContext(patch("creative.services.claimguard.predict", return_value="no_claim_detected"))
        self.enterContext(patch("creative.services.advertisements.proofread",
                                return_value=Proofreading(title="ok", body="ok", cta="ok")))
        self.enterContext(patch("creative.services.ollama.OllamaChat.generate",
                                return_value=Variants(ads=[GeneratedCopy(
                                    title="A pause for your day",
                                    body="Find a moment to slow down with a cup of coffee and enjoy a simple pause in the middle of a full day.",
                                    cta="Discover our selection", angle="emotional")])))
        self.brief = dict(product="Café", count=1, language="English", channel="Instagram", tone="friendly")

    def draft(self):
        result = self.client.post(self.ads + "/generate", json=self.brief)
        self.assertEqual(result.status_code, 200, result.text)
        ad = result.json()[0]
        fields = {key: ad[key] for key in ("title", "body", "cta")}
        text = "\n".join(fields[key] for key in ("title", "body", "cta"))
        return dict(ad_id=ad["ad_id"], version=ad["version"], text=text, brief=self.brief, **fields), {
            "Authorization": "Bearer " + ad["review_token"]}

    def approve(self, body, editor, *, evidence=False):
        payload = body | {"evidence_confirmed_for": body["version"]} if evidence else body
        response = self.client.post(self.ads + "/approve", json=payload, headers=editor)
        self.assertEqual(response.status_code, 200, response.text)
        return {"Authorization": "Bearer " + response.json()["approval_token"]}

    def start(self, body, grant):
        return self.client.post(self.root + "/generate", json=body, headers=grant)

    def submit(self):
        body, editor = self.draft()
        grant = self.approve(body, editor)
        response = self.start(dict(body, seed=0), grant)
        self.assertEqual(response.status_code, 202, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        ticket = response.json()
        self.assertEqual(ticket["status"], "queued")
        return self.root + "/" + ticket["job_id"], {"Authorization": "Bearer " + ticket["access_token"]}

    def wait(self, path, headers, expected):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            result = self.client.get(path, headers=headers)
            if result.status_code == 200 and result.json()["status"] == expected:
                return result.json()
            time.sleep(.01)
        self.fail(result.text)

    def test_download(self):
        path, headers = self.submit()
        state = self.wait(path, headers, "ready")
        self.assertEqual(state["seed"], 0)
        self.assertNotIn("access_token", state)
        prompt = self.generate.await_args.args[0]
        self.assertIn("Main subject: Café.", prompt)
        self.assertNotIn(PROFILE["business_name"], prompt)
        self.assertNotIn(PROFILE["city"], prompt)
        self.assertIn("No text, logos", prompt)
        self.assertIn("clean unmarked packaging", prompt)
        self.assertIn("invented brand names", prompt)
        self.assertIn("Entire product centered", prompt)
        self.generate.assert_awaited_once_with(prompt, seed=0, prefix="shoppilot_" + UUID(state["job_id"]).hex)
        response = self.client.get(path + "/image", headers=headers)
        self.assertEqual(response.content, PNG + b"fixture")
        self.assertEqual(response.headers["content-type"], "image/png")
        self.assertNotIn("private", response.headers["content-disposition"])

    def test_access_control(self):
        path, headers = self.submit()
        for suffix in ("", "/image"):
            url = path + suffix
            self.assertEqual(self.client.get(url).status_code, 401)
            self.assertEqual(self.client.get(url, headers={"Authorization": "Bearer bad"}).status_code, 404)
            self.assertEqual(self.client.get(self.root + "/" + str(uuid4()) + suffix, headers=headers).status_code, 404)
        self.assertEqual(self.client.get(self.root + "/bad-id/image", headers=headers).status_code, 422)

    def test_no_automatic_approval_or_injected_prompt(self):
        body, editor = self.draft()
        self.assertEqual(self.start(body, {}).status_code, 401)
        self.assertEqual(self.start(body, editor).status_code, 409)
        for changes in ({"prompt": "override"}, {"approved": True}, {"title": "Mismatched copy"},
                        {"seed": -1}, {"seed": True},
                        {"seed": 2**53}, {"text": " "}, {"text": "a\x00b"}):
            self.assertEqual(self.start(body | changes, editor).status_code, 422)
        self.generate.assert_not_awaited()

    def test_owner_draft_and_one_time_use(self):
        body, editor = self.draft()
        grant = self.approve(body, editor)
        second, _ = self.draft()
        self.assertEqual(self.start(second, grant).status_code, 409)
        self.generate.assert_not_awaited()
        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(lambda _: self.start(body, grant).status_code, range(2)))
        self.assertEqual(sorted(codes), [202, 409])

    def test_session_isolation_even_with_leaked_review_and_image_tokens(self):
        settings = Settings(db_path=self.client.app.state.settings.db_path, auth_enabled=True)
        with TestClient(create_app(settings)) as client:
            self.client = client
            self.assertEqual(client.post(self.ads + "/generate", json=self.brief).status_code, 401)
            self.assertEqual(client.post("/api/creative/claimguard/analyze", json={"text": "hello"}).status_code, 401)

            def register(email):
                client.cookies.clear()
                client.post("/api/auth/register", json={"name": "Test", "email": email,
                            "password": "Temp-" + uuid4().hex}).raise_for_status()
                client.put(URL, json=PROFILE).raise_for_status()

            register("first@example.test")
            path, image_headers = self.submit()
            body, editor = self.draft()
            grant = self.approve(body, editor)
            register("other@example.test")
            self.assertEqual(client.post(self.ads + "/approve", json=body, headers=editor).status_code, 409)
            self.assertEqual(self.start(body, grant).status_code, 409)
            self.assertEqual(client.get(path, headers=image_headers).status_code, 404)
            self.assertEqual(client.get(path + "/image", headers=image_headers).status_code, 404)

    def test_tampering_and_expiry(self):
        body, editor = self.draft()
        grant = self.approve(body, editor)
        self.jobs.reviews.entries[UUID(body["ad_id"])].deadline = 0
        self.assertEqual(self.start(body, grant).status_code, 409)
        for change in [dict(title="Changed", text="Changed\n" + body["body"] + "\n" + body["cta"]),
                       dict(brief=self.brief | {"product": "Other"}),
                       dict(brief=self.brief | {"notes": "Discount"})]:
            body, editor = self.draft()
            grant = self.approve(body, editor)
            self.assertEqual(self.start(body | change, grant).status_code, 409)
            self.assertEqual(self.start(body, grant).status_code, 409)
        self.generate.assert_not_awaited()

    def test_automatic_rewrite_revokes_previous_grant_even_when_new_text_is_clear(self):
        body, editor = self.draft()
        old = self.approve(body, editor)
        self.guard.side_effect = lambda text: "claim_detected" if body["cta"] in text else "no_claim_detected"
        replacement = repair_schema(("cta",))(cta="Explore our menu")
        with patch("creative.services.ollama.OllamaChat.generate", return_value=replacement) as model:
            response = self.client.post(self.ads + "/recheck", json=body, headers=editor)
        self.assertEqual(response.status_code, 200, response.text)
        model.assert_called_once()
        checked = response.json()
        self.assertTrue(checked["reformulated"])
        self.assertNotEqual(checked["version"], body["version"])
        self.assertEqual(checked["analysis"]["status"], "no_claim_detected")
        self.assertNotIn("approval_token", checked)
        self.assertEqual(checked["cta"], replacement.cta)
        new = body | {"version": checked["version"], "cta": checked["cta"],
                      "text": body["text"].replace(body["cta"], checked["cta"])}
        self.assertEqual(self.start(body, old).status_code, 409)
        self.assertEqual(self.start(new, old).status_code, 409)
        self.generate.assert_not_awaited()
        self.approve(new, editor)

    def test_edit_recheck_and_old_version(self):
        self.guard.return_value = "claim_detected"
        body, editor = self.draft()
        grant = self.approve(body, editor, evidence=True)
        revision = {k:body[k] for k in ("ad_id", "version")}
        self.client.post(self.ads + "/invalidate", json=revision, headers=editor).raise_for_status()
        self.assertEqual(self.start(body, grant).status_code, 409)
        self.assertEqual(self.client.post(self.ads + "/approve", json=body, headers=editor).status_code, 409)
        edited = body | {"title": "Contact us", "body": "10 MAD", "cta": "Save 50%",
                         "text": "Contact us\n10 MAD\nSave 50%"}
        checked = self.client.post(self.ads + "/recheck", json=edited, headers=editor).json()
        self.assertTrue(checked["analysis"]["human_validation_required"])
        self.assertNotEqual(checked["version"], body["version"])
        self.assertEqual(self.client.post(self.ads + "/approve", json=body, headers=editor).status_code, 409)
        edited["version"] = checked["version"]
        self.generate.assert_not_awaited()
        result = self.start(edited, self.approve(edited, editor, evidence=True)).json()
        self.wait(self.root + "/" + result["job_id"], {"Authorization": "Bearer " + result["access_token"]}, "ready")
        self.assertNotIn("50%", self.generate.await_args.args[0])

    def test_sensitive_requires_separate_evidence_for_each_analysis(self):
        body, editor = self.draft()
        old = self.approve(body, editor)
        edited = body | {"title": "Cure all illness", "body": "50% off", "cta": "Buy now", "text": "Cure all illness\n50% off\nBuy now"}
        for status in ("claim_detected", "uncertain"):
            self.guard.return_value = status
            result = self.client.post(self.ads + "/recheck", json=edited, headers=editor)
            self.assertEqual(result.json()["analysis"]["status"], status)
            self.assertEqual(self.start(body, old).status_code, 409)
            previous = edited["version"]
            edited = edited | {"version": result.json()["version"]}
            for extra in ({}, {"evidence_confirmed_for": True}, {"evidence_confirmed_for": previous},
                          {"human_validation_required": False}):
                response = self.client.post(self.ads + "/approve", json=edited | extra, headers=editor)
                self.assertEqual(response.status_code, 422)
                self.assertNotIn("approval_token", response.json())
            old = self.approve(edited, editor, evidence=True)
            body = edited
        self.generate.assert_not_awaited()

    def test_failed_reanalysis_also_revokes_approval(self):
        self.guard.return_value = "claim_detected"
        body, editor = self.draft()
        old = self.approve(body, editor, evidence=True)
        with patch("creative.services.ad_reviews.analyze_text", side_effect=ClaimGuardUnavailable):
            response = self.client.post(self.ads + "/recheck", json=body, headers=editor)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.start(body, old).status_code, 409)
        self.generate.assert_not_awaited()

    def test_analysis_unavailable(self):
        with patch("creative.services.advertisements.analyze_text", side_effect=ClaimGuardUnavailable):
            body, editor = self.draft()
        self.assertEqual(self.client.post(self.ads + "/approve", json=body, headers=editor).status_code, 409)
        self.generate.assert_not_awaited()

    def test_updated_profile_and_catalogue(self):
        body, editor = self.draft()
        grant = self.approve(body, editor)
        self.client.put(URL, json=PROFILE | {"city": "Rabat"}).raise_for_status()
        self.assertEqual(self.start(body, grant).status_code, 409)
        body, editor = self.draft()
        grant = self.approve(body, editor)
        self.client.put("/api/business/catalogue", json={"rows": [product(A)]}).raise_for_status()
        self.assertEqual(self.start(body, grant).status_code, 409)
        self.generate.assert_not_awaited()

    def test_context_changed_while_queued(self):
        self.client.portal.call(self.jobs.slot.acquire)
        path, headers = self.submit()
        self.wait(path, headers, "queued")
        self.client.put(URL, json=PROFILE | {"description": "new prices"}).raise_for_status()
        self.client.portal.call(self.jobs.slot.release)
        self.assertEqual(self.wait(path, headers, "failed")["error_status"], 409)
        self.generate.assert_not_awaited()

    def test_edit_while_queued(self):
        self.client.portal.call(self.jobs.slot.acquire)
        body, editor = self.draft()
        ticket = self.start(body, self.approve(body, editor)).json()
        revision = {k: body[k] for k in ("ad_id", "version")}
        self.client.post(self.ads + "/invalidate", json=revision, headers=editor).raise_for_status()
        self.client.portal.call(self.jobs.slot.release)
        state = self.wait(self.root + "/" + ticket["job_id"],
                          {"Authorization": "Bearer " + ticket["access_token"]}, "failed")
        self.assertEqual(state["error_status"], 409)
        self.generate.assert_not_awaited()

    def test_nonblocking_and_queue_limit(self):
        async def pending(*args, **kwargs):
            await asyncio.Event().wait()

        self.generate.side_effect = pending
        path, headers = self.submit()
        self.wait(path, headers, "running")
        self.assertEqual(self.client.get(path + "/image", headers=headers).status_code, 409)
        self.assertEqual(self.client.get("/health").status_code, 200)
        for _ in range(self.jobs.max_pending - 1):
            self.wait(*self.submit(), "queued")
        self.generate.assert_awaited_once()
        body, editor = self.draft()
        response = self.start(body, self.approve(body, editor))
        self.assertEqual(response.status_code, 429)

    def test_comfy_errors(self):
        for code in (502, 503, 504):
            self.generate.side_effect = ComfyUIError(code, "ComfyUI failure")
            path, headers = self.submit()
            state = self.wait(path, headers, "failed")
            self.assertEqual(state["error_status"], code)
            self.assertEqual(self.client.get(path + "/image", headers=headers).status_code, code)

    def test_expiry(self):
        self.jobs.retention = .05
        path, headers = self.submit()
        self.wait(path, headers, "ready")
        time.sleep(.1)
        self.assertEqual(self.client.get(path, headers=headers).status_code, 404)

    def test_browser_preflight(self):
        response = self.client.options(self.root + "/" + str(uuid4()), headers={
            "Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        })
        self.assertEqual(response.status_code, 200)
