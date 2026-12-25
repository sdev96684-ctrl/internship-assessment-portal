"""Verification tests for the 11-item improvement batch."""

from __future__ import annotations

from pathlib import Path

from app.config import get_settings
from app.labels import get_coding_level_label
from tests.conftest import get_csrf_headers

BASE = Path(__file__).resolve().parent.parent


def test_coding_level_labels_intermediate_and_advanced() -> None:
    assert get_coding_level_label(4) == "Intermediate"
    assert get_coding_level_label(5) == "Advanced"
    assert "Legacy" in get_coding_level_label(2)


def test_admin_icons_sprite_has_required_icons() -> None:
    icons = (BASE / "app" / "templates" / "admin" / "components" / "icons.html").read_text(encoding="utf-8")
    for name in ("icon-award", "icon-shield", "icon-clock", "icon-check-circle", "icon-activity"):
        assert f'id="{name}"' in icons, f"Missing SVG icon symbol: {name}"


def test_theory_and_mcq_save_resilience_contracts() -> None:
    theory_js = (BASE / "app" / "static" / "js" / "theory_exam.js").read_text(encoding="utf-8")
    for token in ("localStorage", "beforeunload", "idempotency_key", "Retry-After", "csrf_expired", "offline"):
        assert token in theory_js, f"Missing '{token}' in theory_exam.js"

    mcq_js = (BASE / "app" / "static" / "js" / "mcq_exam.js").read_text(encoding="utf-8")
    assert "Syncing pending answers before submit" in mcq_js

    replay_js = BASE / "app" / "static" / "js" / "admin" / "code_replay.js"
    assert replay_js.exists()
    detail_html = (BASE / "app" / "templates" / "admin" / "candidate_detail.html").read_text(encoding="utf-8")
    assert "/static/js/admin/code_replay.js" in detail_html
    assert "data-replay-id" in detail_html
    assert "diff-highlight" in detail_html


def test_admin_system_health_page_renders(client) -> None:
    settings = get_settings()
    lr = client.post(
        "/admin/login",
        data={"username": settings.admin_username, "password": settings.admin_password},
        headers=get_csrf_headers(client),
    )
    assert lr.status_code in (200, 303)
    resp = client.get("/admin/system-health")
    assert resp.status_code == 200
    assert "System Health" in resp.text
    assert "Background Job Queue" in resp.text
    assert "Shared SQL Coding Pool" in resp.text
