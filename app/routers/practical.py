"""Candidate and Admin routes for the take-home Practical round."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models.candidate import Candidate
from app.models.practical import (
    PracticalInvite,
    PracticalReview,
    PracticalSubmission,
    PracticalTask,
)
from app.routers.admin import templates
from app.services.admin_auth import ADMIN_COOKIE_NAME, verify_admin_session_token
from app.services.dashboard_view import get_attention_counts
from app.services.practical_service import (
    DELIVERABLES_SPEC,
    SALESFORCE_RUBRIC_ITEMS,
    create_or_reissue_invite,
    extend_invite,
    get_rubric_weights,
    resolve_invite_by_token,
    revoke_invite,
    save_practical_review,
    start_practical,
    submit_practical_version,
)
from app.services.rate_limiter import enforce_rate_limit
from app.services.runtime_settings import get_runtime_setting
from app.tracks import get_track

logger = logging.getLogger(__name__)
router = APIRouter()


def _get_current_admin(request: Request) -> str | None:
    token = request.cookies.get(ADMIN_COOKIE_NAME)
    return verify_admin_session_token(token)


# ---------------------------------------------------------------------------
# Candidate-facing Practical Routes (/practical/{token})
# ---------------------------------------------------------------------------


@router.get("/practical/{token}", response_class=HTMLResponse)
def practical_candidate_page(
    request: Request,
    token: str,
    msg: str = "",
    err: str = "",
    db: Session = Depends(get_db),
):
    """Render candidate practical brief and submission form (never shows rubric or scores)."""
    try:
        invite, task, cand = resolve_invite_by_token(db, token)
    except PermissionError as exc:
        return templates.TemplateResponse(
            request=request,
            name="practical_candidate.html",
            context={
                "settings": get_settings(),
                "error_only": str(exc),
                "token": token,
                "current_step": 99,
            },
            status_code=403,
        )

    submissions = (
        db.query(PracticalSubmission)
        .filter(PracticalSubmission.invite_id == invite.id)
        .order_by(PracticalSubmission.version.desc())
        .all()
    )
    requirements = json.loads(task.requirements_json or "[]")
    deliverables = json.loads(task.deliverables_json or "[]")
    return templates.TemplateResponse(
        request=request,
        name="practical_candidate.html",
        context={
            "settings": get_settings(),
            "error_only": "",
            "token": token,
            "invite": invite,
            "task": task,
            "candidate": cand,
            "requirements": requirements,
            "deliverables": deliverables,
            "submissions": submissions,
            "has_pdf": bool(task.pdf_asset_path and Path(task.pdf_asset_path).exists()),
            "msg": msg,
            "err": err,
            "current_step": 99,
        },
    )


@router.get("/practical/{token}/brief.pdf")
def download_practical_brief_pdf(token: str, db: Session = Depends(get_db)):
    """Download the original practical PDF brief for a valid invite token."""
    try:
        _invite, task, _cand = resolve_invite_by_token(db, token)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if not task.pdf_asset_path or not Path(task.pdf_asset_path).exists():
        raise HTTPException(status_code=404, detail="Practical PDF brief not available.")
    return FileResponse(
        path=task.pdf_asset_path,
        filename=Path(task.pdf_asset_path).name,
        media_type="application/pdf",
    )


@router.post("/practical/{token}/start")
def start_practical_round(request: Request, token: str, db: Session = Depends(get_db)):
    """Record started_at timestamp when candidate presses Start."""
    try:
        invite, _task, _cand = resolve_invite_by_token(db, token)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    start_practical(db, invite)
    return RedirectResponse(url=f"/practical/{token}?msg=Practical+started", status_code=303)


@router.post("/practical/{token}/submit")
async def submit_practical_round(
    request: Request,
    token: str,
    db: Session = Depends(get_db),
):
    """Handle versioned practical file/link submission with magic-byte and zip safety checks."""
    enforce_rate_limit(request, "practical_submit", get_settings().rate_limit_register)

    try:
        invite, _task, _cand = resolve_invite_by_token(db, token)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    form = await request.form()
    uploaded_files: list[tuple[str, str, bytes]] = []
    for field_key in ("source_zip", "package_file", "readme_file", "install_guide_file", "recording_file"):
        item = form.get(field_key)
        if item is not None and hasattr(item, "read") and getattr(item, "filename", ""):
            raw = await item.read()
            if raw:
                uploaded_files.append((field_key, str(item.filename), raw))

    links = {
        "package_url": str(form.get("package_url") or "").strip(),
        "recording_url": str(form.get("recording_url") or "").strip(),
    }
    notes = str(form.get("notes") or "").strip()

    if not uploaded_files and not any(links.values()) and not notes:
        return RedirectResponse(
            url=f"/practical/{token}?err=" + quote("Please upload at least one file or provide a link/note."),
            status_code=303,
        )

    try:
        sub = submit_practical_version(db, invite, uploaded_files, links, notes)
    except ValueError as exc:
        return RedirectResponse(
            url=f"/practical/{token}?err=" + quote(str(exc)),
            status_code=303,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    return RedirectResponse(
        url=f"/practical/{token}?msg=" + quote(f"Submission version v{sub.version} uploaded successfully."),
        status_code=303,
    )


# ---------------------------------------------------------------------------
# Admin Practical Queue & Candidate Actions (/admin/practical...)
# ---------------------------------------------------------------------------


@router.get("/admin/practical", response_class=HTMLResponse)
def admin_practical_queue(
    request: Request,
    status: str = "all",
    db: Session = Depends(get_db),
):
    """Render the Admin Practical Queue grouped by status."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)

    settings = get_settings()
    attention = get_attention_counts(db)

    candidates = (
        db.query(Candidate)
        .filter(Candidate.is_synthetic.is_(False))
        .order_by(Candidate.created_at.desc())
        .all()
    )
    invites_by_cid = {inv.candidate_id: inv for inv in db.query(PracticalInvite).all()}
    reviews_by_cid = {rev.candidate_id: rev for rev in db.query(PracticalReview).all()}
    subs_count_by_cid: dict[int, int] = {}
    for sub in db.query(PracticalSubmission).all():
        subs_count_by_cid[sub.candidate_id] = subs_count_by_cid.get(sub.candidate_id, 0) + 1

    counts = {
        "all": 0,
        "not_invited": 0,
        "invited": 0,
        "in_progress": 0,
        "submitted": 0,
        "reviewed": 0,
        "expired": 0,
    }
    rows: list[dict[str, Any]] = []
    for c in candidates:
        inv = invites_by_cid.get(c.id)
        rev = reviews_by_cid.get(c.id)
        p_status = inv.status if inv else "not_invited"
        if p_status == "revoked":
            p_status = "expired"
        counts["all"] += 1
        if p_status in counts:
            counts[p_status] += 1
        if status != "all" and p_status != status:
            continue
        track_title = get_track(c.track).title if c.track else "Unassigned"
        rows.append(
            {
                "candidate": c,
                "track_title": track_title,
                "invite": inv,
                "review": rev,
                "practical_status": p_status,
                "submission_count": subs_count_by_cid.get(c.id, 0),
            }
        )

    return templates.TemplateResponse(
        request=request,
        name="admin/practical.html",
        context={
            "settings": settings,
            "admin_user": admin_user,
            "page_title": "Practical Queue",
            "active_nav": "practical",
            "nav_alerts": attention.model_dump(),
            "status_filter": status,
            "counts": counts,
            "rows": rows,
        },
    )


