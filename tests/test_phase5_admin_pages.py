"""Phase 5 tests: Analytics, Question Bank, Guard, Skills, Jobs, Settings, Help, and Error pages."""

from __future__ import annotations

import re

from tests.conftest import get_csrf_headers


def test_phase5_admin_pages_and_error_pages(client):
    headers = get_csrf_headers(client)
    client.post("/admin/login", data={"username": "admin", "password": "admin12345"}, headers=headers)

    pages = [
        ("/admin/analytics", ["Assessment Funnel", "Resume-Question Pipeline Health", "Section Averages by Track"]),
        ("/admin/questions", ["Question Bank"]),
        ("/admin/guard", ["Track Guard"]),
        ("/admin/skills", ["Skill"]),
        ("/admin/jobs", ["Background Job Queue", "jobs-auto-refresh"]),
        ("/admin/settings", ["Portal Runtime Settings", "settings-search-input", "Effective Settings Precedence"]),
        ("/admin/help", ["Weighted Scoring Formula (Live Settings)", "Status &amp; Label Glossary", "Keyboard Shortcuts"]),
    ]

    for url, markers in pages:
        res = client.get(url)
        assert res.status_code == 200, f"{url} returned {res.status_code}"
        for m in markers:
            assert m in res.text, f"Missing {m!r} on {url}"
        ids = re.findall(r'\bid=["\']([^"\']+)["\']', res.text)
        assert len(ids) == len(set(ids)), f"Duplicate IDs on {url}: {[x for x in ids if ids.count(x) > 1]}"

    # 404 HTML error page for /admin/... with Accept: text/html
    r_404 = client.get("/admin/does-not-exist-phase5", headers={"Accept": "text/html"})
    assert r_404.status_code == 404
    assert "Page Not Found" in r_404.text
    assert "/static/css/tokens.css" in r_404.text

    # 403 HTML error page when CSRF is missing on admin HTML POST
    r_403 = client.post(
        "/admin/candidates/bulk",
        data={"action": "hold", "candidate_ids": ["1"]},
        headers={"Accept": "text/html"},
    )
    assert r_403.status_code == 403
    assert "Access Denied" in r_403.text
    assert "/static/css/tokens.css" in r_403.text

    # JSON API stays JSON
    r_api_404 = client.get("/admin/api/nonexistent", headers={"Accept": "application/json"})
    assert r_api_404.status_code == 404
    assert r_api_404.headers["content-type"].startswith("application/json")
