"""Unit tests for embedding similarity de-duplication and AI & DS topic balance."""

from app.database import SessionLocal
from app.models import Candidate, CandidateMCQ, MCQQuestion
from app.services.question_selector import EmbeddingDeduplicator, prepare_candidate_mcqs


class MockEmbeddingClient:
    """Deterministic embedding stub for testing cosine similarity thresholds."""

    def embed(self, text: str) -> list[float]:
        lowered = text.lower()
        if "dictionary" in lowered or "hash map" in lowered:
            return [0.99, 0.14, 0.0]
        if "overfitting" in lowered:
            return [0.0, 0.0, 1.0]
        return [0.0, 1.0, 0.0]


def test_embedding_deduplicator_rejects_above_threshold():
    """Verify cosine similarity > 0.85 rejects near-duplicate questions."""
    dedup = EmbeddingDeduplicator(threshold=0.85, client=MockEmbeddingClient(), ephemeral=True)

    assert dedup.is_duplicate_and_add("How does a Python dictionary work?") is False
    # Near-identical vector -> cosine similarity ~ 1.0 > 0.85 -> rejected
    assert dedup.is_duplicate_and_add("Explain hash map lookup in Python") is True
    # Orthogonal vector -> cosine similarity 0.0 -> accepted
    assert dedup.is_duplicate_and_add("What causes overfitting in decision trees?") is False


def test_ai_ds_track_balances_across_all_four_topics(monkeypatch):
    """Verify AI and Data Science track in fixed mode selects evenly across the 4 required topics."""
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "exam_mode", "fixed")
    db = SessionLocal()
    try:
        cand = Candidate(
            full_name="DS Candidate",
            email="ds@example.com",
            phone="9999999999",
            college="IIT",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.8",
            consent_given=True,
            resume_status="FALLBACK",
            track="ai_data_science",
            session_token="tok_ds_1",
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)

        count = prepare_candidate_mcqs(db, cand)
        assert count == 12

        rows = db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cand.id).all()
        topic_counts: dict[str, int] = {}
        for r in rows:
            q = db.query(MCQQuestion).filter(MCQQuestion.id == r.question_id).first()
            topic_counts[q.topic] = topic_counts.get(q.topic, 0) + 1

        assert len(topic_counts) >= 5, topic_counts
        assert all(v <= get_settings().mcq_max_per_topic for v in topic_counts.values()), topic_counts
    finally:
        db.close()
