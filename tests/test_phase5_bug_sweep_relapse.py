"""Phase 5 bug-sweep relapse protection (D13): all registered tracks, unique IDs, zero artefacts, and contract invariants."""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

from app.config import get_settings
from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodingProblem
from app.models.exam import ExamSession, TabSwitchEvent
from app.models.skill_report import SkillReport
from app.models.theory import CandidateTheoryAnswer, TheoryQuestion
from app.services.coding_service import seed_coding_bank
from app.services.theory_service import seed_theory_questions
from app.tracks import list_tracks
from tests.conftest import get_csrf_headers

_ID_RE = re.compile(r'(?<![-\w])id="([^"]+)"')
_ARTEFACT_PATTERNS = [
    ("stray_evidence_pct", "evidence%"),
    ("stray_plus_paren", "(+ "),
    ("double_close_pct", ")%)"),
]


def _login_admin(client) -> None:
    settings = get_settings()
    headers = get_csrf_headers(client)
    lr = client.post(
        "/admin/login",
        data={"username": settings.admin_username, "password": settings.admin_password},
        headers=headers,
    )
    assert lr.status_code in (200, 303)


def test_all_registered_tracks_tabs_unique_ids_and_no_artefacts(client) -> None:
    """D13: Every registered track renders all admin tabs cleanly with unique IDs and zero UI artefacts."""
    now = datetime.now(timezone.utc)
    tracks = list_tracks()
    assert len(tracks) >= 4
    cand_ids: list[tuple[str, int]] = []

    with SessionLocal() as db:
        seed_coding_bank(db)
        seed_theory_questions(db)
        prob = db.query(CodingProblem).first()
        tq = db.query(TheoryQuestion).filter(TheoryQuestion.is_scored.is_(True)).first()
        assert prob is not None and tq is not None

        for idx, tr in enumerate(tracks, start=1):
            cand = Candidate(
                full_name=f"Relapse {tr.title}",
                email=f"relapse_{tr.key}@example.com",
                phone=f"99900077{idx:02d}",
                college="Test Univ",
                degree="B.Tech",
                graduation_year=2026,
                cgpa_or_percentage="8.5",
                consent_given=True,
                track=tr.key,
                exam_status="COMPLETED",
                session_token=f"relapse-tok-{tr.key}",
                session_expires_at=now + timedelta(hours=2),
            )
            db.add(cand)
            db.flush()
            db.add(ExamSession(
                candidate_id=cand.id,
                aptitude_started_at=now - timedelta(minutes=30),
                aptitude_submitted_at=now - timedelta(minutes=25),
                aptitude_score=4,
                aptitude_total=5,
                theory_started_at=now - timedelta(minutes=24),
                theory_submitted_at=now - timedelta(minutes=15),
                theory_score=0.8,
                theory_max_score=1.0,
                theory_grading_status="graded",
                mcq_started_at=now - timedelta(minutes=14),
                mcq_submitted_at=now - timedelta(minutes=8),
                mcq_total_score=10,
                mcq_total_questions=12,
                coding_started_at=now - timedelta(minutes=7),
                coding_submitted_at=now - timedelta(minutes=1),
                coding_score_percent=100.0,
            ))
            db.add(CandidateTheoryAnswer(
                candidate_id=cand.id,
                question_id=tq.id,
                order_index=1,
                answer_text="Clear structured explanation.",
                max_score=1.0,
                pass1_score=0.8,
                pass2_score=0.8,
                final_score=0.8,
                status="graded",
            ))
            db.add(CandidateCodingProblem(
                candidate_id=cand.id,
                problem_id=prob.id,
                order_index=1,
                submitted_code="def f(): return 1",
                is_submitted=True,
                hidden_passed=2,
                hidden_total=2,
                score_percent=100.0,
                test_results_json=json.dumps([
                    {"visibility": "sample", "status": "pass", "expected": "1", "actual": "1"},
                    {"visibility": "hidden", "status": "pass", "expected": "", "actual": ""},
                ]),
            ))
            db.add(TabSwitchEvent(
                candidate_id=cand.id,
                round_name="mcq",
                event_type="focus_lost",
                duration_ms=1500,
                occurred_at=now - timedelta(minutes=10),
                details="Focus lost briefly",
            ))
            db.add(SkillReport(
                candidate_id=cand.id,
                track=tr.key,
                report_version="1.0",
                model_name="deterministic-template",
                skill_scores_json=json.dumps([
                    {"skill_name": "Core", "percentage": 80.0, "evidence_count": 3, "assessed": True},
                ]),
                resume_signals_json=json.dumps({}),
                narrative_json=json.dumps({"summary": "Good fundamentals.", "interview_questions": []}),
            ))
            cand_ids.append((tr.key, cand.id))
        db.commit()

    _login_admin(client)
    tabs = ("overview", "scores", "skills", "code", "integrity", "resume", "notes")
    for track_key, cid in cand_ids:
        for tab in tabs:
            resp = client.get(f"/admin/candidates/{cid}/{tab}")
            assert resp.status_code == 200, f"{track_key}/{tab} returned {resp.status_code}"
            html = resp.text

            # Unique HTML element IDs
            ids = _ID_RE.findall(html)
            dups = [k for k, v in Counter(ids).items() if v > 1]
            assert not dups, f"Duplicate IDs on {track_key}/{tab}: {dups}"

            # Zero known wording artefacts
            for name, pat in _ARTEFACT_PATTERNS:
                assert pat not in html, f"Artefact '{name}' ({pat}) found on {track_key}/{tab}"

            if tab == "integrity":
                panel = html[html.index('id="tab-panel-integrity"') :]
                assert "Focus lost" in panel
                assert "Technical MCQ" in panel
            if tab == "code":
                assert "Passed 2 of 2" in html
                assert ">Pass<" in html
                assert ">Fail<" not in html
            if tab == "notes":
                assert 'placeholder="Select 1-5"' in html


def test_id_regex_catches_real_duplicate_and_ignores_data_chart_id() -> None:
    """Guard that tightening _ID_RE to ignore data-chart-id still catches duplicate id attributes."""
    sample_ok = '<canvas id="c1" data-chart-id="c1-data"></canvas><script id="c1-data"></script>'
    ids_ok = _ID_RE.findall(sample_ok)
    assert [k for k, v in Counter(ids_ok).items() if v > 1] == []

    sample_dup = '<div id="dup-id"></div><span id="dup-id"></span>'
    ids_dup = _ID_RE.findall(sample_dup)
    assert [k for k, v in Counter(ids_dup).items() if v > 1] == ["dup-id"]
