"""Candidate list querying, filtering, sorting, pagination, and CSV export.

Reuses CandidateListRowView and compute_weighted_total so /admin/candidates,
/admin filtered views, and /admin/export.csv reconcile 100%.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_
from sqlalchemy.orm import Session, load_only

from app.config import get_settings
from app.models.candidate import Candidate
from app.models.exam import ExamSession, TabSwitchEvent
from app.models.skill_report import SkillReport
from app.models.theory import CandidateTheoryAnswer
from app.services.admin_view import CandidateListRowView, build_candidate_list_row_view
from app.services.integrity import SIGNAL_WEIGHTS
from app.services.runtime_settings import get_all_runtime_settings, get_runtime_setting


def _sanitize_csv_cell(value: object) -> str:
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def _compute_batch_integrity(
    db: Session,
    candidate_ids: list[int],
    *,
    filter_cids: list[int] | None = None,
) -> dict[int, tuple[str, int, float]]:
    """Compute (integrity_level, count, score) per candidate in one query."""
    if not candidate_ids:
        return {}
    settings = get_settings()
    rt = get_all_runtime_settings(db)
    short_ms = int(rt.get("focus_short_loss_ms", settings.focus_short_loss_ms))
    short_w = float(rt.get("integrity_short_loss_weight", 0.25))
    long_ms = int(rt.get("focus_long_loss_ms", 5000))
    long_w = float(rt.get("integrity_long_loss_weight", 2.0))
    low_max = float(rt.get("integrity_low_max", 4.0))
    mod_max = float(rt.get("integrity_moderate_max", 10.0))
    fch_single_w = float(rt.get("fast_hard_single_weight", 0.5))
    fch_repeat_w = float(rt.get("fast_hard_repeat_weight", 3.0))
    fch_repeat_min = int(rt.get("fast_hard_repeat_min_count", 3))

    ev_q = db.query(TabSwitchEvent)
    if filter_cids is not None:
        ev_q = ev_q.filter(TabSwitchEvent.candidate_id.in_(filter_cids))
    events = ev_q.all()
    by_cid: dict[int, list[TabSwitchEvent]] = {}
    for ev in events:
        if getattr(ev, "is_suppressed", False):
            continue
        by_cid.setdefault(ev.candidate_id, []).append(ev)

    result: dict[int, tuple[str, int, float]] = {}
    for cid, evs in by_cid.items():
        fch_count = sum(1 for e in evs if e.event_type == "fast_correct_hard")
        fch_w = fch_repeat_w if fch_count >= fch_repeat_min else fch_single_w
        score = 0.0
        for e in evs:
            if e.event_type == "fast_correct_hard":
                score += fch_w
            elif e.event_type == "focus_lost":
                dur = e.duration_ms
                if dur is not None and dur < short_ms:
                    score += short_w
                elif dur is not None and dur >= long_ms:
                    score += long_w
                else:
                    score += 1.0
            else:
                score += float(SIGNAL_WEIGHTS.get(e.event_type, 1.0))
        score_r = round(score, 2)
        if score_r <= low_max:
            level = "Low"
        elif score_r <= mod_max:
            level = "Moderate"
        else:
            level = "High Review Needed"
        result[cid] = (level, len(evs), score_r)
    return result


def _parse_date_bounds(date_from: str, date_to: str, display_tz: str) -> tuple[datetime | None, datetime | None]:
    try:
        tz = ZoneInfo(display_tz)
    except Exception:
        tz = timezone.utc
    start_dt: datetime | None = None
    end_dt: datetime | None = None
    if date_from.strip():
        try:
            d = datetime.strptime(date_from.strip(), "%Y-%m-%d").date()
            start_dt = datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=tz).astimezone(timezone.utc)
        except ValueError:
            pass
    if date_to.strip():
        try:
            d = datetime.strptime(date_to.strip(), "%Y-%m-%d").date()
            end_dt = datetime(d.year, d.month, d.day, 23, 59, 59, 999999, tzinfo=tz).astimezone(timezone.utc)
        except ValueError:
            pass
    return start_dt, end_dt


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def query_candidate_rows(
    db: Session,
    *,
    track: str = "",
    exam_status: str = "",
    admin_status: str = "",
    q: str = "",
    min_score: str = "",
    max_score: str = "",
    skill: str = "",
    min_skill_pct: str = "",
    integrity_level: str = "",
    needs_review: bool = False,
    quick_chip: str = "",
    date_from: str = "",
    date_to: str = "",
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    show_synthetic: bool = False,
    candidate_ids_filter: list[int] | None = None,
    page: int | None = None,
    page_size: int | None = None,
) -> dict[str, Any]:
    """Query, filter, and sort candidates with single-source row view models and chip counts."""
    settings = get_settings()
    display_tz = str(get_runtime_setting(db, "display_timezone", settings.display_timezone) or settings.display_timezone)

    base_q = db.query(Candidate)
    if not show_synthetic:
        base_q = base_q.filter(Candidate.is_synthetic.is_(False))
    if candidate_ids_filter:
        base_q = base_q.filter(Candidate.id.in_(candidate_ids_filter))
    if track:
        base_q = base_q.filter(Candidate.track == track)
    if exam_status:
        base_q = base_q.filter(Candidate.exam_status == exam_status)
    if admin_status:
        base_q = base_q.filter(Candidate.admin_status == admin_status)
    if q.strip():
        term = f"%{q.strip()}%"
        base_q = base_q.filter(
            or_(
                Candidate.full_name.ilike(term),
                Candidate.email.ilike(term),
                Candidate.phone.ilike(term),
                Candidate.college.ilike(term),
            )
        )

    can_sql_paginate = (
        page is not None
        and page_size is not None
        and page_size > 0
        and not any(
            [
                skill.strip(),
                min_score.strip(),
                max_score.strip(),
                integrity_level,
                needs_review,
                quick_chip == "needs_review",
                date_from.strip(),
                date_to.strip(),
                sort_by in ("overall_score", "mcq_score", "coding_score", "integrity_score", "completed_at"),
            ]
        )
    )
    if can_sql_paginate:
        from sqlalchemy import case
        from app.services.section_service import get_section_weights

        settings_rt = get_all_runtime_settings(db)
        mod_max = float(settings_rt.get("integrity_moderate_max", 10.0))
        weights = get_section_weights(db)

        agg = base_q.with_entities(
            func.count(Candidate.id),
            func.sum(case((Candidate.exam_status == "COMPLETED", 1), else_=0)),
            func.sum(case((Candidate.admin_status == "SHORTLISTED", 1), else_=0)),
            func.sum(case((Candidate.admin_status == "ON_HOLD", 1), else_=0)),
            func.sum(case((Candidate.admin_status == "REJECTED", 1), else_=0)),
        ).first()
        nr_prov = (
            base_q.join(ExamSession, ExamSession.candidate_id == Candidate.id)
            .filter(ExamSession.theory_grading_status != "graded")
            .with_entities(func.count(Candidate.id))
            .scalar()
            or 0
        )
        chip_counts = {
            "all": int(agg[0] or 0),
            "completed": int(agg[1] or 0),
            "needs_review": int(nr_prov),
            "shortlisted": int(agg[2] or 0),
            "on_hold": int(agg[3] or 0),
            "rejected": int(agg[4] or 0),
        }

        filtered_q = base_q
        if quick_chip == "completed":
            filtered_q = filtered_q.filter(Candidate.exam_status == "COMPLETED")
        elif quick_chip == "shortlisted":
            filtered_q = filtered_q.filter(Candidate.admin_status == "SHORTLISTED")
        elif quick_chip == "on_hold":
            filtered_q = filtered_q.filter(Candidate.admin_status == "ON_HOLD")
        elif quick_chip == "rejected":
            filtered_q = filtered_q.filter(Candidate.admin_status == "REJECTED")

        total_count = filtered_q.count()
        total_pages = max(1, (total_count + page_size - 1) // page_size)
        cur_page = max(1, min(page, total_pages))
        start_idx = (cur_page - 1) * page_size

        order_col = Candidate.full_name if sort_by == "full_name" else Candidate.created_at
        order_expr = order_col.asc() if sort_dir == "asc" else order_col.desc()
        page_cands = filtered_q.order_by(order_expr, Candidate.id.desc()).offset(start_idx).limit(page_size).all()
        page_cids = [c.id for c in page_cands]

        sess_map = (
            {s.candidate_id: s for s in db.query(ExamSession).filter(ExamSession.candidate_id.in_(page_cids)).all()}
            if page_cids
            else {}
        )
        integ_map = _compute_batch_integrity(db, page_cids, filter_cids=page_cids)
        nr_cids = {
            row[0]
            for row in (
                db.query(CandidateTheoryAnswer.candidate_id)
                .filter(
                    CandidateTheoryAnswer.candidate_id.in_(page_cids),
                    CandidateTheoryAnswer.status == "needs_review",
                )
                .distinct()
                .all()
                if page_cids
                else []
            )
        }
        rows: list[dict[str, Any]] = []
        for c in page_cands:
            sess = sess_map.get(c.id)
            ilvl, icnt, iscore = integ_map.get(c.id, ("Low", 0, 0.0))
            row_vm = build_candidate_list_row_view(
                db,
                c,
                sess,
                integrity_level=ilvl,
                integrity_count=icnt,
                integrity_score=iscore,
                theory_needs_review=c.id in nr_cids,
                display_tz=display_tz,
                weights=weights,
            )
            rows.append(
                {
                    "candidate": c,
                    "session": sess,
                    "vm": row_vm,
                    "mcq_score": row_vm.mcq_score,
                    "mcq_total": row_vm.mcq_total,
                    "mcq_pct": row_vm.mcq_pct,
                    "coding_pct": row_vm.coding_pct,
                    "overall_pct": row_vm.weighted_total,
                    "aptitude_score": row_vm.aptitude_score,
                    "aptitude_total": row_vm.aptitude_total,
                    "aptitude_pct": row_vm.aptitude_pct,
                    "theory_score": row_vm.theory_score,
                    "theory_max": row_vm.theory_max,
                    "theory_pct": row_vm.theory_pct,
                    "theory_provisional": row_vm.theory_provisional,
                    "theory_grading_status": str(sess.theory_grading_status or "pending") if sess else "pending",
                    "tab_switches": row_vm.integrity_count,
                }
            )
        return {"rows": rows, "chip_counts": chip_counts, "total_count": total_count}

    cand_tuples = base_q.with_entities(
        Candidate.id,
        Candidate.full_name,
        Candidate.exam_status,
        Candidate.admin_status,
        Candidate.created_at,
    ).all()
    cids = [ct.id for ct in cand_tuples]

    sess_q = db.query(
        ExamSession.candidate_id,
        ExamSession.aptitude_score,
        ExamSession.aptitude_total,
        ExamSession.theory_score,
        ExamSession.theory_max_score,
        ExamSession.theory_grading_status,
        ExamSession.mcq_total_score,
        ExamSession.mcq_total_questions,
        ExamSession.coding_score_percent,
        ExamSession.coding_submitted_at,
        ExamSession.mcq_submitted_at,
        ExamSession.theory_submitted_at,
        ExamSession.aptitude_submitted_at,
    )
    if candidate_ids_filter:
        sess_q = sess_q.filter(ExamSession.candidate_id.in_(candidate_ids_filter))
    sessions = {s.candidate_id: s for s in (sess_q.all() if cids else [])}

    # Only pass candidate_ids_filter to integrity when small; otherwise fetch all events in 1 scan
    ev_cids = cids if (candidate_ids_filter or len(cids) <= 200) else None
    integrity_map = _compute_batch_integrity(db, cids, filter_cids=ev_cids)
    nr_q = db.query(CandidateTheoryAnswer.candidate_id).filter(CandidateTheoryAnswer.status == "needs_review").distinct()
    if candidate_ids_filter:
        nr_q = nr_q.filter(CandidateTheoryAnswer.candidate_id.in_(candidate_ids_filter))
    needs_review_cids = {row[0] for row in (nr_q.all() if cids else [])}

    min_val = float(min_score) if min_score.strip() else None
    max_val = float(max_score) if max_score.strip() else None
    min_sk_val = float(min_skill_pct) if min_skill_pct.strip() else 0.0
    reports_by_cid = (
        {r.candidate_id: r for r in db.query(SkillReport).filter(SkillReport.candidate_id.in_(cids)).all()}
        if (skill.strip() and cids)
        else {}
    )
    start_dt, end_dt = _parse_date_bounds(date_from, date_to, display_tz)

    chip_counts = {
        "all": 0,
        "completed": 0,
        "needs_review": 0,
        "shortlisted": 0,
        "on_hold": 0,
        "rejected": 0,
    }

    from app.services.section_service import get_section_weights

    weights = get_section_weights(db)
    w_apt = float(weights.get("aptitude", 0.0))
    w_th = float(weights.get("theory", 0.0))
    w_mcq = float(weights.get("technical_mcq", 0.0))
    w_cod = float(weights.get("coding", 0.0))
    w_sum = sum(weights.values()) or 100.0
    matched_items: list[dict[str, Any]] = []
    for c in cand_tuples:
        if skill.strip():
            rep = reports_by_cid.get(c.id)
            if not rep:
                continue
            sk_items = json.loads(rep.skill_scores_json)
            matched = [
                it
                for it in sk_items
                if it["skill_name"].lower() == skill.strip().lower()
                and it.get("percentage") is not None
                and float(it["percentage"]) >= min_sk_val
            ]
            if not matched:
                continue

        sess = sessions.get(c.id)
        integ_lvl, integ_cnt, integ_score = integrity_map.get(c.id, ("Low", 0, 0.0))
        if sess is not None:
            apt_pct = (100.0 * (sess.aptitude_score or 0) / sess.aptitude_total) if (sess.aptitude_total or 0) > 0 else 0.0
            th_pct = (100.0 * (sess.theory_score or 0.0) / sess.theory_max_score) if (sess.theory_max_score or 0.0) > 0 else 0.0
            th_prov = str(sess.theory_grading_status or "pending") != "graded"
            mcq_pct = (100.0 * (sess.mcq_total_score or 0) / sess.mcq_total_questions) if (sess.mcq_total_questions or 0) > 0 else 0.0
            cod_pct = float(sess.coding_score_percent or 0.0)
            weighted_total = round((apt_pct * w_apt + th_pct * w_th + mcq_pct * w_mcq + cod_pct * w_cod) / w_sum, 1)
            completed_at = (
                sess.coding_submitted_at
                or sess.mcq_submitted_at
                or sess.theory_submitted_at
                or sess.aptitude_submitted_at
            )
        else:
            th_prov = True
            mcq_pct = 0.0
            cod_pct = 0.0
            weighted_total = 0.0
            completed_at = None
        needs_rev = bool(th_prov or (c.id in needs_review_cids) or integ_lvl == "High Review Needed")

        # Quick chip counts on matching base cohort
        chip_counts["all"] += 1
        if c.exam_status == "COMPLETED":
            chip_counts["completed"] += 1
        if needs_rev:
            chip_counts["needs_review"] += 1
        if c.admin_status == "SHORTLISTED":
            chip_counts["shortlisted"] += 1
        elif c.admin_status == "ON_HOLD":
            chip_counts["on_hold"] += 1
        elif c.admin_status == "REJECTED":
            chip_counts["rejected"] += 1

        # Apply quick chip filter
        if quick_chip == "completed" and c.exam_status != "COMPLETED":
            continue
        if quick_chip == "needs_review" and not needs_rev:
            continue
        if quick_chip == "shortlisted" and c.admin_status != "SHORTLISTED":
            continue
        if quick_chip == "on_hold" and c.admin_status != "ON_HOLD":
            continue
        if quick_chip == "rejected" and c.admin_status != "REJECTED":
            continue

        if needs_review and not needs_rev:
            continue
        if integrity_level and integ_lvl != integrity_level:
            continue
        if min_val is not None and weighted_total < min_val:
            continue
        if max_val is not None and weighted_total > max_val:
            continue

        if start_dt or end_dt:
            ref_dt = _ensure_utc(completed_at or c.created_at)
            if start_dt and ref_dt and ref_dt < start_dt:
                continue
            if end_dt and ref_dt and ref_dt > end_dt:
                continue

        matched_items.append(
            {
                "cid": c.id,
                "full_name": c.full_name,
                "created_at": c.created_at,
                "integ_lvl": integ_lvl,
                "integ_cnt": integ_cnt,
                "integ_score": integ_score,
                "needs_rev": needs_rev,
                "completed_at": completed_at,
                "overall_pct": weighted_total,
                "mcq_pct": mcq_pct,
                "coding_pct": cod_pct,
            }
        )

    reverse = sort_dir != "asc"
    if sort_by == "overall_score":
        matched_items.sort(key=lambda r: r["overall_pct"], reverse=reverse)
    elif sort_by == "mcq_score":
        matched_items.sort(key=lambda r: r["mcq_pct"], reverse=reverse)
    elif sort_by == "coding_score":
        matched_items.sort(key=lambda r: r["coding_pct"], reverse=reverse)
    elif sort_by == "full_name":
        matched_items.sort(key=lambda r: r["full_name"].lower(), reverse=reverse)
    elif sort_by == "integrity_score":
        matched_items.sort(key=lambda r: r["integ_score"], reverse=reverse)
    elif sort_by == "completed_at":
        matched_items.sort(
            key=lambda r: _ensure_utc(r["completed_at"] or r["created_at"]) or datetime.min.replace(tzinfo=timezone.utc),
            reverse=reverse,
        )
    else:
        matched_items.sort(
            key=lambda r: r["created_at"].replace(tzinfo=None) if r["created_at"] else datetime.min,
            reverse=reverse,
        )

    total_count = len(matched_items)
    if page is not None and page_size is not None and page_size > 0:
        total_pages = max(1, (total_count + page_size - 1) // page_size)
        cur_page = max(1, min(page, total_pages))
        start_idx = (cur_page - 1) * page_size
        slice_items = matched_items[start_idx : start_idx + page_size]
    else:
        slice_items = matched_items

    slice_cids = [it["cid"] for it in slice_items]
    cand_orm_map = (
        {c.id: c for c in db.query(Candidate).filter(Candidate.id.in_(slice_cids)).all()}
        if slice_cids
        else {}
    )
    sess_orm_map = (
        {s.candidate_id: s for s in db.query(ExamSession).filter(ExamSession.candidate_id.in_(slice_cids)).all()}
        if slice_cids
        else {}
    )

    rows: list[dict[str, Any]] = []
    for item in slice_items:
        cid = item["cid"]
        c = cand_orm_map[cid]
        sess = sess_orm_map.get(cid)
        row_vm = build_candidate_list_row_view(
            db,
            c,
            sess,
            integrity_level=item["integ_lvl"],
            integrity_count=item["integ_cnt"],
            integrity_score=item["integ_score"],
            theory_needs_review=c.id in needs_review_cids,
            display_tz=display_tz,
            weights=weights,
        )
        rows.append(
            {
                "candidate": c,
                "session": sess,
                "vm": row_vm,
                "mcq_score": row_vm.mcq_score,
                "mcq_total": row_vm.mcq_total,
                "mcq_pct": row_vm.mcq_pct,
                "coding_pct": row_vm.coding_pct,
                "overall_pct": row_vm.weighted_total,
                "aptitude_score": row_vm.aptitude_score,
                "aptitude_total": row_vm.aptitude_total,
                "aptitude_pct": row_vm.aptitude_pct,
                "theory_score": row_vm.theory_score,
                "theory_max": row_vm.theory_max,
                "theory_pct": row_vm.theory_pct,
                "theory_provisional": row_vm.theory_provisional,
                "theory_grading_status": str(sess.theory_grading_status or "pending") if sess else "pending",
                "tab_switches": row_vm.integrity_count,
            }
        )

    return {"rows": rows, "chip_counts": chip_counts, "total_count": total_count}


def build_candidates_csv(rows: list[dict[str, Any]]) -> str:
    """Render candidate list rows to CSV using the exact same CandidateListRowView values."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "ID",
            "Full Name",
            "Email",
            "Phone",
            "College",
            "Degree",
            "Graduation Year",
            "CGPA/Percentage",
            "Track",
            "Exam Status",
            "Admin Status",
            "MCQ Resume Score",
            "MCQ Resume Total",
            "MCQ Bank Score",
            "MCQ Bank Total",
            "MCQ Total Score",
            "MCQ Total Questions",
            "Aptitude Score",
            "Aptitude Total",
            "Aptitude (%)",
            "Theory Score",
            "Theory Max",
            "Theory (%)",
            "Theory Status",
            "Coding Score (%)",
            "Overall Score (%)",
            "Integrity Level",
            "Tab Switches",
            "Registered At",
        ]
    )

    for r in rows:
        c = r["candidate"]
        s = r["session"]
        vm: CandidateListRowView = r["vm"]
        writer.writerow(
            [
                _sanitize_csv_cell(cell)
                for cell in [
                    c.id,
                    vm.full_name,
                    vm.email,
                    c.phone,
                    vm.college,
                    c.degree,
                    vm.graduation_year,
                    c.cgpa_or_percentage,
                    vm.track_label,
                    vm.exam_status_label,
                    vm.admin_status_label,
                    s.mcq_resume_score if s else 0,
                    s.mcq_resume_total if s else 0,
                    s.mcq_bank_score if s else 0,
                    s.mcq_bank_total if s else 0,
                    vm.mcq_score,
                    vm.mcq_total,
                    vm.aptitude_score,
                    vm.aptitude_total,
                    vm.aptitude_pct,
                    vm.theory_score,
                    vm.theory_max,
                    vm.theory_pct,
                    "provisional" if vm.theory_provisional else "graded",
                    vm.coding_pct,
                    vm.weighted_total,
                    vm.integrity_level,
                    vm.integrity_count,
                    vm.created_at.isoformat(),
                ]
            ]
        )

    return buffer.getvalue()
