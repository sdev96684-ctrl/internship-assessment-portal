"""Service layer for the take-home Practical round (tasks, invites, secure uploads, reviews)."""

from __future__ import annotations

import hashlib
import io
import json
import logging
import re
import secrets
import shutil
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.app_setting import AdminAuditLog
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.models.practical import (
    PracticalInvite,
    PracticalReview,
    PracticalSubmission,
    PracticalTask,
)
from app.services.runtime_settings import get_runtime_setting

logger = logging.getLogger(__name__)

DELIVERABLES_SPEC: list[dict[str, str]] = [
    {"key": "source_code", "label": "Source code archive (.zip)"},
    {"key": "package", "label": "1GP or 2GP package file / install link"},
    {"key": "installation_guide", "label": "Installation guide"},
    {"key": "configuration_steps", "label": "Configuration steps"},
    {"key": "readme", "label": "README"},
    {"key": "session_recording", "label": "Session recording (.mp4/.webm or link)"},
]

SALESFORCE_RUBRIC_ITEMS: list[dict[str, Any]] = [
    {"key": "app_creation", "label": "1. Custom App Creation & Navigation", "default_weight": 5},
    {"key": "duplicate_prevention", "label": "2. Duplicate Prevention (Manual & Bulk Import)", "default_weight": 12},
    {"key": "assignment_notification", "label": "3. Assignment Notification Automation", "default_weight": 10},
    {"key": "custom_lead_ui", "label": "4. Custom Lead UI (Search, Sort, Pagination, Loading, Errors)", "default_weight": 14},
    {"key": "record_level_access", "label": "5. Record-Level Access & Conditional UI for Sales Reps", "default_weight": 14},
    {"key": "secure_pdf_upload", "label": "6. Secure PDF-Only Upload (Magic Bytes + CRUD/FLS)", "default_weight": 12},
    {"key": "rest_api", "label": "7. Apex REST API with Meaningful Success & Error Responses", "default_weight": 12},
    {"key": "packaging", "label": "8. 1GP or 2GP Packaging & Install Instructions", "default_weight": 10},
    {"key": "best_practices", "label": "9. Best Practices (Bulk Safety, Limits, Exceptions, Security)", "default_weight": 11},
]

