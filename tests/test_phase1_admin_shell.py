"""Phase 1 tests: Design tokens WCAG AA contrast, nav registry, styleguide gate, and unique IDs."""

from __future__ import annotations

import re
from collections import Counter

from app.admin_nav import get_admin_nav, get_track_chart_color
from app.config import get_settings
from tests.conftest import get_csrf_headers


def _contrast_ratio(fg: str, bg: str) -> float:
    def _lum(hx: str) -> float:
        r, g, b = [int(hx.lstrip("#")[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
        vals = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in (r, g, b)]
        return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]

    l1, l2 = sorted([_lum(fg), _lum(bg)], reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def test_wcag_aa_contrast_on_text_tokens():
    bgs = ["#FFFFFF", "#EEF3FC", "#F8FAFF"]
    text_tokens = ["#0F172A", "#475569", "#1D4ED8", "#15803D", "#B45309", "#B91C1C"]
    for fg in text_tokens:
        for bg in bgs:
            assert _contrast_ratio(fg, bg) >= 4.5, f"{fg} on {bg} failed WCAG AA"


def test_nav_registry_feature_flag_and_track_colors():
    default_nav = get_admin_nav("dashboard")
    menu_keys = [it["key"] for it in default_nav["menu"]]
    assert "dashboard" in menu_keys
    assert "practical" not in menu_keys

    with_practical = get_admin_nav("practical", {"enable_practical_queue": True})
    assert "practical" in [it["key"] for it in with_practical["menu"]]
    assert get_track_chart_color("salesforce").startswith("#")


def test_styleguide_dev_only_and_unique_ids_across_admin_pages(client, monkeypatch):
    headers = get_csrf_headers(client)
    r_login = client.post(
        "/admin/login",
        data={"username": "admin", "password": "admin12345"},
        headers=headers,
        follow_redirects=False,
    )
    assert r_login.status_code == 303

    pages = [
        "/admin/_styleguide",
        "/admin",
        "/admin/analytics",
        "/admin/questions",
        "/admin/guard",
        "/admin/skills",
        "/admin/jobs",
        "/admin/settings",
    ]
    for path in pages:
        res = client.get(path)
        assert res.status_code == 200, f"{path} returned {res.status_code}"
        ids = re.findall(r'\sid="([^"]+)"', res.text)
        dups = [k for k, v in Counter(ids).items() if v > 1]
        assert not dups, f"Duplicate element IDs on {path}: {dups}"

    settings = get_settings()
    monkeypatch.setattr(settings, "environment", "production")
    assert client.get("/admin/_styleguide").status_code == 404
