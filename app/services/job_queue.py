"""Background job queue abstraction backed by Redis + RQ with local worker fallback."""

import importlib
import json
import logging
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from redis import Redis
from redis.exceptions import RedisError
from rq import Queue, Retry
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal
from app.models.job import BackgroundJob

logger = logging.getLogger(__name__)

# Priority lane executors so long background jobs (theory grading / MCQ generation)
# cannot starve interactive resume parsing (D1).
_PARSE_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="portal-parse")
_GEN_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="portal-gen")
_GRADING_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="portal-grade")
_DEFAULT_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="portal-job")
_LOCAL_EXECUTOR = _DEFAULT_EXECUTOR  # backwards-compat alias


def get_executor_for_job_type(job_type: str) -> ThreadPoolExecutor:
    """Return the priority-lane executor for `job_type`."""
    jt = (job_type or "").lower().strip()
    if jt in ("resume_parse", "parse_resume"):
        return _PARSE_EXECUTOR
    if jt in ("generate_resume_mcqs", "mcq_generation", "resume_mcq_generation"):
        return _GEN_EXECUTOR
    if jt in ("grade_theory", "theory_grading"):
        return _GRADING_EXECUTOR
    return _DEFAULT_EXECUTOR


def _import_callable(dotted_path: str):
    """Resolve a 'module.path:func' or 'module.path.func' string to a Python callable."""
    module_path, func_name = dotted_path.rsplit(".", 1)
    module = importlib.import_module(module_path)
    return getattr(module, func_name)


def execute_tracked_job(job_id: int, target_dotted_path: str, *args: Any, **kwargs: Any) -> None:
    """
    Execute a queued function while updating its BackgroundJob status, attempts,
    and error_message in the database.
    """
    db = SessionLocal()
    try:
        job = db.query(BackgroundJob).filter(BackgroundJob.id == job_id).first()
        if not job:
            logger.warning("BackgroundJob id=%s not found; skipping.", job_id)
            return

        job.status = "RUNNING"
        job.attempts += 1
        job.started_at = datetime.now(timezone.utc)
        job.error_message = None
        db.commit()

        func = _import_callable(target_dotted_path)
        func(*args, **kwargs)

        job.status = "SUCCEEDED"
        job.finished_at = datetime.now(timezone.utc)
        db.commit()
    except Exception as exc:
        logger.exception("BackgroundJob id=%s (%s) failed: %s", job_id, target_dotted_path, exc)
        job = db.query(BackgroundJob).filter(BackgroundJob.id == job_id).first()
        if job:
            job.status = "FAILED"
            job.error_message = str(exc)[:1000]
            job.finished_at = datetime.now(timezone.utc)
            db.commit()
        raise
    finally:
        db.close()


def _run_inline_with_retries(job_id: int, target_dotted_path: str, max_attempts: int, *args: Any, **kwargs: Any) -> None:
    """Run execute_tracked_job in the local ThreadPoolExecutor with retry support."""
    for attempt in range(1, max_attempts + 1):
        try:
            execute_tracked_job(job_id, target_dotted_path, *args, **kwargs)
            return
        except Exception:
            if attempt >= max_attempts:
                logger.error("Inline job id=%s exhausted %d attempts.", job_id, max_attempts)
                return


def _try_redis_connection(redis_url: str) -> Redis | None:
    """Return a live Redis client if reachable, else None."""
    try:
        conn = Redis.from_url(redis_url, socket_connect_timeout=1.0, socket_timeout=2.0)
        conn.ping()
        return conn
    except RedisError:
        return None


def enqueue_job(
    db: Session,
    job_type: str,
    target_dotted_path: str,
    candidate_id: int | None = None,
    *args: Any,
    **kwargs: Any,
) -> BackgroundJob:
    """
    Create a BackgroundJob record and dispatch it to Redis/RQ (if available)
    or the local ThreadPoolExecutor fallback.
    """
    settings = get_settings()
    max_attempts = 1 + max(0, settings.job_max_retries)

    job = BackgroundJob(
        job_type=job_type,
        candidate_id=candidate_id,
        queue_backend="inline",
        status="QUEUED",
        attempts=0,
        max_attempts=max_attempts,
        payload_json=json.dumps({"target": target_dotted_path, "args": args, "kwargs": kwargs}, default=str),
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    redis_conn = None
    if settings.job_queue_mode in ("auto", "redis"):
        redis_conn = _try_redis_connection(settings.redis_url)
        if settings.job_queue_mode == "redis" and redis_conn is None:
            job.status = "FAILED"
            job.error_message = f"Redis is unreachable at {settings.redis_url} while JOB_QUEUE_MODE=redis."
            job.finished_at = datetime.now(timezone.utc)
            db.commit()
            raise RuntimeError(job.error_message)

    if redis_conn is not None:
        queue = Queue("portal", connection=redis_conn)
        retry_policy = (
            Retry(max=settings.job_max_retries, interval=[5, 15])
            if settings.job_max_retries > 0
            else None
        )
        rq_job = queue.enqueue(
            execute_tracked_job,
            job.id,
            target_dotted_path,
            *args,
            job_timeout=settings.job_timeout_seconds,
            retry=retry_policy,
            **kwargs,
        )
        job.queue_backend = "redis_rq"
        job.rq_job_id = rq_job.id
        db.commit()
        db.refresh(job)
        logger.info("Enqueued job id=%s (%s) on Redis/RQ rq_id=%s", job.id, job_type, rq_job.id)
    else:
        executor = get_executor_for_job_type(job_type)
        executor.submit(
            _run_inline_with_retries,
            job.id,
            target_dotted_path,
            max_attempts,
            *args,
            **kwargs,
        )
        logger.info("Enqueued job id=%s (%s) on inline priority lane.", job.id, job_type)

    return job


def retry_failed_job(db: Session, job_id: int) -> BackgroundJob | None:
    """Re-enqueue an existing FAILED BackgroundJob from the Admin UI."""
    job = db.query(BackgroundJob).filter(BackgroundJob.id == job_id).first()
    if not job or not job.payload_json:
        return None
    payload = json.loads(job.payload_json)
    return enqueue_job(
        db,
        job.job_type,
        payload["target"],
        job.candidate_id,
        *payload.get("args", []),
        **payload.get("kwargs", {}),
    )