SALESFORCE_BRIEF_MARKDOWN = (
    "Build an end-to-end Salesforce Lead & Account Management solution covering all 9 practical requirements:\n\n"
    "1. **Custom App Creation:** Configure a custom Lightning App with clear navigation tabs.\n"
    "2. **Duplicate Prevention:** Prevent duplicate Leads/Contacts for both manual UI saves and bulk imports.\n"
    "3. **Assignment Notifications:** Send automated notifications when records are assigned.\n"
    "4. **Custom Lead LWC UI:** Search, sorting, pagination, loading indicators, and clear success/error feedback.\n"
    "5. **Record-Level Access:** Enforce sharing rules / `with sharing` for Sales Representatives and show sensitive UI only where appropriate.\n"
    "6. **Secure PDF-Only Upload:** Validate file content signature (reject renamed extensions) and enforce CRUD/FLS.\n"
    "7. **Apex REST API:** Expose an authenticated `@RestResource` endpoint returning meaningful HTTP status codes and payloads.\n"
    "8. **1GP / 2GP Packaging:** Package the solution with clear installation and post-install configuration steps.\n"
    "9. **Best Practices:** Bulk-safe triggers/classes, exception handling, governor-limit awareness, reusable code, and security."
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def hash_practical_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def get_rubric_weights(db: Session) -> dict[str, float]:
    raw = get_runtime_setting(db, "practical_rubric_weights", {})
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            raw = {}
    out: dict[str, float] = {}
    for item in SALESFORCE_RUBRIC_ITEMS:
        key = item["key"]
        val = raw.get(key, item["default_weight"]) if isinstance(raw, dict) else item["default_weight"]
        out[key] = float(val)
    return out


def seed_practical_tasks(db: Session) -> int:
    """Idempotently seed the Salesforce Developer practical task."""
    existing = db.query(PracticalTask).filter(PracticalTask.track == "salesforce_developer").first()
    if existing:
        return 0

    pdf_path = Path("data/salesforce/salesforce_practical.pdf")
    if not pdf_path.exists():
        pdf_path = Path("docs/salesforce/salesforce_practical.pdf")

    task = PracticalTask(
        track="salesforce_developer",
        title="Salesforce Developer Practical Assessment",
        brief_markdown=SALESFORCE_BRIEF_MARKDOWN,
        requirements_json=json.dumps([item["label"] for item in SALESFORCE_RUBRIC_ITEMS]),
        deliverables_json=json.dumps(DELIVERABLES_SPEC),
        rubric_json=json.dumps(SALESFORCE_RUBRIC_ITEMS),
        pdf_asset_path=pdf_path.as_posix() if pdf_path.exists() else None,
    )
    db.add(task)
    db.commit()
    logger.info("Seeded practical task for track=salesforce_developer.")
    return 1


def _log_admin_action(db: Session, admin_username: str, action: str, target_id: int, details: dict[str, Any]) -> None:
    db.add(
        AdminAuditLog(
            admin_username=admin_username,
            action_type=action,
            target_type="practical",
            target_id=target_id,
            details_json=json.dumps(details),
        )
    )


def create_or_reissue_invite(
    db: Session,
    candidate_id: int,
    admin_username: str,
    days: int | None = None,
) -> tuple[PracticalInvite, str]:
    """Create (or reissue) an expiring tokenised practical invite. Returns (invite, raw_token)."""
    cand = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if not cand:
        raise ValueError(f"Candidate {candidate_id} not found")
    track = cand.track or "salesforce_developer"
    task = db.query(PracticalTask).filter(PracticalTask.track == track).first()
    if not task:
        seed_practical_tasks(db)
        task = db.query(PracticalTask).filter(PracticalTask.track == track).first()
    if not task:
        raise ValueError(f"No practical task configured for track '{track}'")

    window_days = int(days or get_runtime_setting(db, "practical_days", 5) or 5)
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_practical_token(raw_token)
    now = _utc_now()
    expires_at = now + timedelta(days=window_days)

    invite = db.query(PracticalInvite).filter(PracticalInvite.candidate_id == candidate_id).first()
    if invite:
        invite.task_id = task.id
        invite.token_hash = token_hash
        invite.expires_at = expires_at
        invite.status = "invited"
        invite.invited_by = admin_username
        invite.updated_at = now
    else:
        invite = PracticalInvite(
            candidate_id=candidate_id,
            task_id=task.id,
            token_hash=token_hash,
            expires_at=expires_at,
            status="invited",
            invited_by=admin_username,
        )
        db.add(invite)
    db.flush()
    _log_admin_action(
        db,
        admin_username,
        "practical_invite",
        candidate_id,
        {"invite_id": invite.id, "expires_at": expires_at.isoformat(), "days": window_days},
    )
    db.commit()
    db.refresh(invite)
    return invite, raw_token


def extend_invite(db: Session, candidate_id: int, extra_days: int, admin_username: str) -> PracticalInvite:
    invite = db.query(PracticalInvite).filter(PracticalInvite.candidate_id == candidate_id).first()
    if not invite:
        raise ValueError("Candidate has no practical invite")
    base = max(_utc_now(), _ensure_aware(invite.expires_at) or _utc_now())
    invite.expires_at = base + timedelta(days=max(1, int(extra_days)))
    if invite.status == "expired":
        invite.status = "invited"
    invite.updated_at = _utc_now()
    _log_admin_action(
        db,
        admin_username,
        "practical_extend",
        candidate_id,
        {"invite_id": invite.id, "extra_days": extra_days, "new_expires_at": invite.expires_at.isoformat()},
    )
    db.commit()
    db.refresh(invite)
    return invite


def revoke_invite(db: Session, candidate_id: int, admin_username: str) -> PracticalInvite:
    invite = db.query(PracticalInvite).filter(PracticalInvite.candidate_id == candidate_id).first()
    if not invite:
        raise ValueError("Candidate has no practical invite")
    invite.status = "revoked"
    invite.updated_at = _utc_now()
    _log_admin_action(db, admin_username, "practical_revoke", candidate_id, {"invite_id": invite.id})
    db.commit()
    db.refresh(invite)
    return invite


def maybe_auto_invite_practical(db: Session, candidate_id: int, weighted_total_pct: float) -> bool:
    mode = str(get_runtime_setting(db, "practical_mode", "manual_invite") or "manual_invite")
    if mode != "auto_threshold":
        return False
    threshold = float(get_runtime_setting(db, "practical_unlock_threshold", 70.0) or 70.0)
    if weighted_total_pct < threshold:
        return False
    cand = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if not cand or not cand.track:
        return False
    task = db.query(PracticalTask).filter(PracticalTask.track == cand.track).first()
    if not task:
        return False
    existing = db.query(PracticalInvite).filter(PracticalInvite.candidate_id == candidate_id).first()
    if existing:
        return False
    create_or_reissue_invite(db, candidate_id, admin_username="auto_threshold")
    return True


def resolve_invite_by_token(db: Session, raw_token: str) -> tuple[PracticalInvite, PracticalTask, Candidate]:
    """Validate token hash, status, and expiry. Raises PermissionError on invalid/revoked/expired."""
    if not raw_token or len(raw_token) < 16:
        raise PermissionError("Invalid practical invite token.")
    thash = hash_practical_token(raw_token)
    invite = db.query(PracticalInvite).filter(PracticalInvite.token_hash == thash).first()
    if not invite:
        raise PermissionError("Practical invite not found.")
    if invite.status == "revoked":
        raise PermissionError("This practical invite has been revoked.")
    now = _utc_now()
    exp = _ensure_aware(invite.expires_at)
    if exp and now > exp:
        if invite.status not in ("submitted", "reviewed"):
            invite.status = "expired"
            db.commit()
        raise PermissionError("This practical invite has expired.")
    task = db.query(PracticalTask).filter(PracticalTask.id == invite.task_id).first()
    cand = db.query(Candidate).filter(Candidate.id == invite.candidate_id).first()
    if not task or not cand:
        raise PermissionError("Practical task or candidate not found.")
    return invite, task, cand


def start_practical(db: Session, invite: PracticalInvite) -> PracticalInvite:
    now = _utc_now()
    if invite.started_at is None:
        invite.started_at = now
    if invite.status == "invited":
        invite.status = "in_progress"
    invite.updated_at = now
    db.commit()
    db.refresh(invite)
    return invite


def _sanitize_filename(name: str) -> str:
    base = Path(name or "upload").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return cleaned[:120] or "upload"


def _validate_zip_bytes(data: bytes, max_entries: int, max_uncompressed_bytes: int) -> list[str]:
    if not (data.startswith(b"PK\x03\x04") or data.startswith(b"PK\x05\x06")):
        raise ValueError("Source archive must be a valid ZIP file (invalid magic bytes).")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data), "r")
    except zipfile.BadZipFile as exc:
        raise ValueError("Corrupted or invalid ZIP archive.") from exc

    infos = zf.infolist()
    if len(infos) > max_entries:
        raise ValueError(f"ZIP archive contains {len(infos)} entries, exceeding limit of {max_entries}.")

    total_uncompressed = 0
    entries: list[str] = []
    for info in infos:
        fname = info.filename
        if fname.startswith(("/", "\\")) or ".." in Path(fname).parts or re.match(r"^[A-Za-z]:", fname):
            raise ValueError(f"ZIP archive contains unsafe path: {fname}")
        mode = (info.external_attr >> 16) & 0o170000
        if mode == 0o120000:
            raise ValueError(f"ZIP archive contains a symbolic link, which is not allowed: {fname}")
        total_uncompressed += int(info.file_size or 0)
        if total_uncompressed > max_uncompressed_bytes:
            raise ValueError("ZIP archive uncompressed size exceeds security limit.")
        entries.append(fname)
    return entries


