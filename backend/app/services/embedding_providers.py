"""Replaceable multilingual embedding providers (Marathi, Hindi, English).

Primary: Gemini `text-embedding-004` (768 dims, reuses GEMINI_API_KEY).
Fallback: OpenAI `text-embedding-3-small`.
"""

from __future__ import annotations

import hashlib
import json
import math
import urllib.error
import urllib.request
from typing import Protocol

from app.core.config import settings


class EmbeddingProviderError(RuntimeError):
    """Raised on embedding API errors, timeouts, or dimension mismatches."""


class EmbeddingProvider(Protocol):
    model: str
    dimensions: int

    def embed(self, text: str) -> list[float]: ...


def compute_content_hash(text: str) -> str:
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if len(vec_a) != len(vec_b) or not vec_a:
        raise ValueError(
            f"Incompatible embedding dimensions: {len(vec_a)} vs {len(vec_b)}."
        )
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    score = dot / (norm_a * norm_b)
    return max(-1.0, min(1.0, float(score)))


class GeminiEmbeddingProvider:
    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        dimensions: int | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else settings.GEMINI_API_KEY
        self.model = model or settings.EMBEDDING_MODEL
        self.dimensions = dimensions or settings.EMBEDDING_DIMENSIONS
        self.timeout_seconds = timeout_seconds or settings.EMBEDDING_TIMEOUT_SECONDS

    def embed(self, text: str) -> list[float]:
        if not self.api_key:
            raise EmbeddingProviderError("GEMINI_API_KEY is not configured.")
        if not text or not text.strip():
            raise EmbeddingProviderError("Cannot embed empty text.")

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:embedContent?key={self.api_key}"
        )
        body = json.dumps(
            {
                "model": f"models/{self.model}",
                "content": {"parts": [{"text": text.strip()}]},
                "outputDimensionality": self.dimensions,
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise EmbeddingProviderError(f"Gemini Embedding HTTP error: {exc.code}.") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise EmbeddingProviderError("Gemini Embedding request failed or timed out.") from exc

        try:
            values = [float(x) for x in data["embedding"]["values"]]
        except (KeyError, TypeError, ValueError) as exc:
            raise EmbeddingProviderError("Malformed embedding response from Gemini.") from exc

        if len(values) != self.dimensions:
            raise EmbeddingProviderError(
                f"Embedding dimension mismatch: expected {self.dimensions}, got {len(values)}."
            )
        return values


class OpenAIEmbeddingProvider:
    def __init__(
        self,
        api_key: str | None = None,
        model: str = "text-embedding-3-small",
        dimensions: int | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else settings.OPENAI_API_KEY
        self.model = model
        self.dimensions = dimensions or settings.EMBEDDING_DIMENSIONS
        self.timeout_seconds = timeout_seconds or settings.EMBEDDING_TIMEOUT_SECONDS

    def embed(self, text: str) -> list[float]:
        if not self.api_key:
            raise EmbeddingProviderError("OPENAI_API_KEY is not configured.")
        if not text or not text.strip():
            raise EmbeddingProviderError("Cannot embed empty text.")

        body = json.dumps(
            {
                "model": self.model,
                "input": text.strip(),
                "dimensions": self.dimensions,
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            "https://api.openai.com/v1/embeddings",
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise EmbeddingProviderError(f"OpenAI Embedding HTTP error: {exc.code}.") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise EmbeddingProviderError("OpenAI Embedding request failed or timed out.") from exc

        try:
            values = [float(x) for x in data["data"][0]["embedding"]]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise EmbeddingProviderError("Malformed embedding response from OpenAI.") from exc

        if len(values) != self.dimensions:
            raise EmbeddingProviderError(
                f"Embedding dimension mismatch: expected {self.dimensions}, got {len(values)}."
            )
        return values


def get_embedding_provider(provider_name: str | None = None) -> EmbeddingProvider:
    choice = (provider_name or settings.EMBEDDING_PROVIDER).strip().lower()
    if choice == "gemini":
        return GeminiEmbeddingProvider()
    if choice == "openai":
        return OpenAIEmbeddingProvider()
    raise EmbeddingProviderError(f"Unsupported EMBEDDING_PROVIDER: {choice!r}")
