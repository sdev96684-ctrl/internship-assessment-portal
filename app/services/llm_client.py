"""Reusable client for calling a local Ollama instance."""

import json
import logging
import re
import threading
from typing import Any

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

_SEM_LOCK = threading.Lock()
_OLLAMA_SEM: threading.BoundedSemaphore | None = None
_OLLAMA_SEM_LIMIT: int = 0


def _get_ollama_semaphore() -> threading.BoundedSemaphore:
    """Return a process-wide semaphore limiting concurrent Ollama requests."""
    global _OLLAMA_SEM, _OLLAMA_SEM_LIMIT
    limit = max(1, int(getattr(get_settings(), "ollama_concurrency_limit", 1) or 1))
    with _SEM_LOCK:
        if _OLLAMA_SEM is None or _OLLAMA_SEM_LIMIT != limit:
            _OLLAMA_SEM = threading.BoundedSemaphore(limit)
            _OLLAMA_SEM_LIMIT = limit
        return _OLLAMA_SEM


class OllamaError(Exception):
    """Raised when Ollama is unreachable or returns an unusable response."""


def _strip_code_fences(raw_text: str) -> str:
    """Remove markdown code fences if a model wraps JSON output in ```json ... ```."""
    cleaned = raw_text.strip()
    fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        return fence_match.group(1).strip()
    return cleaned


class OllamaClient:
    """Synchronous HTTP client for Ollama's /api/generate and /api/embeddings endpoints."""

    def __init__(self, base_url: str | None = None, model: str | None = None, timeout: float = 90.0):
        settings = get_settings()
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self.model = model or settings.ollama_model
        self.embed_model = settings.embedding_model or settings.ollama_embed_model
        self.keep_alive = settings.ollama_keep_alive
        self.timeout = timeout

    def generate_text(
        self,
        prompt: str,
        system: str | None = None,
        json_mode: bool = False,
        response_format: str | dict[str, Any] | None = None,
        temperature: float = 0.1,
    ) -> str:
        """Send a generation request to Ollama and return the raw text response."""
        payload: dict[str, Any] = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "keep_alive": self.keep_alive,
            "options": {"temperature": float(temperature)},
        }
        if system:
            payload["system"] = system
        if response_format is not None:
            payload["format"] = response_format
        elif json_mode:
            payload["format"] = "json"

        url = f"{self.base_url}/api/generate"
        sem = _get_ollama_semaphore()
        try:
            with sem:
                with httpx.Client(timeout=self.timeout) as client:
                    response = client.post(url, json=payload)
                    response.raise_for_status()
        except httpx.HTTPError as exc:
            raise OllamaError(f"Failed to reach Ollama at {url}: {exc}") from exc

        data = response.json()
        text = data.get("response", "")
        if not isinstance(text, str) or not text.strip():
            raise OllamaError("Ollama returned an empty response.")
        return text.strip()

    def generate_json(
        self,
        prompt: str,
        system: str | None = None,
        response_format: str | dict[str, Any] | None = None,
        temperature: float = 0.1,
    ) -> dict[str, Any]:
        """Request JSON output from Ollama and parse it into a Python dictionary."""
        raw = self.generate_text(
            prompt=prompt,
            system=system,
            json_mode=True,
            response_format=response_format,
            temperature=temperature,
        )
        cleaned = _strip_code_fences(raw)
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise OllamaError(f"Ollama returned invalid JSON: {exc}") from exc

        if not isinstance(parsed, dict):
            raise OllamaError("Expected a JSON object from Ollama.")
        return parsed

    def embed(self, text: str) -> list[float]:
        """Compute an embedding vector using Ollama's /api/embeddings endpoint."""
        url = f"{self.base_url}/api/embeddings"
        payload = {"model": self.embed_model, "prompt": text, "keep_alive": self.keep_alive}
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(url, json=payload)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise OllamaError(f"Failed to fetch embedding from Ollama at {url}: {exc}") from exc

        data = response.json()
        embedding = data.get("embedding")
        if not isinstance(embedding, list) or not embedding:
            raise OllamaError("Ollama returned an empty embedding vector.")
        return [float(v) for v in embedding]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Compute embeddings for multiple texts in ONE batched Ollama /api/embed call."""
        if not texts:
            return []
        url = f"{self.base_url}/api/embed"
        payload = {"model": self.embed_model, "input": texts, "keep_alive": self.keep_alive}
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(url, json=payload)
                if response.status_code == 404:
                    return [self.embed(t) for t in texts]
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise OllamaError(f"Failed to fetch batch embeddings from Ollama at {url}: {exc}") from exc

        data = response.json()
        embeddings = data.get("embeddings")
        if not isinstance(embeddings, list) or len(embeddings) != len(texts):
            raise OllamaError("Ollama returned invalid batch embeddings.")
        return [[float(v) for v in vec] for vec in embeddings]

    def warmup(self) -> None:
        """Non-blocking startup warmup to load generation & embedding models into Ollama memory."""
        try:
            with httpx.Client(timeout=15.0) as client:
                client.post(
                    f"{self.base_url}/api/generate",
                    json={"model": self.model, "prompt": "", "keep_alive": self.keep_alive},
                )
                client.post(
                    f"{self.base_url}/api/embeddings",
                    json={"model": self.embed_model, "prompt": "warmup", "keep_alive": self.keep_alive},
                )
        except Exception:
            pass
