"""Regression tests for Phase 9: 2.6 (Dockerization, sandbox-runner separation, and ngrok proxy flow)."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.sandbox_runner_app import app as sandbox_app
from app.services.sandbox import ExecutionResult, HttpSandboxRunner, get_sandbox_runner

BASE_DIR = Path(__file__).resolve().parent.parent


def test_dockerfile_and_compose_security_invariants():
    """Verify non-root Dockerfile, Tesseract OCR, sklearn in sandbox, and no docker.sock on web."""
    dockerfile = (BASE_DIR / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM python:3.12-slim AS builder" in dockerfile
    assert "tesseract-ocr" in dockerfile
    assert "USER appuser" in dockerfile
    assert "HEALTHCHECK" in dockerfile

    sandbox_df = (BASE_DIR / "docker" / "Dockerfile.sandbox").read_text(encoding="utf-8")
    assert "numpy" in sandbox_df
    assert "pandas" in sandbox_df
    assert "scikit-learn" in sandbox_df
    assert "USER runner" in sandbox_df

    for compose_name in ("docker-compose.yml", "docker-compose.prod.yml"):
        txt = (BASE_DIR / compose_name).read_text(encoding="utf-8")
        assert "sandbox-runner:" in txt
        assert "scheduler:" in txt
        assert "migrate:" in txt
        assert "postgres_data:" in txt
        assert "uploads_data:" in txt
        assert "chroma_data:" in txt
        assert 'RETENTION_SCHEDULER_ENABLED: "false"' in txt
        assert "SANDBOX_RUNNER_URL: http://sandbox-runner:8080" in txt
        # web section must NOT mount docker.sock
        web_section = txt.split("  web:")[1].split("  worker:")[0]
        assert "docker.sock" not in web_section

    prod_txt = (BASE_DIR / "docker-compose.prod.yml").read_text(encoding="utf-8")
    assert "./app:/app/app" not in prod_txt
    assert "restart: unless-stopped" in prod_txt


def test_http_sandbox_runner_and_service(monkeypatch):
    """sandbox_runner_app executes via DockerSandboxRunner and HttpSandboxRunner delegates over HTTP."""
    from app import sandbox_runner_app

    monkeypatch.setattr(
        sandbox_runner_app._runner,
        "run_python",
        lambda code, stdin_data, time_limit_seconds=5, memory_limit_mb=256: ExecutionResult(
            stdout="42",
            stderr="",
            exit_code=0,
            status="OK",
        ),
    )

    sclient = TestClient(sandbox_app)
    assert sclient.get("/health").json() == {"status": "ok"}
    exec_resp = sclient.post(
        "/execute",
        json={"code": "print(42)", "stdin_data": "", "time_limit_seconds": 5, "memory_limit_mb": 256},
    )
    assert exec_resp.status_code == 200
    assert exec_resp.json()["stdout"] == "42"
    assert exec_resp.json()["status"] == "OK"

    monkeypatch.setenv("SANDBOX_RUNNER_URL", "http://sandbox-runner:8080")
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        assert isinstance(get_sandbox_runner(), HttpSandboxRunner)
    finally:
        get_settings.cache_clear()


def test_proxy_headers_https_and_static_assets(client):
    """Reverse proxy headers preserve HTTPS host, static assets load, and redirects never leak localhost."""
    proxy_hdrs = {
        "X-Forwarded-Proto": "https",
        "X-Forwarded-Host": "demo-portal.ngrok-free.dev",
        "Host": "demo-portal.ngrok-free.dev",
        "ngrok-skip-browser-warning": "true",
    }
    for asset in ("/static/css/styles.css", "/static/js/main.js", "/static/js/proctoring.js"):
        r = client.get(asset, headers=proxy_hdrs)
        assert r.status_code == 200

    r_home = client.get("/", headers=proxy_hdrs)
    assert r_home.status_code == 200
    assert "http://localhost" not in r_home.text
    assert "http://127.0.0.1" not in r_home.text
