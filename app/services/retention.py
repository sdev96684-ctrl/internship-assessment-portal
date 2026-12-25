"""Data retention enforcement, dry-run auditing, and scheduled cleanup runner."""

import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal
from app.models.candidate import Candidate

logger = logging.getLogger(__name__)

_SCHEDULER_STARTED = False
_SCHEDULER_LOCK = threading.Lock()


def purge_expired_candidates(
    db: Session,
    retention_days: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """
    Delete candidate records (and their uploaded resume files) older than
    the configured DATA_RETENTION_DAYS policy, skipping any with legal_hold=True.
    Supports dry_run=True to preview what would be removed without mutating data.
    """
    settings = get_settings()
    days = retention_days if retention_days is not None else settings.data_retention_days
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    expired_all = db.query(Candidate).filter(Candidate.created_at < cutoff).all()
    skipped_legal_hold = 0
    removed_ids: list[int] = []
    removed_files: list[str] = []

    for cand in expired_all:
        if cand.legal_hold:
            skipped_legal_hold += 1
            logger.info("Retention skipped candidate id=%s due to legal_hold=True.", cand.id)
            continue

        removed_ids.append(cand.id)
        if cand.resume_path:
            removed_files.append(cand.resume_path)
            if not dry_run:
                path = Path(cand.resume_path)
                if path.exists():
                    path.unlink(missing_ok=True)

        if not dry_run:
            from app.services.practical_service import purge_candidate_practical_data

            purge_candidate_practical_data(db, cand.id)
            db.delete(cand)

    if removed_ids and not dry_run:
        db.commit()
        logger.info(
            "Retention purged %d candidate(s) older than %d days (ids=%s, skipped_legal_hold=%d).",
            len(removed_ids),
            days,
            removed_ids,
            skipped_legal_hold,
        )
    elif dry_run:
        logger.info(
            "Retention DRY-RUN: would purge %d candidate(s) older than %d days (ids=%s, skipped_legal_hold=%d).",
            len(removed_ids),
            days,
            removed_ids,
            skipped_legal_hold,
        )

    return {
        "dry_run": dry_run,
        "retention_days": days,
        "removed_count": len(removed_ids),
        "removed_ids": removed_ids,
        "removed_files": removed_files,
        "skipped_legal_hold": skipped_legal_hold,
    }


def run_retention_job(dry_run: bool = False, retention_days: int | None = None) -> dict[str, Any]:
    """Background-safe wrapper that opens its own DB session for retention cleanup."""
    db = SessionLocal()
    try:
        return purge_expired_candidates(db, retention_days=retention_days, dry_run=dry_run)
    finally:
        db.close()


def _retention_loop(interval_seconds: int) -> None:
    """Periodic daemon loop that runs retention cleanup at the configured interval."""
    while True:
        try:
            run_retention_job(dry_run=False)
        except Exception as exc:
            logger.exception("Scheduled retention cleanup failed: %s", exc)
        time.sleep(interval_seconds)


def start_retention_scheduler() -> None:
    """Start the background retention scheduler once per process if enabled in config."""
    global _SCHEDULER_STARTED
    settings = get_settings()
    if not settings.retention_scheduler_enabled:
        return

    with _SCHEDULER_LOCK:
        if _SCHEDULER_STARTED:
            return
        interval_seconds = max(60, settings.retention_check_interval_minutes * 60)
        thread = threading.Thread(
            target=_retention_loop,
            args=(interval_seconds,),
            daemon=True,
            name="retention-scheduler",
        )
        thread.start()
        _SCHEDULER_STARTED = True
        logger.info(
            "Started retention cleanup scheduler (interval=%d min, retention=%d days).",
            settings.retention_check_interval_minutes,
            settings.data_retention_days,
        )
