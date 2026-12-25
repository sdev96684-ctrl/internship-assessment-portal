"""Proxy smoke test: runs the full candidate + admin flow behind ngrok-style reverse proxy headers."""

from __future__ import annotations

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts.smoke_test import _make_text_pdf, _run_candidate_flow  # noqa: E402
from app.database import init_db, SessionLocal, engine, Base  # noqa: E402
from app.services.admin_auth import seed_default_admin  # noqa: E402
from app.services.coding_service import seed_coding_bank  # noqa: E402
from app.services.llm_client import OllamaClient, OllamaError  # noqa: E402
from app.services.question_selector import seed_mcq_bank  # noqa: E402
from app.services.skill_service import seed_skill_taxonomy  # noqa: E402
from app.services.track_scope_service import seed_track_scopes  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


def main() -> int:
    os.environ["ENVIRONMENT"] = "development"
    os.environ["COOKIE_SECURE"] = "true"

    # Reset test DB
    Base.metadata.drop_all(bind=engine)
    init_db()
    db = SessionLocal()
    try:
        seed_default_admin(db)
        seed_skill_taxonomy(db)
        seed_track_scopes(db)
        seed_mcq_bank(db)
        seed_coding_bank(db)
    finally:
        db.close()

    # Fast deterministic LLM stub
    OllamaClient.generate_json = lambda self, **_kw: (_ for _ in ()).throw(OllamaError("proxy-smoke-fast"))  # type: ignore[method-assign]
    OllamaClient.embed = lambda self, _t: (_ for _ in ()).throw(OllamaError("proxy-smoke-fast"))  # type: ignore[method-assign]

    proxy_hdrs = {
        "X-Forwarded-Proto": "https",
        "X-Forwarded-Host": "demo-portal.ngrok-free.dev",
        "Host": "demo-portal.ngrok-free.dev",
        "ngrok-skip-browser-warning": "true",
    }

    with TestClient(app, base_url="https://demo-portal.ngrok-free.dev") as client:
        # Check static assets load cleanly through proxy headers
        for asset in ("/static/css/styles.css", "/static/js/main.js", "/static/js/proctoring.js"):
            r_asset = client.get(asset, headers=proxy_hdrs)
            assert r_asset.status_code == 200, f"Static asset {asset} failed: {r_asset.status_code}"

        # Verify redirect locations never leak localhost or http://
        r_admin_redir = client.get("/admin", headers=proxy_hdrs, follow_redirects=False)
        assert r_admin_redir.status_code == 303
        loc = r_admin_redir.headers.get("location", "")
        assert "localhost" not in loc and "127.0.0.1" not in loc, f"Redirect leaked localhost: {loc}"

    pdf_bytes = _make_text_pdf(
        "Aarav Proxy\nSkills: Python, FastAPI, SQL, Docker\n"
        "Projects: Built an async Python service with FastAPI and Redis."
    )
    res = _run_candidate_flow(1, "python", pdf_bytes, "proxy_https_ngrok", use_proxy=True)
    print("=== PROXY SMOKE TEST REPORT ===")
    print(res)
    assert res["duplicates"] == 0
    assert res["candidate_errors"] == 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
