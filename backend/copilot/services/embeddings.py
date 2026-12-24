# Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
# Repris de feature/chatbot (b8861c0), chatbot/backend/app/services/embeddings.py
# Repris tel quel (seul cet en-tête d'attribution est ajouté).
import os

import httpx2
import numpy as np
from pydantic import BaseModel, Field, model_validator

from .documents import DocumentError
from .ollama import OllamaSettings


class SearchSettings(BaseModel):
    model: str = Field(default="nomic-embed-text:latest", min_length=1)
    size: int = Field(default=850, ge=250, le=1600)
    overlap: int = Field(default=120, ge=0)
    top_k: int = Field(default=4, ge=1, le=10)
    context: int = Field(default=3000, ge=500, le=5000)
    timeout: float = Field(default=120, gt=0, le=240)
    threshold: float = Field(default=0.48, ge=0, le=1)

    @model_validator(mode="after")
    def check_lengths(self):
        if self.overlap > self.size // 2 or self.size > self.context:
            raise ValueError("Use overlap <= size / 2 and size <= context")
        return self

    @classmethod
    def load(cls):
        return cls(**{key: os.environ["RAG_" + key.upper()] for key in cls.model_fields
                      if "RAG_" + key.upper() in os.environ})


def embed(inputs: list[str], settings: SearchSettings, *, query=False) -> np.ndarray:
    prefix = "search_query: " if query else "search_document: "
    url = str(OllamaSettings.from_environment().url).rstrip("/") + "/api/embed"
    try:
        response = httpx2.post(
            # Leave VRAM available for the larger generation model.
            url, json={"model": settings.model, "input": [prefix + s for s in inputs],
                       "truncate": False, "options": {"num_gpu": 0},
                       "keep_alive": "1m"},
            timeout=httpx2.Timeout(settings.timeout, connect=min(5, settings.timeout)), trust_env=False,
        )
        if not response.is_success:
            raise DocumentError("embeddingUnavailable", 503)
        matrix = np.asarray(response.json()["embeddings"], dtype="float32")
        if (matrix.ndim != 2 or matrix.shape[0] != len(inputs) or not matrix.shape[1]
                or not np.isfinite(matrix).all()):
            raise ValueError
        lengths = np.linalg.norm(matrix, axis=1, keepdims=True)
        if not np.isfinite(lengths).all() or (lengths == 0).any():
            raise ValueError
        return np.ascontiguousarray(matrix / lengths)
    except httpx2.TimeoutException as exc:
        raise DocumentError("embeddingTimeout", 504) from exc
    except httpx2.RequestError as exc:
        raise DocumentError("embeddingUnavailable", 503) from exc
    except (ValueError, TypeError, KeyError) as exc:
        raise DocumentError("badEmbedding", 502) from exc
