"""Candidate onboarding routes: registration, resume upload, and track selection."""

import json
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.config import BASE_DIR, Settings, get_settings
from app.database import get_db
from app.models.candidate import Candidate
from app.models.job import BackgroundJob
from app.models.mcq import CandidateMCQ
from app.schemas.candidate import ALLOWED_TRACKS, CandidateRegisterInput, TrackSelectionInput, graduation_year_bounds
from app.tracks import get_allowed_tracks_dict
from app.schemas.resume import ParsedResume, ProjectItem
from app.services.job_queue import enqueue_job
from app.services.rate_limiter import enforce_rate_limit
from app.services.track_scope_service import get_track_exam_blueprint

logger = logging.getLogger(__name__)

router = APIRouter()
templates = Jinja2Templates(directory=str(BASE_DIR / "app" / "templates"))

SESSION_COOKIE_NAME = "candidate_session"
ALLOWED_RESUME_EXTENSIONS = {".pdf", ".docx"}


def _get_current_candidate(request: Request, db: Session) -> Candidate | None:
    """Look up the logged-in candidate from the HttpOnly cookie and enforce expiry."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return None
    cand = db.query(Candidate).filter(Candidate.session_token == token).first()
    if not cand:
        return None
    if cand.session_expires_at is not None:
        exp = (
            cand.session_expires_at
            if cand.session_expires_at.tzinfo
            else cand.session_expires_at.replace(tzinfo=timezone.utc)
        )
        if datetime.now(timezone.utc) > exp:
            return None
    return cand


def _sanitize_filename(original_name: str, candidate_id: int, ext: str) -> str:
    """Build a safe, collision-free filename on disk."""
    stem = Path(original_name).stem
    safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_")[:40] or "resume"
    random_suffix = secrets.token_hex(4)
    return f"candidate_{candidate_id}_{safe_stem}_{random_suffix}{ext}"


def _has_valid_magic_bytes(content: bytes, ext: str) -> bool:
    """Verify file signature so renamed files of another type are rejected."""
    if ext == ".pdf":
        return content.startswith(b"%PDF")
    if ext == ".docx":
        return content.startswith(b"PK")
    return False


def _parse_skills_list(raw_value: str) -> list[str]:
    """Parse skills from JSON array or comma-separated string, deduplicated."""
    raw = (raw_value or "").strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        items = [str(item) for item in parsed] if isinstance(parsed, list) else [raw]
    except json.JSONDecodeError:
        items = raw.split(",")

    seen: set[str] = set()
    cleaned: list[str] = []
    for item in items:
        tag = item.strip()[:50]
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            cleaned.append(tag)
    return cleaned[:35]


def _format_pydantic_errors(exc: ValidationError) -> dict[str, str]:
    """Map Pydantic validation errors to field-level messages for inline display."""
    errors: dict[str, str] = {}
    for err in exc.errors():
        loc = err.get("loc", ())
        field = str(loc[0]) if loc else "form"
        msg = err.get("msg", "Invalid value.")
        # Strip Pydantic's default "Value error, " prefix for cleaner UI text.
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, "):]
        errors[field] = msg
    return errors


@router.get("/", response_class=HTMLResponse)
def register_page(request: Request, settings: Annotated[Settings, Depends(get_settings)]):
    """Step 1: Render candidate registration form."""
    min_year, max_year = graduation_year_bounds()
    return templates.TemplateResponse(
        request=request,
        name="register.html",
        context={
            "current_step": 1,
            "settings": settings,
            "form_data": {},
            "errors": {},
            "min_year": min_year,
            "max_year": max_year,
        },
    )


@router.post("/register", response_class=HTMLResponse)
def submit_registration(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    full_name: str = Form(""),
    email: str = Form(""),
    phone: str = Form(""),
    college: str = Form(""),
    degree: str = Form(""),
    graduation_year: str = Form(""),
    cgpa_or_percentage: str = Form(""),
    consent_given: str | None = Form(None),
):
    """Validate and save candidate registration, then redirect to Step 2."""
    enforce_rate_limit(request, "register", settings.rate_limit_register)
    form_data = {
        "full_name": full_name,
        "email": email,
        "phone": phone,
        "college": college,
        "degree": degree,
        "graduation_year": graduation_year,
        "cgpa_or_percentage": cgpa_or_percentage,
        "consent_given": consent_given is not None,
    }

    min_year, max_year = graduation_year_bounds()
    try:
        validated = CandidateRegisterInput(
            full_name=full_name,
            email=email,
            phone=phone,
            college=college,
            degree=degree,
            graduation_year=graduation_year,
            cgpa_or_percentage=cgpa_or_percentage,
            consent_given=consent_given is not None,
        )
    except ValidationError as exc:
        return templates.TemplateResponse(
            request=request,
            name="register.html",
            context={
                "current_step": 1,
                "settings": settings,
                "form_data": form_data,
                "errors": _format_pydantic_errors(exc),
                "min_year": min_year,
                "max_year": max_year,
            },
            status_code=400,
        )

    existing = db.query(Candidate).filter(Candidate.email == validated.email).first()
    if existing:
        return templates.TemplateResponse(
            request=request,
            name="register.html",
            context={
                "current_step": 1,
                "settings": settings,
                "form_data": form_data,
                "errors": {
                    "email": "An assessment registration already exists for this email address."
                },
                "min_year": min_year,
                "max_year": max_year,
            },
            status_code=400,
        )

    session_token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    candidate = Candidate(
        full_name=validated.full_name,
        email=validated.email,
        phone=validated.phone,
        college=validated.college,
        degree=validated.degree,
        graduation_year=validated.graduation_year,
        cgpa_or_percentage=validated.cgpa_or_percentage,
        consent_given=True,
        consent_timestamp=now,
        session_token=session_token,
        session_expires_at=now + timedelta(minutes=settings.candidate_session_ttl_minutes),
        exam_status="REGISTERED",
    )
    db.add(candidate)
    db.commit()
    db.refresh(candidate)

    logger.info("Candidate registered: id=%s email=%s", candidate.id, candidate.email)

    response = RedirectResponse(url="/resume", status_code=303)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.candidate_session_ttl_minutes * 60,
    )
    return response


@router.get("/resume", response_class=HTMLResponse)
def resume_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Step 2: Render resume upload page."""
    candidate = _get_current_candidate(request, db)
    if not candidate:
        return RedirectResponse(url="/", status_code=303)

    return templates.TemplateResponse(
        request=request,
        name="resume.html",
        context={
            "current_step": 2,
            "settings": settings,
            "candidate": candidate,
            "errors": {},
        },
    )


