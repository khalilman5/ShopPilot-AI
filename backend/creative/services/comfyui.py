"""Asynchronous client for the local ShopPilot RealVisXL workflow."""
import asyncio
import json
import math
import re
import secrets
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

import httpx2


BASE_URL = "http://127.0.0.1:8188"
WORKFLOW = Path(__file__).resolve().parents[1] / "workflow.json"
PNG = b"\x89PNG\r\n\x1a\n"


class ComfyUIError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


@dataclass(frozen=True)
class GeneratedImage:
    prompt_id: str
    seed: int
    filename: str
    content: bytes


def build_workflow(prompt: str, seed: int | None = None, prefix: str | None = None) -> dict:
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("A non-empty image prompt is required.")
    if seed is None:
        seed = secrets.randbits(53)
    if type(seed) is not int or not 0 <= seed < 2**64:
        raise ValueError("Seed must be an unsigned 64-bit integer.")
    if prefix is None:
        prefix = f"shoppilot_{uuid4().hex}"
    if not isinstance(prefix, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", prefix):
        raise ValueError("Invalid output filename prefix.")

    # Parse a fresh graph per request, including concurrent calls.
    try:
        graph = json.loads(WORKFLOW.read_text(encoding="utf-8-sig"))
        for key, kind, field, value in (
            ("2", "CLIPTextEncode", "text", prompt.strip()),
            ("5", "KSampler", "seed", seed),
            ("7", "SaveImageAdvanced", "filename_prefix", prefix),
        ):
            node = graph[key]
            if node["class_type"] != kind or field not in node["inputs"]:
                raise ValueError
            node["inputs"][field] = value
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise ComfyUIError(500, "Missing or incompatible RealVisXL workflow.") from exc
    return graph


def _check(response: httpx2.Response):
    if not response.is_success:
        raise ComfyUIError(502, f"ComfyUI returned HTTP {response.status_code}.")


def _json(response: httpx2.Response) -> dict:
    _check(response)
    try:
        data = response.json()
    except ValueError as exc:
        raise ComfyUIError(502, "Invalid JSON from ComfyUI.") from exc
    if not isinstance(data, dict):
        raise ComfyUIError(502, "Unexpected response from ComfyUI.")
    return data


def _output(record: dict) -> dict:
    try:
        status = record["status"]
        if status["status_str"] != "success" or status["completed"] is not True:
            raise ComfyUIError(502, "ComfyUI did not complete the workflow.")
        image = record["outputs"]["7"]["images"][0]
        if image["type"] != "output":
            raise ValueError
        filename = image["filename"]
        folder = image.get("subfolder", "")
        if not re.fullmatch(r"[\w .-]+\.png", filename):
            raise ValueError
        if folder != "" and not re.fullmatch(r"[\w-]+(?:/[\w-]+)*", folder):
            raise ValueError
        return {"filename": filename, "subfolder": folder, "type": "output"}
    except (KeyError, IndexError, TypeError, AttributeError, ValueError) as exc:
        raise ComfyUIError(502, "Missing or invalid ComfyUI image output.") from exc


class ComfyUIClient:
    def __init__(self, *, timeout: float = 300, poll_interval: float = 1, transport=None):
        if not all(math.isfinite(n) and n > 0 for n in (timeout, poll_interval)):
            raise ValueError("Timeout and polling interval must be positive.")
        self.timeout = timeout
        self.poll_interval = poll_interval
        self.transport = transport

    async def generate(self, prompt: str, *, seed: int | None = None,
                       prefix: str | None = None) -> GeneratedImage:
        graph = build_workflow(prompt, seed, prefix)
        try:
            async with asyncio.timeout(self.timeout), httpx2.AsyncClient(
                base_url=BASE_URL, transport=self.transport, trust_env=False,
                timeout=httpx2.Timeout(min(30, self.timeout), connect=min(5, self.timeout)),
            ) as client:
                # Never retry a POST: the job may already be queued.
                job = _json(await client.post("/prompt", json={"prompt": graph}))
                prompt_id = job.get("prompt_id")
                if job.get("error") or job.get("node_errors") or not isinstance(prompt_id, str):
                    raise ComfyUIError(502, "ComfyUI rejected the workflow.")
                try:
                    if str(UUID(prompt_id)) != prompt_id:
                        raise ValueError
                except ValueError as exc:
                    raise ComfyUIError(502, "Invalid ComfyUI prompt ID.") from exc

                while True:
                    history = _json(await client.get(f"/history/{prompt_id}"))
                    if prompt_id in history:
                        image = _output(history[prompt_id])
                        break
                    await asyncio.sleep(self.poll_interval)

                response = await client.get("/view", params=image)
                _check(response)
                if not response.content.startswith(PNG):
                    raise ComfyUIError(502, "Expected a PNG image from ComfyUI.")
                return GeneratedImage(prompt_id, graph["5"]["inputs"]["seed"],
                                      image["filename"], response.content)
        except (TimeoutError, httpx2.TimeoutException) as exc:
            raise ComfyUIError(504, "ComfyUI timed out. The job may still be running.") from exc
        except httpx2.RequestError as exc:
            raise ComfyUIError(503, "Cannot reach local ComfyUI.") from exc
