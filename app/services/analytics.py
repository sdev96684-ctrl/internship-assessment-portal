"""Cohort, funnel, score distribution, and question quality analytics."""

import json
from typing import Any

from sqlalchemy.orm import Session

from app.labels import get_track_label
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.models.mcq import MCQQuestion
from app.services.section_service import compute_weighted_total, round_half_up
from app.services.skill_gap import compute_cohort_skill_averages
from app.tracks import list_tracks


def _bucket_label(pct: float) -> str:
    if pct < 25.0:
        return "0-25%"
    if pct < 50.0:
        return "25-50%"
    if pct < 75.0:
        return "50-75%"
    return "75-100%"


def compute_portal_analytics(db: Session) -> dict[str, Any]:
    """Compute candidate funnel, score distributions, flagged questions, pipeline health, and cohort skills."""
    candidates = db.query(Candidate).filter(Candidate.is_synthetic.is_(False)).all()
    cand_by_id = {c.id: c for c in candidates}
    real_ids = set(cand_by_id.keys())
    sessions = [s for s in db.query(ExamSession).all() if s.candidate_id in real_ids]
    sess_by_cid = {s.candidate_id: s for s in sessions}

    funnel = {
        "registered": len(candidates),
        "resume_uploaded": sum(1 for c in candidates if c.resume_status != "PENDING"),
        "exam_started": sum(
            1
            for c in candidates
            if c.exam_status
            in (
                "APTITUDE_IN_PROGRESS",
                "THEORY_IN_PROGRESS",
                "MCQ_IN_PROGRESS",
                "CODING_READY",
                "CODING_IN_PROGRESS",
                "COMPLETED",
            )
        ),
        "completed": sum(1 for c in candidates if c.exam_status == "COMPLETED"),
        "shortlisted": sum(1 for c in candidates if c.admin_status == "SHORTLISTED"),
    }

    mcq_dist = {"0-25%": 0, "25-50%": 0, "50-75%": 0, "75-100%": 0}
    coding_dist = {"0-25%": 0, "25-50%": 0, "50-75%": 0, "75-100%": 0}
    score_dist_by_track: dict[str, dict[str, int]] = {}
    sec_acc_by_track: dict[str, dict[str, list[float]]] = {}
    for tr in list_tracks():
        lbl = get_track_label(tr.key)
        score_dist_by_track[lbl] = {"0-25%": 0, "25-50%": 0, "50-75%": 0, "75-100%": 0}
        sec_acc_by_track[lbl] = {"aptitude": [], "theory": [], "technical_mcq": [], "coding": []}

    weighted_vals: list[float] = []
    for c in candidates:
        s = sess_by_cid.get(c.id)
        if not s:
            continue
        if s.mcq_submitted_at is not None and s.mcq_total_questions > 0:
            pct = 100.0 * s.mcq_total_score / s.mcq_total_questions
            mcq_dist[_bucket_label(pct)] += 1
        if s.coding_submitted_at is not None:
            coding_dist[_bucket_label(s.coding_score_percent)] += 1
        if c.exam_status == "COMPLETED":
            wt = compute_weighted_total(db, s)
            w_tot = float(wt["weighted_total"])
            weighted_vals.append(w_tot)
            tr_lbl = get_track_label(c.track)
            if tr_lbl not in score_dist_by_track:
                score_dist_by_track[tr_lbl] = {"0-25%": 0, "25-50%": 0, "50-75%": 0, "75-100%": 0}
                sec_acc_by_track[tr_lbl] = {"aptitude": [], "theory": [], "technical_mcq": [], "coding": []}
            score_dist_by_track[tr_lbl][_bucket_label(w_tot)] += 1
            sec_acc_by_track[tr_lbl]["aptitude"].append(float(wt["aptitude_pct"]))
            sec_acc_by_track[tr_lbl]["theory"].append(float(wt["theory_pct"]))
            sec_acc_by_track[tr_lbl]["technical_mcq"].append(float(wt["technical_mcq_pct"]))
            sec_acc_by_track[tr_lbl]["coding"].append(float(wt["coding_pct"]))

    section_averages_by_track: dict[str, dict[str, float]] = {}
    for tr_lbl, buckets in sec_acc_by_track.items():
        section_averages_by_track[tr_lbl] = {
            k: round_half_up(sum(vals) / len(vals), 1) if vals else 0.0
            for k, vals in buckets.items()
        }

    flagged_questions = (
        db.query(MCQQuestion)
        .filter(MCQQuestion.quality_flag.is_not(None))
        .order_by(MCQQuestion.id.desc())
        .limit(20)
        .all()
    )

    served_mcqs = db.query(MCQQuestion).filter(MCQQuestion.times_served > 0).all()
    q_stats = []
    for q in served_mcqs:
        acc = round_half_up(100.0 * (q.times_correct or 0) / q.times_served, 1)
        q_stats.append(
            {
                "id": q.id,
                "track_label": get_track_label(q.track),
                "topic": q.topic,
                "question_text": q.question_text[:90] + ("..." if len(q.question_text) > 90 else ""),
                "times_served": q.times_served,
                "accuracy_pct": acc,
            }
        )
    hardest_questions = sorted(q_stats, key=lambda x: (x["accuracy_pct"], -x["times_served"]))[:5]
    easiest_questions = sorted(q_stats, key=lambda x: (-x["accuracy_pct"], -x["times_served"]))[:5]

    total_gen = 0
    success_gen = 0
    partial_gen = 0
    failed_gen = 0
    gen_durations: list[float] = []
    for c in candidates:
        if not c.mcq_generation_report_json:
            continue
        try:
            rep = json.loads(c.mcq_generation_report_json)
        except Exception:
            continue
        total_gen += 1
        st = str(rep.get("status", "")).upper()
        accepted = int(rep.get("accepted", 0) or 0)
        if st in ("OK", "DONE") or accepted >= 3:
            success_gen += 1
        elif st == "FAILED" or (accepted == 0 and st != "RUNNING"):
            failed_gen += 1
        else:
            partial_gen += 1
        if rep.get("duration_seconds") is not None:
            try:
                gen_durations.append(float(rep["duration_seconds"]))
            except (TypeError, ValueError):
                pass

    pipeline_health = {
        "total_runs": total_gen,
        "success_count": success_gen,
        "partial_count": partial_gen,
        "failed_count": failed_gen,
        "success_rate_pct": round_half_up(100.0 * success_gen / total_gen, 1) if total_gen else 0.0,
        "avg_duration_s": round_half_up(sum(gen_durations) / len(gen_durations), 1) if gen_durations else 0.0,
    }

    kpis = {
        "total_candidates": funnel["registered"],
        "completed": funnel["completed"],
        "shortlisted": funnel["shortlisted"],
        "completion_rate_pct": round_half_up(100.0 * funnel["completed"] / funnel["registered"], 1)
        if funnel["registered"]
        else 0.0,
        "avg_weighted_score": round_half_up(sum(weighted_vals) / len(weighted_vals), 1) if weighted_vals else 0.0,
    }

    return {
        "kpis": kpis,
        "funnel": funnel,
        "mcq_distribution": mcq_dist,
        "coding_distribution": coding_dist,
        "score_distribution_by_track": score_dist_by_track,
        "section_averages_by_track": section_averages_by_track,
        "hardest_questions": hardest_questions,
        "easiest_questions": easiest_questions,
        "pipeline_health": pipeline_health,
        "flagged_questions": flagged_questions,
        "cohort_skills": compute_cohort_skill_averages(db),
    }