@router.post("/resume", response_class=HTMLResponse)
async def submit_resume(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    resume_file: UploadFile = File(...),
):
    """Validate resume file, save to disk, and redirect to Step 3."""
    enforce_rate_limit(request, "upload", settings.rate_limit_upload)
    candidate = _get_current_candidate(request, db)
    if not candidate:
        return RedirectResponse(url="/", status_code=303)

    errors: dict[str, str] = {}

    original_name = Path(resume_file.filename or "").name
    ext = Path(original_name).suffix.lower()

    if not original_name or ext not in ALLOWED_RESUME_EXTENSIONS:
        errors["resume_file"] = "Upload a valid PDF or DOCX file."

    content = await resume_file.read()
    if not errors:
        if len(content) == 0:
            errors["resume_file"] = "The uploaded file is empty."
        elif len(content) > settings.max_resume_size_bytes:
            errors["resume_file"] = (
                f"File exceeds the maximum size of {settings.max_resume_size_mb} MB."
            )
        elif not _has_valid_magic_bytes(content, ext):
            errors["resume_file"] = "File content does not match a valid PDF or DOCX document."

    if errors:
        return templates.TemplateResponse(
            request=request,
            name="resume.html",
            context={
                "current_step": 2,
                "settings": settings,
                "candidate": candidate,
                "errors": errors,
            },
            status_code=400,
        )

    upload_dir = settings.resolved_upload_dir
    upload_dir.mkdir(parents=True, exist_ok=True)

    safe_filename = _sanitize_filename(original_name, candidate.id, ext)
    destination = upload_dir / safe_filename
    destination.write_bytes(content)

    candidate.resume_original_name = original_name[:255]
    candidate.resume_filename = safe_filename
    candidate.resume_path = str(destination)
    candidate.resume_status = "UPLOADED"
    db.commit()

    # Dispatch resume parsing to the tracked Redis/RQ (or inline fallback) job queue.
    enqueue_job(
        db,
        "resume_parse",
        "app.services.resume_parser.process_resume_background",
        candidate.id,
        candidate.id,
    )

    logger.info("Resume uploaded for candidate id=%s file=%s", candidate.id, safe_filename)
    return RedirectResponse(url="/track", status_code=303)