@router.post("/admin/candidates/{candidate_id}/practical/invite")
def admin_invite_practical(
    request: Request,
    candidate_id: int,
    days: int | None = Form(None),
    db: Session = Depends(get_db),
):
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)
    try:
        _inv, raw_token = create_or_reissue_invite(db, candidate_id, admin_user, days=days)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return RedirectResponse(
        url=f"/admin/candidates/{candidate_id}/overview?practical_link=" + quote(f"/practical/{raw_token}"),
        status_code=303,
    )


@router.post("/admin/candidates/{candidate_id}/practical/extend")
def admin_extend_practical(
    request: Request,
    candidate_id: int,
    extra_days: int = Form(3),
    db: Session = Depends(get_db),
):
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)
    try:
        extend_invite(db, candidate_id, extra_days, admin_user)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return RedirectResponse(url=f"/admin/candidates/{candidate_id}/overview?msg=Practical+extended", status_code=303)


@router.post("/admin/candidates/{candidate_id}/practical/revoke")
def admin_revoke_practical(
    request: Request,
    candidate_id: int,
    db: Session = Depends(get_db),
):
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)
    try:
        revoke_invite(db, candidate_id, admin_user)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return RedirectResponse(url=f"/admin/candidates/{candidate_id}/overview?msg=Practical+revoked", status_code=303)


@router.post("/admin/candidates/{candidate_id}/practical/review")
async def admin_review_practical(
    request: Request,
    candidate_id: int,
    db: Session = Depends(get_db),
):
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)
    form = await request.form()
    rubric_scores: dict[str, float] = {}
    for item in SALESFORCE_RUBRIC_ITEMS:
        k = item["key"]
        try:
            rubric_scores[k] = float(form.get(f"score_{k}", 0) or 0)
        except ValueError:
            rubric_scores[k] = 0.0
    deliverables_check: dict[str, bool] = {}
    for d in DELIVERABLES_SPEC:
        dk = d["key"]
        deliverables_check[dk] = str(form.get(f"deliv_{dk}", "")).lower() in ("1", "true", "on", "yes")
    verdict = str(form.get("verdict") or "hold").strip().lower()
    notes = str(form.get("review_notes") or "").strip()
    try:
        save_practical_review(db, candidate_id, admin_user, rubric_scores, deliverables_check, verdict, notes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return RedirectResponse(url=f"/admin/candidates/{candidate_id}/overview?msg=Practical+review+saved", status_code=303)


@router.get("/admin/practical/files/{submission_id}/{field_key}")
def admin_download_practical_file(
    request: Request,
    submission_id: int,
    field_key: str,
    db: Session = Depends(get_db),
):
    """Admin-only attachment download for practical submission files."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)

    sub = db.query(PracticalSubmission).filter(PracticalSubmission.id == submission_id).first()
    if not sub:
        raise HTTPException(status_code=404, detail="Practical submission not found.")
    files = json.loads(sub.files_json or "{}")
    meta = files.get(field_key)
    if not meta or not meta.get("stored_path"):
        raise HTTPException(status_code=404, detail="Requested file not found.")
    file_path = Path(meta["stored_path"])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File missing on disk.")
    return FileResponse(
        path=str(file_path),
        filename=meta.get("filename") or file_path.name,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{meta.get("filename") or file_path.name}"'},
    )
