"""Phase 1 tests: salesforce_developer track registration, guard, aliases, settings merge, and 200-exam assembly."""

from __future__ import annotations

import json
import logging

from app.database import SessionLocal
from app.models.app_setting import AppSetting
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.models.skill import SkillTaxonomy
from app.models.track_scope import TrackScope
from app.services.llm_client import OllamaError
from app.services.question_selector import prepare_candidate_mcqs
from app.services.resume_parser import extract_known_skills_from_text
from app.services.runtime_settings import seed_runtime_settings
from app.services.track_guard import check_mcq_rules_and_keywords
from app.tracks import get_track, list_tracks, validate_track_topic_quotas


def test_salesforce_track_registered_and_passes_topic_cap_validator():
    tracks = list_tracks()
    keys = [t.key for t in tracks]
    assert "salesforce_developer" in keys
    assert len(keys) == 4
    sf = get_track("salesforce_developer")
    assert sf.title == "Salesforce Developer"
    assert validate_track_topic_quotas(sf) == []


def test_salesforce_selection_page_4_cards_and_settings_merge(client):
    db = SessionLocal()
    try:
        # Remove salesforce_developer from stored aptitude_track_mix & exam_sections_config, then repair
        for key in ("aptitude_track_mix", "exam_sections_config"):
            row = db.query(AppSetting).filter(AppSetting.key == key).first()
            if row:
                data = json.loads(row.value_json)
                data.pop("salesforce_developer", None)
                row.value_json = json.dumps(data)
        db.commit()

        seed_runtime_settings(db)

        mix_row = db.query(AppSetting).filter(AppSetting.key == "aptitude_track_mix").first()
        mix = json.loads(mix_row.value_json)
        assert "salesforce_developer" in mix
        assert abs(sum(mix["salesforce_developer"].values()) - 1.0) < 0.01

        scope = db.query(TrackScope).filter(TrackScope.track == "salesforce_developer").first()
        assert scope is not None
        tax = db.query(SkillTaxonomy).filter(SkillTaxonomy.track == "salesforce_developer").all()
        assert len(tax) == 7

        cand = Candidate(
            full_name="SF Track Picker",
            email="sf.picker@example.com",
            phone="9666666666",
            college="IIT",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            resume_status="READY",
            session_token="tok_sf_picker",
        )
        db.add(cand)
        db.commit()
    finally:
        db.close()

    client.cookies.set("candidate_session", "tok_sf_picker")
    r = client.get("/track")
    assert r.status_code == 200
    assert r.text.count("track-card") >= 4
    assert "Salesforce Developer" in r.text


def test_salesforce_guard_accepts_apex_soql_rejects_pandas_and_aliases():
    db = SessionLocal()
    try:
        good = check_mcq_rules_and_keywords(
            db,
            track="salesforce_developer",
            topic="sf_apex",
            primary_skill="Apex and SOQL",
            question_text="In an Apex trigger, why should you collect Account Ids in a Set before running a SOQL query?",
            options=[
                "To bulkify the SOQL query outside the loop and avoid governor limits",
                "To force SOSL full-text indexing",
                "To bypass field-level security",
                "To convert the trigger to an @wire adapter",
            ],
            correct_index=0,
            difficulty_level=2,
            explanation="Collecting Ids in a Set avoids SOQL inside loops.",
            source_type="bank",
        )
        assert good.passed, f"Expected Apex/SOQL MCQ to pass guard, got: {good.reasons}"

        bad = check_mcq_rules_and_keywords(
            db,
            track="salesforce_developer",
            topic="sf_apex",
            primary_skill="Apex and SOQL",
            question_text="Which pandas DataFrame method drops missing rows?",
            options=["dropna()", "fillna()", "groupby()", "merge()"],
            correct_index=0,
            difficulty_level=1,
            explanation="pandas dropna",
            source_type="bank",
        )
        assert not bad.passed
    finally:
        db.close()

    found = extract_known_skills_from_text(
        "Built Apex triggers, SOQL, SOSL, LWC, Lightning Web Components, Aura, Visualforce, Flow, "
        "SFDX, Salesforce CLI, Trailhead, Platform Developer I, Platform Developer II, Salesforce Administrator, CRM, REST API, Git."
    )
    for expected in (
        "Apex",
        "SOQL",
        "SOSL",
        "LWC",
        "Lightning Web Components",
        "Aura",
        "Visualforce",
        "Flow",
        "SFDX",
        "Salesforce CLI",
        "Trailhead",
        "Platform Developer I",
        "Platform Developer II",
        "Salesforce Administrator",
        "CRM",
        "REST API",
        "Git",
    ):
        assert expected in found, f"Missing Salesforce skill alias: {expected}"


def test_salesforce_200_exams_zero_rebuilding_and_zero_duplicates(client, caplog, monkeypatch):
    monkeypatch.setattr(
        "app.services.llm_client.OllamaClient.embed",
        lambda self, _t: (_ for _ in ()).throw(OllamaError("offline")),
    )
    db = SessionLocal()
    try:
        sf = get_track("salesforce_developer")
        topics = list(sf.scope_defaults["topic_shares"].keys())
        # Seed 8 bank MCQs per topic (72 total) to verify assembly contract before Phase 2 content
        for t in topics:
            for j in range(8):
                db.add(
                    MCQQuestion(
                        track="salesforce_developer",
                        topic=t,
                        difficulty="medium",
                        primary_skill="Apex and SOQL",
                        secondary_skill=t,
                        difficulty_level=2,
                        source_type="bank",
                        section_type="technical_mcq",
                        question_text=f"SF contract Q {t} #{j}",
                        options_json=json.dumps([f"Opt A {j}", f"Opt B {j}", f"Opt C {j}", f"Opt D {j}"]),
                        correct_index=0,
                        explanation=f"Fact for {t}",
                        is_active=True,
                        review_status="approved",
                        guard_status="passed",
                    )
                )
        db.commit()

        caplog.set_level(logging.WARNING)
        for i in range(200):
            cand = Candidate(
                full_name=f"SF Exam {i}",
                email=f"sf.exam.{i}@example.com",
                phone=f"95000{i:05d}",
                college="NIT",
                degree="BTech",
                graduation_year=2026,
                cgpa_or_percentage="8.0",
                consent_given=True,
                track="salesforce_developer",
                resume_status="FALLBACK",
                exam_status="READY",
                is_synthetic=True,
                session_token=f"tok_sf_200_{i}",
            )
            db.add(cand)
            db.commit()
            db.refresh(cand)
            sess = ExamSession(candidate_id=cand.id, mcq_target_count=12)
            db.add(sess)
            db.commit()
            prepare_candidate_mcqs(db, cand)
            assigned = db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cand.id, CandidateMCQ.section_type == "technical_mcq").all()
            assert len(assigned) == 12
            qids = [a.question_id for a in assigned]
            assert len(set(qids)) == 12

        rebuilds = [r for r in caplog.records if "Rebuilding" in r.getMessage()]
        assert not rebuilds, f"Unexpected Rebuilding warnings: {len(rebuilds)}"
    finally:
        db.close()
