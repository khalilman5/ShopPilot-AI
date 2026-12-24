# Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
# Repris de feature/chatbot (b8861c0), chatbot/backend/app/services/ollama.py
# Repris tel quel (seul cet en-tête d'attribution est ajouté).
import logging
import os
import time

import httpx2
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError


class FinalAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    answer: str = Field(min_length=1)


class Evidence(BaseModel):
    passage: int
    quote: str


class GroundedAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    evidence: list[Evidence] = Field(max_length=4)
    answer: str = Field(min_length=1)


class OllamaError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class OllamaSettings(BaseModel):
    url: HttpUrl
    model: str = Field(min_length=1)
    timeout: float = Field(gt=0, le=300)
    gpu_layers: int = Field(default=-1, ge=-1)

    @classmethod
    def from_environment(cls):
        try:
            return cls(
                url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
                model=os.getenv("OLLAMA_MODEL", "qwen3:4b").strip(),
                timeout=os.getenv("OLLAMA_TIMEOUT_SECONDS", "240"),
                gpu_layers=os.getenv("OLLAMA_GPU_LAYERS", "-1"),
            )
        except ValidationError as exc:
            raise OllamaError(503, "Check the Ollama URL, model and timeout settings.") from exc


class OllamaChat:
    """Stateless client. Callers supply all context on every request."""

    def __init__(self, settings: OllamaSettings):
        self.settings = settings

    def chat(self, messages: list[dict[str, str]], *, grounded=False) -> str | GroundedAnswer:
        result = self.generate(messages, GroundedAnswer if grounded else FinalAnswer, grounded=grounded)
        return result if grounded else result.answer

    def generate(self, messages, schema: type[BaseModel], *, grounded=False,
                 num_predict: int = 1024) -> BaseModel:
        settings = self.settings
        deadline = time.monotonic() + settings.timeout
        # Use a smaller KV cache for short conversations on consumer machines.
        chars = sum(len(message["content"]) for message in messages)
        window = 4096 if chars <= 5000 else 8192

        def generate(layers: int, timeout: float):
            return httpx2.post(
                f"{str(settings.url).rstrip('/')}/api/chat",
                json={
                    "model": settings.model, "messages": messages, "stream": False,
                    "think": False, "format": schema.model_json_schema(),
                    "options": {"temperature": 0 if grounded else 0.3, "num_ctx": window,
                                "num_predict": num_predict, "num_gpu": layers},
                },
                timeout=httpx2.Timeout(timeout, connect=min(5, timeout)), trust_env=False,
            )

        try:
            response = generate(settings.gpu_layers, settings.timeout)
            if (settings.gpu_layers and response.status_code == 500
                    and "out of memory" in response.text.lower().replace("-", " ")):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise httpx2.ReadTimeout("Model initialization timed out")
                logging.getLogger(__name__).warning("Ollama ran out of GPU memory. Retrying on CPU.")
                response = generate(0, remaining)
        except httpx2.TimeoutException as exc:
            raise OllamaError(504, "Ollama timed out. Retry or ask a shorter question.") from exc
        except httpx2.RequestError as exc:
            raise OllamaError(503, "Cannot reach Ollama. Start Ollama and check its URL.") from exc

        if response.status_code == 404:
            raise OllamaError(503, f"Check the Ollama URL and install the model {settings.model}.")
        if not response.is_success:
            raise OllamaError(502, "Ollama could not process this message. Check its logs and retry.")

        try:
            data = response.json()
        except ValueError as exc:
            raise OllamaError(502, "Ollama returned invalid JSON. Please retry.") from exc
        message = data.get("message") if isinstance(data, dict) else None
        if (not isinstance(message, dict) or message.get("role") != "assistant"
                or data.get("done") is not True or data.get("done_reason") == "length"):
            raise OllamaError(502, "Ollama returned an incomplete answer. Please retry.")
        try:
            result = schema.model_validate_json(message.get("content"))
            content = result.model_dump_json()
        except ValidationError as exc:
            raise OllamaError(502, "Ollama returned no usable answer. Please retry.") from exc
        if "<think>" in content.lower() or "</think>" in content.lower():
            raise OllamaError(502, "Ollama returned no usable answer. Please retry.")
        return result
