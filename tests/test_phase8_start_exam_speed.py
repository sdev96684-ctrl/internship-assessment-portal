"""Regression tests for Phase 8: 1.5 (Start Exam speed, embedding cache, keep_alive, stage progress)."""

import time
import uuid

from app.config import get_settings
from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.services.llm_client import OllamaClient
from app.services.question_selector import EmbeddingDeduplicator
from tests.conftest import get_csrf_headers


def test_chromadb_cache_avoids_reembedding_bank_questions(monkeypatch, tmp_path):
    """Cached bank MCQ embeddings in ChromaDB must not trigger repeated OllamaClient.embed() calls."""
    embed_calls = 0

    def fake_embed(self, text: str):
        nonlocal embed_calls
        embed_calls += 1
        return [0.1, 0.2, 0.3, 0.4]

    monkeypatch.setattr(OllamaClient, "embed", fake_embed)

    dedup1 = EmbeddingDeduplicator(threshold=0.85, persist_dir=tmp_path / "chroma")
    assert dedup1.is_duplicate_and_add("What is a Python tuple?", question_id=101) is False
    assert embed_calls == 1

    # Second exam session using same persistent dir must hit cache (0 new embed calls)
    dedup2 = EmbeddingDeduplicator(threshold=0.85, persist_dir=tmp_path / "chroma")
    assert dedup2.is_duplicate_and_add("What is a Python tuple?", question_id=101) is False
    assert embed_calls == 1


def test_ollama_client_sends_keep_alive(monkeypatch):
    """OllamaClient sends keep_alive in both /api/generate and /api/embeddings payloads."""
    captured = []

    class FakeResp:
        def __init__(self, data):
            self._data = data

        def raise_for_status(self):
            return None

        def json(self):
            return self._data

    class FakeClient:
        def __init__(self, timeout=90.0):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json):
            captured.append((url, json))
            if url.endswith("/api/embeddings"):
                return FakeResp({"embedding": [0.5, 0.5]})
            return FakeResp({"response": '{"ok": true}'})

    monkeypatch.setattr("app.services.llm_client.httpx.Client", FakeClient)
    cli = OllamaClient()
    cli.generate_json("hello")
    cli.embed("hello")

    assert len(captured) == 2
    assert captured[0][1]["keep_alive"] == get_settings().ollama_keep_alive
    assert captured[1][1]["keep_alive"] == get_settings().ollama_keep_alive


def test_candidate_status_stage_labels_and_start_exam_under_budget(client):
    """Status API reports stage_label/progress_percent and Start Exam renders first question in <2s."""
    db = SessionLocal()
    try:
        token = uuid.uuid4().hex
        cand = Candidate(
            full_name="Speed Tester",
            email=f"speed_{uuid.uuid4().hex[:8]}@example.com",
            phone="9876543210",
            college="Test College",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.8",
            track="python",
            resume_status="PARSING",
            exam_status="PENDING",
            consent_given=True,
            session_token=token,
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)

        client.cookies.set("candidate_session", token)
        st1 = client.get("/api/candidate/status").json()
        assert st1["stage_label"] == "Analysing resume..."
        assert st1["progress_percent"] == 35

        cand.resume_status = "READY"
        cand.exam_status = "GENERATING"
        db.commit()
        st2 = client.get("/api/candidate/status").json()
        assert st2["stage_label"] == "Preparing questions..."
        assert st2["progress_percent"] == 75

        mcqs = db.query(MCQQuestion).filter(MCQQuestion.track == "python", MCQQuestion.is_active.is_(True)).limit(10).all()
        for idx, q in enumerate(mcqs, start=1):
            db.add(
                CandidateMCQ(
                    candidate_id=cand.id,
                    question_id=q.id,
                    order_index=idx,
                    shuffled_options_json=q.options_json,
                    correct_index=q.correct_index,
                    source_type="bank",
                )
            )
        cand.exam_status = "READY"
        db.commit()

        st3 = client.get("/api/candidate/status").json()
        assert st3["progress_percent"] == 100

        csrf = get_csrf_headers(client)
        t0 = time.perf_counter()
        r_start = client.post("/exam/mcq/start", headers=csrf, follow_redirects=False)
        assert r_start.status_code == 303
        r_page = client.get("/exam/mcq")
        assert r_page.status_code == 200
        r_state = client.get("/api/mcq/state")
        assert r_state.status_code == 200
        elapsed = time.perf_counter() - t0

        assert len(r_state.json()["questions"]) >= 1
        assert elapsed < get_settings().start_exam_budget_seconds, f"Start Exam took {elapsed:.3f}s"
    finally:
        db.close()