@router.get("/track", response_class=HTMLResponse)
def track_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Step 3: Render internship track selection page."""
    candidate = _get_current_candidate(request, db)
    if not candidate:
        return RedirectResponse(url="/", status_code=303)
    if candidate.resume_status == "PENDING":
        return RedirectResponse(url="/resume", status_code=303)

    return templates.TemplateResponse(
        request=request,
        name="track.html",
        context={
            "current_step": 3,
            "settings": settings,
            "candidate": candidate,
            "tracks": get_allowed_tracks_dict(),
            "errors": {},
        },
    )


@router.post("/track", response_class=HTMLResponse)
def submit_track(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    track: str = Form(""),
):
    """Save the selected internship track and move to the instructions page."""
    candidate = _get_current_candidate(request, db)
    if not candidate:
        return RedirectResponse(url="/", status_code=303)

    try:
        validated = TrackSelectionInput(track=track)  # type: ignore[arg-type]
    except ValidationError:
        return templates.TemplateResponse(
            request=request,
            name="track.html",
            context={
                "current_step": 3,
                "settings": settings,
                "candidate": candidate,
                "tracks": ALLOWED_TRACKS,
                "errors": {"track": "Select one internship track to continue."},
            },
            status_code=400,
        )

    candidate.track = validated.track
    if candidate.resume_status in ("READY", "FALLBACK") and not candidate.resume_needs_review:
        if candidate.exam_status not in (
            "APTITUDE_IN_PROGRESS",
            "THEORY_IN_PROGRESS",
            "MCQ_IN_PROGRESS",
            "CODING_READY",
            "CODING_IN_PROGRESS",
            "COMPLETED",
        ):
            candidate.exam_status = "READY"
    db.commit()

    # Kick off background resume MCQ generation without blocking Start Exam.
    if candidate.resume_status in ("READY", "FALLBACK") and not candidate.resume_needs_review:
        enqueue_job(
            db,
            "mcq_generate",
            "app.services.question_selector.generate_resume_mcqs_background",
            candidate.id,
            candidate.id,
        )

    logger.info("Track selected for candidate id=%s track=%s", candidate.id, validated.track)
    return RedirectResponse(url="/instructions", status_code=303)


@router.get("/instructions", response_class=HTMLResponse)
def instructions_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Step 4: confirms onboarding details and displays exam rules."""
    candidate = _get_current_candidate(request, db)
    if not candidate:
        return RedirectResponse(url="/", status_code=303)
    if not candidate.track:
        return RedirectResponse(url="/track", status_code=303)
    if candidate.resume_needs_review and candidate.exam_status not in ("MCQ_IN_PROGRESS", "CODING_READY", "CODING_IN_PROGRESS", "COMPLETED"):
        return RedirectResponse(url="/resume/review", status_code=303)

    parsed = json.loads(candidate.parsed_resume_json) if candidate.parsed_resume_json else {}
    resume_skills = parsed.get("skills", [])
    track_info = get_allowed_tracks_dict().get(candidate.track, {})
    mcq_count, mcq_minutes, coding_count, coding_minutes = get_track_exam_blueprint(db, candidate.track)
    from app.services.section_service import get_enabled_sections

    enabled_sections = get_enabled_sections(db, None, candidate.track)

    return templates.TemplateResponse(
        request=request,
        name="instructions.html",
        context={
            "current_step": 4,
            "stepper_steps": [
                (1, "Details"),
                (2, "Resume"),
                (3, "Track"),
                (4, "Overview"),
                (5, "Aptitude"),
                (6, "Theory"),
                (7, "Technical MCQ"),
                (8, "Coding"),
                (9, "Done"),
            ],
            "settings": settings,
            "candidate": candidate,
            "resume_skills": resume_skills,
            "track_info": track_info,
            "mcq_count": mcq_count,
            "mcq_minutes": mcq_minutes,
            "coding_count": coding_count,
            "coding_minutes": coding_minutes,
            "enabled_sections": enabled_sections,
        },
    )