def _validate_doc_bytes(data: bytes, filename: str) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise ValueError("PDF file failed magic-byte validation (%PDF- header missing).")
        return ".pdf"
    if ext in (".md", ".txt"):
        if b"\x00" in data or data.startswith((b"MZ", b"\x7fELF", b"PK\x03\x04")):
            raise ValueError("Document contains binary or executable content.")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("Document must be valid UTF-8 text.") from exc
        return ext
    raise ValueError("Unsupported document type. Allowed: .md, .txt, .pdf.")


def _validate_video_bytes(data: bytes, filename: str) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext == ".mp4":
        if len(data) < 12 or data[4:8] != b"ftyp":
            raise ValueError("MP4 recording failed magic-byte validation (missing ftyp box).")
        return ".mp4"
    if ext == ".webm":
        if not data.startswith(b"\x1a\x45\xdf\xa3"):
            raise ValueError("WebM recording failed magic-byte validation (missing EBML header).")
        return ".webm"
    raise ValueError("Unsupported recording type. Allowed: .mp4 or .webm.")


def validate_and_save_practical_upload(
    db: Session,
    candidate_id: int,
    version: int,
    field_key: str,
    filename: str,
    data: bytes,
) -> dict[str, Any]:
    """Validate magic bytes, size caps, and zip safety; save outside static paths."""
    if not data:
        raise ValueError(f"Uploaded file '{field_key}' is empty.")

    settings = get_settings()
    zip_max_bytes = int(get_runtime_setting(db, "practical_max_zip_mb", 25) or 25) * 1024 * 1024
    doc_max_bytes = int(get_runtime_setting(db, "practical_max_doc_mb", 10) or 10) * 1024 * 1024
    vid_max_bytes = int(get_runtime_setting(db, "practical_max_video_mb", 50) or 50) * 1024 * 1024
    zip_max_entries = int(get_runtime_setting(db, "practical_zip_max_entries", 500) or 500)
    zip_max_uncomp = int(get_runtime_setting(db, "practical_zip_max_uncompressed_mb", 100) or 100) * 1024 * 1024

    zip_entries: list[str] | None = None
    if field_key == "source_zip":
        if len(data) > zip_max_bytes:
            raise ValueError(f"Source ZIP exceeds max size of {zip_max_bytes // (1024 * 1024)} MB.")
        zip_entries = _validate_zip_bytes(data, zip_max_entries, zip_max_uncomp)
    elif field_key in ("readme_file", "install_guide_file", "package_file"):
        if len(data) > doc_max_bytes:
            raise ValueError(f"File exceeds max size of {doc_max_bytes // (1024 * 1024)} MB.")
        if field_key == "package_file" and Path(filename or "").suffix.lower() == ".zip":
            zip_entries = _validate_zip_bytes(data, zip_max_entries, zip_max_uncomp)
        else:
            _validate_doc_bytes(data, filename)
    elif field_key == "recording_file":
        if len(data) > vid_max_bytes:
            raise ValueError(f"Recording exceeds max size of {vid_max_bytes // (1024 * 1024)} MB.")
        _validate_video_bytes(data, filename)
    else:
        raise ValueError(f"Unknown upload field '{field_key}'.")

    safe_name = f"{field_key}_{_sanitize_filename(filename)}"
    target_dir = settings.resolved_upload_dir / "practical" / str(candidate_id) / f"v{version}"
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = (target_dir / safe_name).resolve()
    if not str(target_path).startswith(str(target_dir.resolve())):
        raise ValueError("Invalid target upload path.")
    target_path.write_bytes(data)

    meta: dict[str, Any] = {
        "filename": _sanitize_filename(filename),
        "stored_path": str(target_path),
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    if zip_entries is not None:
        meta["zip_entries"] = zip_entries[:200]
        meta["zip_entry_count"] = len(zip_entries)
    return meta


def submit_practical_version(
    db: Session,
    invite: PracticalInvite,
    uploaded_files: list[tuple[str, str, bytes]],
    links: dict[str, str],
    notes: str | None,
) -> PracticalSubmission:
    """Create a new submission version after validating all files."""
    if invite.status == "revoked":
        raise PermissionError("This practical invite has been revoked.")
    exp = _ensure_aware(invite.expires_at)
    if exp and _utc_now() > exp:
        raise PermissionError("This practical invite has expired.")

    latest_ver = (
        db.query(PracticalSubmission)
        .filter(PracticalSubmission.invite_id == invite.id)
        .count()
    )
    version = latest_ver + 1

    files_meta: dict[str, Any] = {}
    for field_key, fname, raw_bytes in uploaded_files:
        files_meta[field_key] = validate_and_save_practical_upload(
            db, invite.candidate_id, version, field_key, fname, raw_bytes
        )

    now = _utc_now()
    if invite.started_at is None:
        invite.started_at = now
    invite.status = "submitted"
    invite.updated_at = now

    sub = PracticalSubmission(
        candidate_id=invite.candidate_id,
        invite_id=invite.id,
        version=version,
        started_at=invite.started_at,
        submitted_at=now,
        files_json=json.dumps(files_meta),
        links_json=json.dumps({k: v.strip() for k, v in links.items() if v and v.strip()}),
        notes=(notes or "").strip() or None,
    )
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return sub


def save_practical_review(
    db: Session,
    candidate_id: int,
    reviewer: str,
    rubric_scores: dict[str, float],
    deliverables_check: dict[str, bool],
    verdict: str,
    notes: str | None,
) -> PracticalReview:
    if verdict not in ("pass", "hold", "fail"):
        raise ValueError("Verdict must be pass, hold, or fail.")
    weights = get_rubric_weights(db)
    total_weight = sum(weights.values()) or 100.0
    weighted_sum = 0.0
    clean_scores: dict[str, float] = {}
    for item in SALESFORCE_RUBRIC_ITEMS:
        k = item["key"]
        raw_val = float(rubric_scores.get(k, 0.0))
        clamped = max(0.0, min(5.0, raw_val))
        clean_scores[k] = clamped
        weighted_sum += (clamped / 5.0) * weights.get(k, 0.0)
    total_percent = round((weighted_sum / total_weight) * 100.0, 1)

    now = _utc_now()
    review = db.query(PracticalReview).filter(PracticalReview.candidate_id == candidate_id).first()
    if review:
        review.reviewer = reviewer
        review.rubric_scores_json = json.dumps(clean_scores)
        review.deliverables_check_json = json.dumps(deliverables_check)
        review.total_percent = total_percent
        review.verdict = verdict
        review.notes = (notes or "").strip() or None
        review.updated_at = now
    else:
        review = PracticalReview(
            candidate_id=candidate_id,
            reviewer=reviewer,
            rubric_scores_json=json.dumps(clean_scores),
            deliverables_check_json=json.dumps(deliverables_check),
            total_percent=total_percent,
            verdict=verdict,
            notes=(notes or "").strip() or None,
        )
        db.add(review)

    invite = db.query(PracticalInvite).filter(PracticalInvite.candidate_id == candidate_id).first()
    if invite:
        invite.status = "reviewed"
        invite.updated_at = now

    _log_admin_action(
        db,
        reviewer,
        "practical_review",
        candidate_id,
        {"total_percent": total_percent, "verdict": verdict},
    )
    db.commit()
    db.refresh(review)
    return review


def purge_candidate_practical_data(db: Session, candidate_id: int) -> None:
    """Delete practical DB rows and uploaded files for a purged candidate."""
    settings = get_settings()
    db.query(PracticalReview).filter(PracticalReview.candidate_id == candidate_id).delete()
    db.query(PracticalSubmission).filter(PracticalSubmission.candidate_id == candidate_id).delete()
    db.query(PracticalInvite).filter(PracticalInvite.candidate_id == candidate_id).delete()
    cand_dir = settings.resolved_upload_dir / "practical" / str(candidate_id)
    if cand_dir.exists() and cand_dir.is_dir():
        shutil.rmtree(cand_dir, ignore_errors=True)
