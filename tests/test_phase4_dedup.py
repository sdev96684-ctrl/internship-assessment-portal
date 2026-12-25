"""Tests for Phase 4: persistent ChromaDB deduplicator, normalized hash, and bank reuse."""

from app.services.question_selector import EmbeddingDeduplicator, normalized_text_hash


class PersistentMockEmbedder:
    """Deterministic embedder for testing persistent ChromaDB across sessions."""

    def embed(self, text: str) -> list[float]:
        lowered = text.lower()
        if "dictionary" in lowered or "hash map" in lowered:
            return [0.99, 0.14, 0.0]
        return [0.0, 1.0, 0.0]


def test_normalized_text_hash_catches_punctuation_and_case_duplicates(tmp_path):
    """Verify Signal 1 (normalized text hash) catches identical meaning with different casing/punctuation."""
    assert normalized_text_hash("What is a Python dict?") == normalized_text_hash("  what is a python dict! ")

    dedup = EmbeddingDeduplicator(threshold=0.75, client=PersistentMockEmbedder(), persist_dir=tmp_path)
    assert dedup.is_duplicate_and_add("What is a Python dict?") is False
    assert dedup.is_duplicate_and_add("  WHAT IS A PYTHON DICT?! ") is True


def test_persistent_chromadb_indexes_across_sessions_and_allows_bank_reuse(tmp_path):
    """
    Verify PersistentClient retains vectors across instances, detects global duplicates
    when check_global=True, and does not reject a curated bank question_id across sessions.
    """
    embedder = PersistentMockEmbedder()

    # Session 1 indexes a generated question and a bank question (id=10)
    d1 = EmbeddingDeduplicator(threshold=0.75, client=embedder, persist_dir=tmp_path)
    assert d1.is_duplicate_and_add("How does a Python dictionary work?") is False
    assert d1.is_duplicate_and_add("What is a binary tree?", question_id=10) is False

    # Session 2 opens the same persistent directory
    d2 = EmbeddingDeduplicator(threshold=0.75, client=embedder, persist_dir=tmp_path)
    # Global check catches paraphrased duplicate from Session 1
    assert d2.is_duplicate_and_add("Explain hash map lookup in Python", check_global=True) is True
    # Reusing curated bank question_id=10 in Session 2 is allowed
    assert d2.is_duplicate_and_add("What is a binary tree?", question_id=10) is False
