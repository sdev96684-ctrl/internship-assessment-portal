"""Trusted technical documentation reference store for grounding MCQ verification."""

import json
import logging
from pathlib import Path
from typing import Any

import chromadb

from app.config import BASE_DIR, get_settings
from app.services.llm_client import OllamaClient, OllamaError

logger = logging.getLogger(__name__)


def _load_reference_docs(ref_path: Path | None = None) -> list[dict[str, str]]:
    """Load curated technical reference snippets from JSON."""
    path = ref_path or (BASE_DIR / "data" / "tech_references.json")
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def retrieve_reference_snippets(
    query_text: str,
    top_k: int = 2,
    client: OllamaClient | None = None,
    persist_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """
    Retrieve top_k trusted documentation snippets relevant to `query_text`
    using ChromaDB + nomic-embed-text, with keyword-overlap fallback if offline.
    """
    docs = _load_reference_docs()
    if not docs:
        return []

    settings = get_settings()
    llm = client or OllamaClient()

    try:
        q_vec = llm.embed(query_text)
        target_dir = persist_dir or settings.resolved_chroma_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        chroma_client = chromadb.PersistentClient(path=str(target_dir))
        collection = chroma_client.get_or_create_collection(
            name="tech_references",
            metadata={"hnsw:space": "cosine"},
        )
        if collection.count() < len(docs):
            for d in docs:
                vec = llm.embed(d["text"])
                collection.upsert(
                    ids=[d["id"]],
                    embeddings=[vec],
                    documents=[d["text"]],
                    metadatas=[{"topic": d["topic"]}],
                )

        res = collection.query(query_embeddings=[q_vec], n_results=min(top_k, len(docs)))
        snippets: list[dict[str, Any]] = []
        for doc_text, meta in zip(res.get("documents", [[]])[0], res.get("metadatas", [[]])[0]):
            snippets.append({"topic": (meta or {}).get("topic", ""), "text": doc_text})
        return snippets
    except OllamaError:
        # Keyword-overlap fallback when Ollama is offline
        q_tokens = set(query_text.lower().split())
        scored = []
        for d in docs:
            d_tokens = set(d["text"].lower().split())
            overlap = len(q_tokens & d_tokens)
            scored.append((overlap, d))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [{"topic": d["topic"], "text": d["text"]} for score, d in scored[:top_k] if score > 0]