@router.get("/api/candidate/status")
def candidate_preparation_status(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> JSONResponse:
    """Return safe preparation status flags for polling on the instructions page."""
    candidate = _get_current_candidate(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")

    latest_job = (
        db.query(BackgroundJob)
        .filter(BackgroundJob.candidate_id == candidate.id)
        .order_by(BackgroundJob.id.desc())
        .first()
    )

    if candidate.exam_status in ("READY", "MCQ_IN_PROGRESS"):
        stage_label = "Exam questions are generated and ready. You may start Round 1 when ready."
        progress_percent = 100
    elif candidate.resume_status in ("UPLOADED", "PARSING"):
        stage_label = "Analysing resume..."
        progress_percent = 35
    elif candidate.resume_needs_review:
        stage_label = "Waiting for resume confirmation..."
        progress_percent = 55
    else:
        stage_label = "Preparing questions..."
        progress_percent = 75

    return JSONResponse(
        content={
            "resume_status": candidate.resume_status,
            "exam_status": candidate.exam_status,
            "job_status": latest_job.status if latest_job else None,
            "resume_needs_review": candidate.resume_needs_review,
            "stage_label": stage_label,
            "progress_percent": progress_percent,
        }
    )


@router.get("/resume/review", response_class=HTMLResponse)
def resume_review_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Allow candidate to confirm or edit extracted skills and projects without raw JSON."""
    candidate = _get_current_candidate(request, db)
    if not candidate:
        return RedirectResponse(url="/", status_code=303)
    if candidate.exam_status in ("MCQ_IN_PROGRESS", "CODING_READY", "CODING_IN_PROGRESS", "COMPLETED"):
        return RedirectResponse(url="/instructions", status_code=303)

    parsed = json.loads(candidate.parsed_resume_json) if candidate.parsed_resume_json else {}
    return templates.TemplateResponse(
        request=request,
        name="resume_review.html",
        context={
            "current_step": 2,
            "settings": settings,
            "candidate": candidate,
            "skills_list": parsed.get("skills", []),
            "projects_list": parsed.get("projects", []),
            "error": "",
        },
    )


@router.post("/resume/review", response_class=HTMLResponse)
async def submit_resume_review(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Save candidate-confirmed resume skills/projects from card form or legacy fields."""
    candidate = _get_current_candidate(request, db)
    if not candidate:
        return RedirectResponse(url="/", status_code=303)
    if candidate.exam_status in ("MCQ_IN_PROGRESS", "CODING_READY", "CODING_IN_PROGRESS", "COMPLETED"):
        return RedirectResponse(url="/instructions", status_code=303)

    form = await request.form()
    skills_raw = str(form.get("skills_json") or form.get("skills_csv") or "")
    skills = _parse_skills_list(skills_raw)

    projects: list[ProjectItem] = []
    try:
        if "projects_json" in form and str(form.get("projects_json") or "").strip():
            raw_projects = json.loads(str(form.get("projects_json")))
            projects = [ProjectItem.model_validate(p) for p in raw_projects]
        else:
            names = form.getlist("proj_name")
            roles = form.getlist("proj_role")
            techs = form.getlist("proj_tech")
            descs = form.getlist("proj_desc")
            for idx, nm in enumerate(names):
                name_clean = str(nm).strip()
                desc_clean = str(descs[idx] if idx < len(descs) else "").strip()
                if not name_clean and not desc_clean:
                    continue
                role_clean = str(roles[idx] if idx < len(roles) else "Developer").strip() or "Developer"
                tech_raw = str(techs[idx] if idx < len(techs) else "")
                projects.append(
                    ProjectItem(
                        name=name_clean or f"Project {idx + 1}",
                        description=desc_clean or name_clean,
                        technologies_used=[t.strip() for t in tech_raw.split(",") if t.strip()],
                        candidate_role=role_clean,
                    )
                )

        if not skills:
            raise ValueError("Please add at least one skill before continuing.")

        existing = json.loads(candidate.parsed_resume_json) if candidate.parsed_resume_json else {}
        updated = ParsedResume(
            skills=skills,
            projects=projects,
            education=existing.get("education", []),
        )
    except Exception as exc:
        logger.warning("Invalid resume confirmation submission for candidate id=%s: %s", candidate.id, exc)
        return templates.TemplateResponse(
            request=request,
            name="resume_review.html",
            context={
                "current_step": 2,
                "settings": settings,
                "candidate": candidate,
                "skills_list": skills,
                "projects_list": [],
                "error": "Please enter at least one valid skill and complete any project cards you added.",
            },
            status_code=400,
        )

    candidate.parsed_resume_json = updated.model_dump_json()
    candidate.resume_status = "READY"
    candidate.resume_corrected = True
    candidate.resume_needs_review = False
    # Clear unstarted MCQ assignments and prior resume MCQs so they regenerate cleanly.
    db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == candidate.id).delete()
    from app.models.mcq import MCQQuestion
    db.query(MCQQuestion).filter(
        MCQQuestion.candidate_id == candidate.id,
        MCQQuestion.source_type.in_(("resume", "resume_fallback")),
    ).delete(synchronize_session=False)
    if candidate.track:
        candidate.exam_status = "READY"
    db.commit()

    if candidate.track:
        enqueue_job(
            db,
            "mcq_generate",
            "app.services.question_selector.generate_resume_mcqs_background",
            candidate.id,
            candidate.id,
        )
    return RedirectResponse(url="/instructions", status_code=303)
