"""Tests for Phase 1: background job queue tracking, retries, and Admin Jobs UI."""

import time
from app.database import SessionLocal
from app.models import BackgroundJob
from app.services.job_queue import enqueue_job, retry_failed_job
from tests.conftest import get_csrf_headers


def _sample_success_task(value: int) -> None:
    """No-op test task that succeeds."""
    assert value == 42


def _sample_failing_task() -> None:
    """Test task that always raises an exception."""
    raise RuntimeError("Simulated LLM timeout")


def test_enqueue_job_tracks_success_on_inline_fallback(monkeypatch):
    """Verify enqueue_job records QUEUED -> RUNNING -> SUCCEEDED when Redis is unavailable."""
    monkeypatch.setattr("app.services.job_queue._try_redis_connection", lambda _url: None)
    db = SessionLocal()
    try:
        job = enqueue_job(
            db,
            "test_task",
            "tests.test_jobs_and_migrations._sample_success_task",
            None,
            42,
        )
        # Wait briefly for ThreadPoolExecutor completion
        for _ in range(20):
            db.refresh(job)
            if job.status in ("SUCCEEDED", "FAILED"):
                break
            time.sleep(0.05)

        assert job.status == "SUCCEEDED"
        assert job.queue_backend == "inline"
        assert job.attempts == 1
        assert job.error_message is None
    finally:
        db.close()


def test_enqueue_job_retries_and_records_failure_and_manual_retry(monkeypatch):
    """Verify failed jobs exhaust retries, record error_message, and can be retried."""
    monkeypatch.setattr("app.services.job_queue._try_redis_connection", lambda _url: None)
    db = SessionLocal()
    try:
        job = enqueue_job(
            db,
            "failing_task",
            "tests.test_jobs_and_migrations._sample_failing_task",
            None,
        )
        for _ in range(40):
            db.refresh(job)
            if job.status == "FAILED" and job.attempts >= job.max_attempts:
                break
            time.sleep(0.05)

        assert job.status == "FAILED"
        assert job.attempts == job.max_attempts
        assert "Simulated LLM timeout" in (job.error_message or "")

        retried = retry_failed_job(db, job.id)
        assert retried is not None and retried.id != job.id
        for _ in range(30):
            db.refresh(retried)
            if retried.status == "FAILED":
                break
            time.sleep(0.05)
        assert retried.status == "FAILED"
    finally:
        db.close()


def test_admin_jobs_endpoint_requires_auth_and_renders(client):
    """Verify /admin/jobs blocks unauthenticated users and renders for signed-in admins."""
    assert client.get("/admin/jobs", follow_redirects=False).status_code == 303

    headers = get_csrf_headers(client)
    r_login = client.post(
        "/admin/login",
        data={"username": "admin", "password": "admin12345"},
        headers=headers,
        follow_redirects=False,
    )
    assert r_login.status_code == 303

    r_jobs = client.get("/admin/jobs")
    assert r_jobs.status_code == 200
    assert "Background Job Queue" in r_jobs.text
